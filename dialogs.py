"""Import preview, processing controls and a local, opt-in explanation client."""

import json
import urllib.request

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
)

from analysis_core import FILTERS, WINDOWS, Config, summary
from charts import GREEN, MUTED
from records import TIMES, VOLTS
from reports import snapshot
from skin import btn, combo, hr, row, txt


def lineedit(s):
    a = QLineEdit()
    a.setText(str(s))
    return a


class ImportDialog(QDialog):
    def __init__(self, parent, table, slot):
        super().__init__(parent)
        self.table = table
        self.setWindowTitle("导入记录 " + slot)
        self.resize(840, 590)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 20)
        layout.setSpacing(13)
        layout.addWidget(txt("导入时域记录  /  " + table.name[:60], GREEN, 17, True))
        layout.addWidget(
            txt(
                f"{table.kind}    ·    {len(table.rows):,} 行    ·    请核对下方列映射、时间单位与电压单位。",
                MUTED,
            )
        )
        self.view = QTableWidget(0, len(table.cols))
        self.view.setHorizontalHeaderLabels(
            [str(i + 1) + " · " + s[:20] for i, s in enumerate(table.cols)]
        )
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.view, 1)
        columns = [f"{i + 1}   {s[:19]}" for i, s in enumerate(table.cols)]
        self.tc = combo(["无时间列，指定采样率"] + columns)
        self.vc = combo(columns)
        self.tu = combo(["选择单位"] + list(TIMES))
        self.vu = combo(["选择单位"] + list(VOLTS))
        self.tc.setCurrentIndex(table.time + 1)
        self.vc.setCurrentIndex(table.channels[0] if table.channels else 0)
        self.rate = lineedit(table.rate or "")
        self.rate.setPlaceholderText("采样率 (Sa/s)")
        self.rate.setMaximumWidth(138)
        self.start = QSpinBox()
        self.start.setRange(1, len(table.rows))
        self.start.setValue(table.first)
        self.start.valueChanged.connect(self.preview)
        self.preview()
        self.both = QCheckBox("相邻通道作为 B")
        self.both.setEnabled(slot == "A" and len(table.channels) > 1)
        self.ready = QCheckBox("已确认时域电压和单位，数据已按探头倍率换算")

        def timeupdate():
            j = self.tc.currentIndex() - 1
            self.tu.setCurrentIndex(
                max(0, self.tu.findText(table.units[j])) if j >= 0 else 0
            )
            self.tu.setEnabled(j >= 0)
            self.rate.setEnabled(j < 0)

        def voltupdate():
            self.vu.setCurrentIndex(
                max(0, self.vu.findText(table.units[self.vc.currentIndex()]))
            )

        self.tc.currentIndexChanged.connect(timeupdate)
        self.vc.currentIndexChanged.connect(voltupdate)
        timeupdate()
        voltupdate()
        row(layout, txt("时间列"), self.tc, self.tu, txt("采样率"), self.rate)
        row(
            layout,
            txt("电压列"),
            self.vc,
            self.vu,
            txt("数据首行"),
            self.start,
            self.both,
        )
        layout.addWidget(hr())
        row(
            layout,
            self.ready,
            1,
            btn("取消", self.reject),
            btn("导入记录", self.verify, "open", "primary"),
        )

    def preview(self):
        start = self.start.value() - 1
        top = max(0, start - 8)
        rows = self.table.rows[top : start + 22]
        self.view.clearContents()
        self.view.setRowCount(len(rows))
        self.view.setVerticalHeaderLabels([str(top + i + 1) for i in range(len(rows))])
        for i, r in enumerate(rows):
            for j, v in enumerate(r[: len(self.table.cols)]):
                item = QTableWidgetItem(str(v)[:65])
                if i + top == start:
                    from PySide6.QtGui import QColor

                    item.setBackground(QColor("#1c514b"))
                self.view.setItem(i, j, item)
        self.view.resizeColumnsToContents()
        self.view.horizontalHeader().setStretchLastSection(True)
        self.view.scrollToItem(
            self.view.item(start - top, 0), QAbstractItemView.PositionAtCenter
        )

    def verify(self):
        try:
            if not self.ready.isChecked():
                raise ValueError("请勾选确认数据类型与单位。")
            j = self.vc.currentIndex()
            tc = self.tc.currentIndex() - 1
            args = dict(
                tc=tc,
                vc=j,
                tu=self.tu.currentText(),
                vu=self.vu.currentText(),
                start=self.start.value(),
                rate=float(self.rate.text()) if tc < 0 else None,
            )
            self.requests = [args]
            if self.both.isChecked():
                if j + 1 not in self.table.channels:
                    raise ValueError("右边没有可用的相邻电压列。")
                bu = self.table.units[j + 1]
                if bu not in VOLTS:
                    raise ValueError("相邻列电压单位未知，请单独导入 B 并确认单位。")
                self.requests.append(dict(args, vc=j + 1, vu=bu))
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "检查映射", str(e))


class Settings(QDialog):
    def __init__(self, parent, c):
        super().__init__(parent)
        self.setWindowTitle("分析参数")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(txt("信号处理", GREEN, 18, True))
        form = QFormLayout()
        form.setSpacing(12)
        layout.addLayout(form)
        self.fields = {}
        for key, name in [
            ("window", "频谱窗"),
            ("remove_dc", "直流分量"),
            ("mode", "数字滤波"),
            ("low", "截止 / 中心 / 下限 (Hz)"),
            ("high", "滤波上限 (Hz)"),
            ("size", "滑动窗口点数（奇数）"),
            ("start", "选区起点 (s)"),
            ("stop", "选区终点，不含 (s)"),
            ("band_lo", "积分频带下限 (Hz)"),
            ("band_hi", "积分频带上限 (Hz)"),
        ]:
            val = getattr(c, key)
            if key in ("window", "mode"):
                w = combo(WINDOWS if key == "window" else FILTERS)
                w.setCurrentText(val)
            elif key == "remove_dc":
                w = QCheckBox("频谱计算前去均值")
                w.setChecked(val)
            else:
                w = lineedit("" if val is None else val)
                if key in ("start", "stop"):
                    w.setPlaceholderText("留空使用全记录")
            self.fields[key] = w
            form.addRow(name, w)
        self.fields["mode"].currentTextChanged.connect(self.adjust)
        self.adjust()
        tip = txt(
            "滤波先于选段，对 A 和 B 同时生效。IIR 使用双向滤波，陷波 Q=30。积分上下限均为 0 时关闭频带测量。",
            MUTED,
            12,
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        row(
            layout,
            btn("恢复默认", self.clear),
            1,
            btn("取消", self.reject),
            btn("应用参数", self.apply, None, "primary"),
        )

    def clear(self):
        self.config = Config()
        self.accept()

    def adjust(self):
        mode = self.fields["mode"].currentText()
        self.fields["low"].setEnabled(mode not in ("无", "滑动平均", "中值"))
        self.fields["high"].setEnabled(mode in ("带通", "带阻"))
        self.fields["size"].setEnabled(mode in ("滑动平均", "中值"))

    def apply(self):
        try:
            options = {}
            for k, w in self.fields.items():
                if k in ("window", "mode"):
                    v = w.currentText()
                elif k == "remove_dc":
                    v = w.isChecked()
                elif k == "size":
                    v = int(w.text())
                else:
                    v = float(w.text()) if w.text().strip() else None
                options[k] = v
            self.config = Config(**options)
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "参数无效", str(e))


def ask_model(model, prompt):
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "messages": [
                {
                    "role": "system",
                    "content": "你是示波器分析助手。用中文回答。仅依据给定测量结果，列出观察、可能原因和验证步骤。不可编造数字或认定故障。",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode()

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat", body, {"Content-Type": "application/json"}
    )
    with opener.open(req, timeout=90) as resp:
        return json.load(resp)["message"]["content"]


class Tones(QDialog):
    def __init__(self, parent, results):
        super().__init__(parent)
        self.results = results
        self.setWindowTitle("单音与谐波")
        self.resize(660, 580)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.addWidget(txt("单音与谐波分析", GREEN, 17, True))
        layout.addWidget(
            txt(
                "仅用于稳定的单音输入。默认填入 A 的最强候选谱峰，请与已知基波核对。",
                MUTED,
            )
        )
        self.input = lineedit(f"{results[0].values.get('peak', 0):.12g}")
        row(
            layout,
            txt("基波 (Hz)"),
            self.input,
            btn("计算", self.calculate, "fft", "primary"),
        )
        self.out = QTextBrowser()
        layout.addWidget(self.out)
        row(layout, 1, btn("复制结果", self.copy))
        self.calculate()

    def copy(self):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.out.toPlainText())

    def calculate(self):
        from tones import describe

        try:
            self.out.setPlainText(describe(self.results, float(self.input.text())))
        except Exception as exc:
            self.out.setPlainText(str(exc))


class Assistant(QDialog):
    def __init__(self, parent, results):
        super().__init__(parent)
        self.setWindowTitle("ScopeLab · 分析助手")
        self.resize(680, 575)
        self.results = results
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        row(
            layout,
            txt("分析助手", GREEN, 19, True),
            1,
            txt("仅本机 · 不上传波形", MUTED),
        )
        self.out = QTextBrowser()
        self.out.setPlainText(summary(results))
        layout.addWidget(self.out)
        row(
            layout,
            *[
                btn(q, lambda s=q: self.quick(s))
                for q in ["解释频谱", "噪声来源", "比较有效值"]
            ],
            1,
        )
        self.model = lineedit("")
        self.model.setPlaceholderText("本机模型名（需自行安装）")
        self.check = QCheckBox("使用本机 Ollama")
        self.model.setEnabled(False)
        self.check.toggled.connect(self.model.setEnabled)
        row(layout, self.check, self.model)
        self.input = lineedit("")
        self.input.setPlaceholderText(
            "本地规则支持频谱、噪声、有效值与对比。自由问答需启用模型"
        )
        self.input.returnPressed.connect(self.ask)
        row(layout, self.input, btn("分析", self.ask, "spark", "primary"))

    def quick(self, s):
        self.input.setText(s)
        self.ask()

    def ask(self):
        q = self.input.text().strip()
        if not self.check.isChecked():
            self.out.setPlainText("本地规则分析\n\n" + summary(self.results, q))
            return
        if not self.model.text().strip():
            QMessageBox.warning(self, "本地模型", "请填写已安装的本机模型名。")
            return
        data = [
            {
                k: v
                for k, v in snapshot(o).items()
                if k not in ("source", "sha256", "mapping")
            }
            for o in self.results
        ]
        prompt = q + "\n" + json.dumps(data, ensure_ascii=False, indent=2)
        box = QMessageBox(
            QMessageBox.Question,
            "确认发送到本机模型",
            "将问题和指标发送到 127.0.0.1:11434，可展开查看完整内容。请使用离线模型。",
            QMessageBox.Ok | QMessageBox.Cancel,
            self,
        )
        box.setDetailedText(prompt)
        if box.exec() != QMessageBox.Ok:
            return
        name = self.model.text().strip()
        self.out.setPlainText("等待本地模型生成说明…")
        self.parent().run(
            "本机模型分析",
            lambda: ask_model(name, prompt),
            lambda s: self.out.setPlainText("模型建议 · 请复核\n\n" + s),
            lambda s: self.out.setPlainText(
                "本机模型不可用：" + s + "\n\n" + summary(self.results, q)
            ),
        )
