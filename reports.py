"""Shared rendering and portable data exports. No user paths embedded."""

import csv
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtSvg import QSvgGenerator

from analysis_core import LABELS, fmt, summary
from charts import FONT, draw_chart, label, line

VERSION = "1.0.0"


def snapshot(o):
    return dict(
        version=VERSION,
        source=o.trace.name,
        sha256=o.trace.sha,
        mapping=o.trace.mapping,
        config=asdict(o.config),
        samples=len(o.t),
        first_s=float(o.t[0]),
        last_s=float(o.t[-1]),
        fs_Hz=o.fs,
        bin_Hz=o.df,
        max_step_deviation=o.deviation,
        values=o.values,
        peaks=[dict(Hz=float(o.freq[i]), Vpk=float(o.amp[i])) for i in o.peaks],
        warnings=o.warnings,
    )


def safe(s):
    if isinstance(s, str) and s.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + s
    return s


def rows(results):
    yield (
        ["记录", "源文件", "采样率 (Hz)", "点数", "频点间隔 (Hz)"]
        + [f"{v[0]} ({v[1]})" for v in LABELS.values()]
        + ["检查提示", "SHA-256"]
    )
    for idx, o in enumerate(results):
        yield (
            [
                idx + 1,
                safe(o["source"]),
                o["fs_Hz"],
                o["samples"],
                o["bin_Hz"],
            ]
            + [o["values"].get(k) for k in LABELS]
            + [" ".join(o["warnings"]), o["sha256"]]
        )


def details(results):
    c = results[0].config
    desc = f"{c.window}  ·  {'去均值' if c.remove_dc else '保留直流'}  ·  滤波 {c.mode}"
    if c.mode in ("中值", "滑动平均"):
        desc += f" {c.size} 点"
    elif c.mode != "无":
        desc += f" {c.low:g} Hz" + (
            f" – {c.high:g} Hz" if c.mode in ("带通", "带阻") else ""
        )
    return desc


def render(p, results):
    ink = "#152c40"
    muted = "#496576"
    p.fillRect(QRectF(0, 0, 1200, 1560), QColor("white"))

    def put(x, y, w, txt, px=16, c=ink, b=False):
        label(
            p,
            QRectF(x, y, w, px + 12),
            txt,
            c,
            px,
            Qt.AlignLeft | Qt.AlignVCenter,
            FONT,
            b,
        )

    put(58, 34, 710, "ScopeLab  /  波形分析报告", 30, ink, True)
    put(860, 45, 300, f"离线分析     ·     v{VERSION}", 16, muted)
    put(60, 94, 1090, details(results), 17, muted)
    for j, o in enumerate(results):
        pos = 138 + j * 58
        put(
            60,
            pos,
            1090,
            f"{'AB'[j]}    {o.trace.name[:62]}     ·     {len(o.x):,} 点   /   {fmt(o.fs, 'Sa/s')}   /   Δf {fmt(o.df, 'Hz')}",
            16,
            ink,
            True,
        )
        put(
            60,
            pos + 25,
            1090,
            f"{o.t[0]:.8g} – {o.t[-1]:.8g} s     SHA-256   {o.trace.sha}",
            14,
            muted,
        )
    for j, title in enumerate(
        ["01    时域波形    /    电压", "02    频谱    /    单边峰值幅度"]
    ):
        y = 264 + j * 308
        put(60, y, 1090, title, 18, ink, True)
        limits = None
        if j:
            peaks = [o.freq[k] for o in results for k in o.peaks[:5]]
            if peaks:
                limits = (
                    0,
                    min(
                        max(o.freq[-1] for o in results),
                        max(max(peaks) * 1.3, max(o.df for o in results) * 30),
                    ),
                )
        draw_chart(
            p,
            QRectF(50, y + 37, 1090, 246),
            results,
            bool(j),
            limits=limits,
            light=True,
        )
    for j, (key, (name, unit)) in enumerate(LABELS.items()):
        x = 60 + 550 * (j // 8)
        y = 912 + 42 * (j % 8)
        if j % 8 == 0:
            for dx, head in [
                (0, "03    测量项" if j == 0 else "测量项"),
                (170, "记录 A"),
                (345, "记录 B"),
            ]:
                put(x + dx, y - 40, 160, head, 16, muted, True)
        line(p, x, y, x + 515, y, "#dfebee")
        put(x, y + 5, 170, name)
        for i, o in enumerate(results):
            put(
                x + 170 + 175 * i,
                y + 5,
                166,
                fmt(o.values.get(key), unit),
                16,
                "#007365" if not i else "#945409",
                True,
            )
    put(60, 1270, 1090, "04    记录与复核", 18, ink, True)
    for i, txt in enumerate(summary(results).splitlines()[:5]):
        put(60, 1311 + 30 * i, 1090, txt, 15, muted)
    put(
        60,
        1490,
        1090,
        "谱峰不一定是基频。频谱图按候选峰范围展示，原始数据与完整配置请参阅同批导出的 JSON 及 CSV。",
        14,
        muted,
    )


def figure(path, results):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        dev = QPdfWriter(str(path))
        dev.setPageSize(QPageSize(QPageSize.A4))
        dev.setResolution(180)
        dev.setCreator("ScopeLab")
    elif suffix == ".svg":
        dev = QSvgGenerator()
        dev.setFileName(str(path))
        dev.setSize(QSize(1200, 1560))
        dev.setViewBox(QRectF(0, 0, 1200, 1560))
    else:
        dev = QImage(2400, 3120, QImage.Format_RGB32)
    p = QPainter(dev)
    if not p.isActive():
        raise OSError("无法写入报告文件。")
    try:
        scale = (
            min(dev.width() / 1200, dev.height() / 1560) if suffix != ".svg" else 1.0
        )
        p.scale(scale, scale)
        render(p, results)
    finally:
        p.end()
    if suffix == ".png" and not dev.save(str(path)):
        raise OSError("无法保存 PNG。")


def write_sheet(path, results, failures=()):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    sheet = wb.active
    sheet.title = "波形测量"
    for row in rows(results):
        sheet.append(row)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="155550")
    sheet.freeze_panes = "C2"
    for cell in sheet[1]:
        sheet.column_dimensions[get_column_letter(cell.column)].width = (
            44 if cell.column == 2 else 22
        )
    sheet.auto_filter.ref = sheet.dimensions
    meta = wb.create_sheet("分析参数")
    meta.append(["文件", "配置", "映射", "候选峰 Hz 与 Vpk"])
    for snap in results:
        meta.append(
            [safe(snap["source"])]
            + [
                json.dumps(snap[k], ensure_ascii=False)
                for k in ("config", "mapping", "peaks")
            ]
        )
    if failures:
        errors = wb.create_sheet("未处理")
        for name, msg in failures:
            errors.append([safe(name), safe(msg)])
    wb.save(path)


def bundle(folder, results):
    from docx import Document
    from docx.shared import Inches

    folder = Path(folder)
    folder.mkdir(exist_ok=False)
    for ext in ["png", "pdf", "svg"]:
        figure(folder / ("ScopeLab." + ext), results)
    doc = Document()
    doc.add_heading("ScopeLab  /  波形分析", 0)
    doc.add_paragraph(details(results))
    for i, o in enumerate(results):
        doc.add_paragraph("AB"[i] + "    " + o.trace.name)
    doc.add_paragraph(summary(results))
    grid = doc.add_table(rows=0, cols=1 + len(results))
    grid.style = "Table Grid"
    for row in [["测量项"] + list("AB"[: len(results)])] + [
        [name] + [fmt(o.values.get(k), unit) for o in results]
        for k, (name, unit) in LABELS.items()
    ]:
        for cell, text in zip(grid.add_row().cells, row):
            cell.text = text
    doc.add_page_break()
    doc.add_picture(str(folder / "ScopeLab.png"), width=Inches(6.0))
    doc.save(folder / "ScopeLab.docx")
    snapshots = [snapshot(o) for o in results]
    write_sheet(folder / "metrics.xlsx", snapshots)
    with (folder / "metrics.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        csv.writer(fp).writerows(rows(snapshots))
    (folder / "measurements.json").write_text(
        json.dumps(
            [snapshot(o) for o in results],
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf8",
    )
    for i, o in enumerate(results):
        np.savetxt(
            folder / f"{'AB'[i]}_time.csv",
            np.column_stack([o.t, o.x]),
            delimiter=",",
            header="time_s,ch1_V",
            comments="",
        )
        np.savetxt(
            folder / f"{'AB'[i]}_fft.csv",
            np.column_stack([o.freq, o.amp, o.psd]),
            delimiter=",",
            header="frequency_Hz,amplitude_Vpk,PSD_V2_per_Hz",
            comments="",
        )
