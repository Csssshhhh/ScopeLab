"""ScopeLab • offline oscilloscope analysis desktop."""

import json
import sys
import traceback
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHeaderView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from analysis_core import LABELS, WINDOWS, Config, analyze, fmt, summary
from charts import GOLD, GREEN, INK, MONO, MUTED, Chart, font
from dialogs import Assistant, ImportDialog, Settings
from records import demo, read_table
from reports import VERSION, bundle, details, snapshot, write_sheet
from skin import SHEET, btn, combo, frame, hr, icon, logo, row, txt

FORMATS = "波形文件 (*.csv *.txt *.tsv *.xlsx *.mat)"


def tag(s, color=GREEN):
    a = txt(s, color, 12, True, MONO)
    a.setAlignment(Qt.AlignCenter)
    a.setFixedHeight(23)
    a.setFixedWidth(16 + a.fontMetrics().horizontalAdvance(s))
    a.setStyleSheet(
        f"background:#18{color[1:]};color:{color};padding:0 7px;border-radius:4px;"
    )
    return a


class Job(QThread):
    def __init__(self, op):
        super().__init__()
        self.op = op
        self.error = None

    def run(self):
        try:
            self.value = self.op()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            if sys.stderr:
                traceback.print_exc()


def batch(files, opts, config, path):
    items = []
    errors = []
    for file in files:
        try:
            tab = read_table(file)
            if (tab.cols, tab.units, tab.first, tab.kind) != (
                opts["header"],
                opts["units"],
                opts["first"],
                opts["kind"],
            ):
                raise ValueError("表头、单位或布局与模板不同，请单独导入。")
            m = {k: opts[k] for k in ("tc", "vc", "tu", "vu", "start", "rate")}
            if m["tc"] < 0 and tab.rate and not np.isclose(tab.rate, m["rate"]):
                raise ValueError("文件采样率与模板不同。")
            o = analyze(tab.trace(**m), config)
            # Keep only fields needed by the spreadsheet when processing many captures.
            items.append(snapshot(o))
            del o
        except Exception as e:
            errors.append((Path(file).name, str(e)))
    write_sheet(path, items, errors)
    return len(items), len(errors)


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ScopeLab   ·   示波器波形分析")
        self.setWindowIcon(QIcon(logo()))
        self.setAcceptDrops(True)
        self.resize(1450, 900)
        self.setMinimumSize(1020, 632)
        self.job = None
        self.results = []
        self.config = Config()
        root, layout = frame("base", pad=0, gap=0)
        self.setCentralWidget(root)
        bar, h = frame("bar", True, (20, 12, 20, 12), 10)
        logoLabel = txt("")
        logoLabel.setPixmap(
            logo().scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        h.addWidget(logoLabel)
        h.addWidget(txt("ScopeLab", "#f4f8ff", 23, True, "Segoe UI"))
        h.addSpacing(6)
        h.addWidget(tag("v" + VERSION, "#8ea6bf"))
        h.addStretch()
        h.addWidget(
            btn(
                "批量处理",
                self.batch_dialog,
                "files",
                "flat",
                "相同表头文件汇总为 Excel",
            )
        )
        h.addWidget(btn("分析参数", self.settings, "settings", "flat", "Ctrl+,"))
        h.addWidget(
            btn("分析助手", self.assist, "spark", "flat", "本地解释与可选的本机模型")
        )
        h.addSpacing(5)
        h.addWidget(btn("导出报告", self.export, "down", "primary", "Ctrl+E"))
        menu = QMenu(self)
        for text, fn in [
            ("打开波形    Ctrl+O", self.open_a),
            ("添加对比    Ctrl+B", self.open_b),
            ("导出分析模板", self.save_template),
            ("载入分析模板", self.open_template),
            ("使用说明    F1", self.help),
            ("关于 ScopeLab", self.about),
        ]:
            menu.addAction(text, fn)
        more = btn("", None, "more", "flat", "更多操作")
        more.setMenu(menu)
        h.addWidget(more)
        layout.addWidget(bar)
        main, body = frame("", True, (0, 0, 14, 0), 12)
        layout.addWidget(main, 1)
        rail, side = frame("rail", pad=(15, 13, 15, 10), gap=7)
        rail.setFixedWidth(212)
        body.addWidget(rail)
        row(
            side,
            txt("数据源", INK, 15, True),
            1,
            btn("打开波形", self.open_a, "open", "flat", "打开文件替换 A · Ctrl+O"),
        )
        self.sources = []
        self.source_info = []
        self.source_cards = []
        for j, color in enumerate([GREEN, GOLD]):
            card, v = frame("metric", pad=(10, 7, 10, 8), gap=4)
            card.setFixedHeight(64)
            name = txt("", INK, 12, True)
            name.setMinimumWidth(1)
            name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            op = btn(
                "",
                self.open_a if j == 0 else self.remove_b,
                "open" if j == 0 else "close",
                "flat",
                "替换 A" if not j else "移除 B",
            )
            op.setFixedSize(24, 24)
            row(v, tag("AB"[j], color), name, op, gap=6)
            info = txt("", MUTED, 12, False, MONO)
            v.addWidget(info)
            self.sources.append(name)
            self.source_cards.append(card)
            self.source_info.append(info)
            side.addWidget(card)
        self.addb = btn("添加对比", self.open_b, "plus")
        self.swap = btn("交换 A / B", self.swap_ab, "swap")
        row(side, self.addb, self.swap, gap=6)
        self.swap.setText("")
        self.swap.setToolTip("交换 A / B")
        self.swap.setFixedWidth(40)
        side.addWidget(hr())
        row(
            side,
            txt("分析设置", INK, 14, True),
            1,
            btn("", self.settings, "settings", "flat", "配置处理和积分频带"),
        )
        side.addWidget(txt("频谱窗", MUTED, 12))
        self.window = combo(WINDOWS)
        self.window.activated.connect(self.window_change)
        side.addWidget(self.window)
        self.filter_btn = btn("数字滤波", self.settings, "wave")
        side.addWidget(self.filter_btn)
        self.dc = txt("", MUTED, 12)
        side.addWidget(self.dc)
        side.addWidget(
            btn("单音与谐波", self.tones, "fft", "基波幅度、谐波失真及同步增益")
        )
        side.addStretch()
        side.addWidget(hr())
        sel = btn("载入示例", None, "play")
        examples = QMenu(self)
        for j, s in enumerate(["复合正弦", "滤波前后对比", "PWM 方波", "电源纹波"]):
            examples.addAction(s, lambda checked=False, j=j: self.load_demo(j))
        sel.setMenu(examples)
        row(side, sel, btn("", self.help, "help", "flat", "使用说明 · F1"))
        center, mid = frame("", pad=(0, 12, 0, 10), gap=10)
        body.addWidget(center, 1)
        self.status = txt("全记录", GREEN, 12, True)
        self.cursor_btn = btn(
            "双游标",
            self.toggle_cursor,
            "cross",
            "flat",
            "拖动选择区间，或按住 Shift 拖动",
        )
        self.cursor_btn.setCheckable(True)
        self.gate = btn(
            "分析选区", self.apply_gate, None, "", "只计算选区内的时域与频域指标"
        )
        self.gate.setEnabled(False)
        row(
            mid,
            txt("波形工作台", INK, 17, True),
            self.status,
            1,
            self.cursor_btn,
            self.gate,
            btn("", self.reset_gate, "reset", "flat", "恢复全记录和视图"),
        )
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(10)
        mid.addWidget(self.split, 1)
        self.time = Chart()
        self.spec = Chart(True)
        self.time.changed.connect(self.update_gate)
        self.legend = []
        self.spectrum = combo(["幅度 · Vpk", "幅度 · dB re 1 Vpk", "PSD · V²/Hz"])
        self.spectrum.setFixedWidth(154)
        self.spectrum.activated.connect(self.spectrum_change)
        for j, chart in enumerate([self.time, self.spec]):
            block, area = frame("panel", pad=(12, 9, 10, 7), gap=4)
            symbol = txt("")
            symbol.setPixmap(icon("fft" if j else "wave", GREEN).pixmap(21, 21))
            title = txt("频谱分析" if j else "时域波形", INK, 15, True)
            legend = txt("", MUTED, 12, False, MONO)
            self.legend.append(legend)
            controls = [symbol, title, legend, 1]
            if j:
                controls.append(self.spectrum)
            else:
                controls.extend(
                    [
                        txt("●  A", GREEN, 12, True, MONO),
                        txt("●  B", GOLD, 12, True, MONO),
                    ]
                )
                self.bkey = controls[-1]
            row(
                area,
                *controls,
                btn("", chart.full, "expand", "flat", "完整坐标范围 · 双击"),
            )
            area.addWidget(chart, 1)
            footer = txt("", MUTED, 12)
            if j:
                self.finfo = footer
            else:
                self.tinfo = footer
            area.addWidget(footer)
            self.split.addWidget(block)
        self.split.setSizes([430, 350])
        outer, right = frame("", pad=(0, 13, 0, 10), gap=10)
        outer.setFixedWidth(282)
        self.right = right
        body.addWidget(outer)
        self.compare = btn("全部指标", self.metrics, None, "flat")
        row(right, txt("测量结果", INK, 16, True), 1, self.compare)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right.addWidget(scroll, 1)
        panel, p = frame("base", pad=0, gap=11)
        scroll.setWidget(panel)
        metrics, ml = frame("panel", pad=(14, 12, 14, 14), gap=9)
        p.addWidget(metrics)
        self.active = combo(["记录 A", "记录 B"])
        self.active.setMinimumWidth(97)
        self.active.activated.connect(self.readout)
        row(ml, txt("当前记录", MUTED, 12), 1, self.active)
        self.big = txt("", GREEN, 27, True, MONO)
        ml.addWidget(self.big)
        ml.addWidget(txt("峰峰值  /  Vpp", MUTED, 12))
        ml.addWidget(hr())
        self.vals = {}
        for key in ["rms", "ac", "mean", "frequency", "period", "duty", "band"]:
            self.vals[key] = a = txt("", INK, 14, True, MONO)
            desc = txt(LABELS[key][0], MUTED, 13)
            row(ml, desc, 1, a)
            if key == "band":
                self.band_label = desc
        spectrum, sl = frame("panel", pad=14, gap=10)
        p.addWidget(spectrum)
        row(sl, txt("候选谱峰", INK, 14, True), 1, txt("频率   /   幅度", MUTED, 11))
        self.pks = []
        for i in range(3):
            fr = txt("", INK, 13, True, MONO)
            vol = txt("", MUTED, 13, False, MONO)
            self.pks.append((fr, vol))
            row(sl, tag(f"0{i + 1}", "#88b9fc"), fr, 1, vol)
        hint, hl = frame("notice", pad=13, gap=8)
        p.addWidget(hint)
        self.note = txt("", "#badedb", 12)
        self.note.setWordWrap(True)
        row(
            hl,
            txt("分析提示", GREEN, 14, True),
            1,
            btn("", self.assist, "spark", "flat", "查看完整说明"),
        )
        hl.addWidget(self.note)
        p.addStretch()
        bottom, bl = frame("bar", True, (18, 5, 18, 5), 14)
        self.state = txt("●   本地分析", GREEN, 12)
        self.detail = txt("", MUTED, 12, False, MONO)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedSize(105, 5)
        self.progress.hide()
        for obj in [self.state, self.progress]:
            bl.addWidget(obj)
        bl.addStretch()
        bl.addWidget(self.detail)
        layout.addWidget(bottom)
        for key, fn in [
            ("Ctrl+O", self.open_a),
            ("Ctrl+B", self.open_b),
            ("Ctrl+E", self.export),
            ("Ctrl+,", self.settings),
            ("F1", self.help),
            ("Esc", self.reset_gate),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.load_demo(1)

    def run(self, title, op, finish, error=None):
        if self.job:
            return
        job = self.job = Job(op)
        self.progress.show()
        self.state.setText(title + "…")
        self.centralWidget().setEnabled(False)

        def done():
            self.job = None
            self.centralWidget().setEnabled(True)
            self.state.setText("●   本地分析")
            self.progress.hide()
            if job.error:
                if error:
                    error(job.error)
                else:
                    self.warn(job.error)
            else:
                finish(job.value)
            job.deleteLater()

        job.finished.connect(done)
        job.start()

    def warn(self, s):
        self.window.setCurrentText(self.config.window)
        QMessageBox.warning(self, "ScopeLab · 请检查", s)

    def closeEvent(self, e):
        if self.job:
            e.ignore()
        else:
            e.accept()

    def load_demo(self, i):
        traces = [demo(0), demo(1)] if i == 1 else [demo(i)]
        self.commit([analyze(t) for t in traces])

    def commit(self, results):
        self.results = results
        self.config = c = results[0].config
        has_b = len(results) == 2
        for j, o in enumerate(results):
            name = self.sources[j]
            name.setText(
                name.fontMetrics().elidedText(o.trace.name, Qt.ElideMiddle, 96)
            )
            name.setToolTip(o.trace.name)
            self.source_info[j].setText(f"{len(o.x):,} pts   {fmt(o.fs, 'Sa/s', 4)}")
        self.source_cards[1].setVisible(has_b)
        self.swap.setVisible(has_b)
        self.addb.setText("替换对比" if has_b else "添加对比")
        self.bkey.setVisible(has_b)
        self.active.setCurrentIndex(0)
        self.active.setEnabled(has_b)
        self.filter_btn.setText("滤波  ·  " + c.mode)
        self.dc.setText("FFT  ·  " + ("去除均值" if c.remove_dc else "保留直流"))
        self.window.setCurrentText(c.window)
        self.status.setText("选区分析" if c.start is not None else "全记录")
        for chart in (self.time, self.spec):
            chart.results = results
            chart.reset()
        a = results[0]
        self.legend[0].setText(f"{len(a.x):,} pts")
        self.legend[1].setText(c.window + "  /  Δf " + fmt(a.df, "Hz"))
        self.finfo.setText("  自动聚焦候选峰   ·   双击查看全频段   ·   纵轴为单边谱")
        self.detail.setText(
            f"A   {fmt(a.fs, 'Sa/s')}   /   {len(a.t):,} pts   /   Δt {fmt(1 / a.fs, 's')}   /   Nyquist {fmt(a.fs / 2, 'Hz')}"
        )
        self.update_gate()
        self.readout()

    def readout(self):
        i = self.active.currentIndex()
        o = self.results[i]
        self.big.setText(fmt(o.values["Vpp"], "V", 6))
        self.big.setStyleSheet("color:" + (GREEN if not i else GOLD))
        for k, w in self.vals.items():
            w.setText(fmt(o.values.get(k), LABELS[k][1]))
        self.band_label.setVisible("band" in o.values)
        self.vals["band"].setVisible("band" in o.values)
        for k, (x, y) in enumerate(self.pks):
            j = o.peaks[k] if k < len(o.peaks) else None
            x.setText(fmt(o.freq[j], "Hz", 4) if j is not None else "—")
            y.setText(fmt(o.amp[j], "Vpk", 4) if j is not None else "—")
        if o.warnings:
            message = o.warnings[0]
        elif len(self.results) > 1:
            a, b = self.results
            if abs(a.fs / b.fs - 1) > 0.00001 or len(a.t) != len(b.t):
                message = "两组记录的采样率或点数不同。比较频谱前请确认采集条件。"
            else:
                change = b.values["ac"] - a.values["ac"]
                ratio = (
                    f"（{change / a.values['ac']:+.2%}）"
                    if a.values["ac"] > 1e-12
                    else ""
                )
                message = f"B 相对 A 的交流有效值变化为 {fmt(change, 'V', 4)}{ratio}。比较前请确认测点和带宽一致。"
        else:
            message = summary([o])
        self.note.setText(message)

    def toggle_cursor(self):
        self.time.cursor_mode = self.cursor_btn.isChecked()
        self.update_gate()

    def update_gate(self):
        if not hasattr(self, "tinfo"):
            return
        curs = self.time.cursors
        self.gate.setEnabled(bool(curs and curs[1] > curs[0]))
        if curs:
            a, b = curs
            self.tinfo.setText(
                f"  ① {fmt(a, 's', 6)}     ② {fmt(b, 's', 6)}     Δt {fmt(b - a, 's', 6)}     1/Δt {fmt(1 / (b - a) if b > a else None, 'Hz')}"
            )
        else:
            self.tinfo.setText(
                "  拖动选择测量范围，然后点击「分析选区」"
                if self.time.cursor_mode
                else "  滚轮缩放   ·   拖动平移   ·   Shift + 拖动选择区间"
            )

    def apply_gate(self):
        a, b = self.time.cursors
        self.process(replace(self.config, start=float(a), stop=float(b)))

    def reset_gate(self):
        self.cursor_btn.setChecked(False)
        self.toggle_cursor()
        if self.config.start is not None:
            self.process(replace(self.config, start=None, stop=None))
        else:
            self.time.reset()
            self.spec.reset()

    def process(self, c):
        traces = [o.trace for o in self.results]
        self.run("正在分析", lambda: [analyze(t, c) for t in traces], self.commit)

    def window_change(self):
        self.process(replace(self.config, window=self.window.currentText()))

    def spectrum_change(self):
        self.spec.scale = ["Vpk", "dB", "PSD"][self.spectrum.currentIndex()]
        self.spec.update()

    def settings(self):
        d = Settings(self, self.config)
        if d.exec():
            self.process(d.config)

    def remove_b(self):
        self.commit(self.results[:1])

    def swap_ab(self):
        self.commit(self.results[::-1])

    def assist(self):
        Assistant(self, self.results).exec()

    def tones(self):
        from dialogs import Tones

        Tones(self, self.results).exec()

    def open_a(self):
        self.select(0)

    def open_b(self):
        self.select(1)

    def select(self, slot):
        file = QFileDialog.getOpenFileName(self, "打开记录 " + "AB"[slot], "", FORMATS)[
            0
        ]
        if file:
            self.getfile(file, slot)

    def getfile(self, file, slot=0):
        self.run(
            "读取文件", lambda: read_table(file), lambda t: self.import_dialog(t, slot)
        )

    def import_dialog(self, table, slot):
        d = ImportDialog(self, table, "AB"[slot])
        if not d.exec():
            return
        c = (
            self.config
            if slot
            else Config(window=self.config.window, remove_dc=self.config.remove_dc)
        )
        old = self.results[:slot]

        def op():
            output = list(old)
            for req in d.requests:
                t = table.trace(**req)
                t.mapping["first"] = table.first
                output.append(analyze(t, c))
            return output

        self.run("校验与计算", op, self.commit)

    def dragEnterEvent(self, e):
        if (
            not self.job
            and e.mimeData().hasUrls()
            and e.mimeData().urls()[0].isLocalFile()
        ):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = e.mimeData().urls()
        if len(paths) != 1:
            self.warn("每次请拖入一份文件；使用 Ctrl+B 添加对比。")
        else:
            self.getfile(paths[0].toLocalFile())

    def metrics(self):
        d = QDialog(self)
        d.setWindowTitle("测量结果 · 原始单位与差值")
        d.resize(760, 640)
        layout = QVBoxLayout(d)
        layout.addWidget(txt(details(self.results), GREEN, 14, True))
        table = QTableWidget(len(LABELS), 5)
        table.setHorizontalHeaderLabels(["测量项", "A", "B", "B − A", "相对变化"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for i, (key, (name, unit)) in enumerate(LABELS.items()):
            a = self.results[0].values.get(key)
            b = self.results[1].values.get(key) if len(self.results) > 1 else None
            delta = b - a if a is not None and b is not None else None
            ratio = delta / a if delta is not None and abs(a) > 1e-12 else None
            for j, s in enumerate(
                [name + " (" + unit + ")"]
                + [f"{v:.8g}" if v is not None else "—" for v in (a, b, delta)]
                + [f"{ratio:+.3%}" if ratio is not None else "—"]
            ):
                table.setItem(i, j, QTableWidgetItem(s))
        layout.addWidget(table)
        layout.addWidget(
            txt("— 表示无可用结果。两组记录独立测量，差值为统计量之差。", MUTED)
        )
        d.exec()

    def save_template(self):
        file = QFileDialog.getSaveFileName(
            self, "导出处理参数", "analysis.json", "JSON (*.json)"
        )[0]
        if file:
            try:
                Path(file).write_text(
                    json.dumps(asdict(self.config), ensure_ascii=False, indent=2),
                    encoding="utf8",
                )
            except Exception as exc:
                self.warn(str(exc))

    def open_template(self):
        file = QFileDialog.getOpenFileName(self, "读取处理参数", "", "JSON (*.json)")[0]
        if file:
            try:
                self.process(
                    Config(**json.loads(Path(file).read_text(encoding="utf8")))
                )
            except Exception as exc:
                self.warn(str(exc))

    def batch_dialog(self):
        opts = self.results[0].trace.mapping
        if "demo" in opts:
            self.warn(
                "请先打开一份真实文件作为记录 A，并确认列及单位。将按 A 的格式和分析参数处理整批文件。"
            )
            return
        files = QFileDialog.getOpenFileNames(
            self, "选择与记录 A 结构及单位一致的文件", "", FORMATS
        )[0]
        if not files:
            return
        path = QFileDialog.getExistingDirectory(self, "选择 Excel 汇总目录")
        if not path:
            return
        output = Path(path) / (
            "ScopeLab_Batch_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".xlsx"
        )
        self.run(
            "正在汇总",
            lambda: batch(files, opts, self.config, output),
            lambda counts: self.reported(
                output, f"成功 {counts[0]} 份，未处理 {counts[1]} 份。"
            ),
        )

    def reported(self, path, msg="报告已保存"):
        if (
            QMessageBox.question(
                self, "任务完成", msg + "\n" + str(path) + "\n\n打开所在文件夹？"
            )
            == QMessageBox.Yes
        ):
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(path if path.is_dir() else path.parent))
            )

    def export(self):
        folder = QFileDialog.getExistingDirectory(
            self, "选择导出位置 · 自动新建报告目录"
        )
        if folder:
            path = Path(folder) / (
                "ScopeLab_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            )
            self.run(
                "生成报告",
                lambda: bundle(path, self.results),
                lambda _: self.reported(path),
            )

    def help(self):
        QMessageBox.information(
            self,
            "使用说明",
            "1. Ctrl+O 或拖入时域记录。检查列、首行、单位和探头倍率。导入 A 将清空对比及选段和滤波。\n\n2. Ctrl+B 添加 B。滚轮缩放、拖动平移、双击显示全范围，右键恢复自动视窗。Shift 拖动框选，再按「分析选区」重算。Esc 恢复全记录。\n\n3. Ctrl+, 设置滤波与频带。全部指标显示差值。周期至少需要三个完整且稳定的周期，脉冲指标仅对平台明确的信号启用。\n\n4. Ctrl+E 保存文档、数值、矢量图和可复核参数。批量操作沿用记录 A 的布局与参数，先确认单位和导出方式一致。\n\n5. 规则解释不需要联网。本机模型可选，需单独安装 Ollama。所有结果仅供分析参考。",
        )

    def about(self):
        QMessageBox.about(
            self,
            "ScopeLab",
            "ScopeLab  "
            + VERSION
            + "\n\n离线示波器波形分析工作台\n© ScopeLab contributors · MIT\n\nPython · PySide6 / Qt · NumPy · SciPy\n第三方许可见安装目录 notices 文件夹。\nhttps://github.com/Csssshhhh/ScopeLab",
        )


def application():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(font())
    app.setStyleSheet(SHEET)
    app.setApplicationName("ScopeLab")
    app.setWindowIcon(QIcon(logo()))
    return app


def main():
    app = application()
    win = Main()
    if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test":
        out = Path(sys.argv[2])
        out.mkdir(exist_ok=False)
        win.setAttribute(Qt.WA_DontShowOnScreen)
        win.show()
        app.processEvents()
        for control in (
            win.gate,
            win.cursor_btn,
            win.active,
            *win.sources,
            win.spectrum,
            win.compare,
        ):
            if (
                not win.isAncestorOf(control)
                or not control.isVisibleTo(win)
                or control.width() < 16
            ):
                raise RuntimeError("Missing desktop control")
        win.grab().save(str(out / "desktop.png"))
        bundle(out / "export", win.results)
        sample = (
            Path(sys.executable).parent / "demo.csv"
            if getattr(sys, "frozen", False)
            else Path(__file__).parent / "example/demo.csv"
        )
        table = read_table(sample)
        trace = table.trace(table.time, table.channels[0], "s", "V", table.first)
        trace.mapping["first"] = table.first
        result = analyze(trace)
        from tones import coherent

        assert abs(coherent(result, 1000)["thd_percent"] - 10) < 1e-5
        assert batch([sample], trace.mapping, Config(), out / "batch.xlsx") == (1, 0)
        win.commit([result])
        win.load_demo(1)
        win.resize(1080, 695)
        app.processEvents()
        win.grab().save(str(out / "small.png"))
        win.close()
        return 0
    area = app.primaryScreen().availableGeometry()
    win.resize(
        min(win.width(), area.width() - 45), min(win.height(), area.height() - 70)
    )
    if area.width() < 1150 or area.height() < 780:
        win.showMaximized()
    else:
        win.show()
    if len(sys.argv) == 2 and Path(sys.argv[1]).is_file():
        QTimer.singleShot(100, lambda: win.getfile(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
