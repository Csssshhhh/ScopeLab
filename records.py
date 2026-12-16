"""Local import adapters. Never infer missing physical units silently."""

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TIMES = {"s": 1.0, "ms": 1e-3, "µs": 1e-6, "ns": 1e-9, "ps": 1e-12}
VOLTS = {"V": 1.0, "mV": 1e-3, "µV": 1e-6, "kV": 1e3}


@dataclass
class Trace:
    name: str
    time: np.ndarray
    volts: np.ndarray
    sha: str
    mapping: dict = field(default_factory=dict)


@dataclass
class Table:
    name: str
    sha: str
    rows: list
    first: int
    cols: list
    units: list
    time: int
    channels: list
    kind: str
    rate: float | None = None

    def trace(self, tc, vc, tu, vu, start, rate=None):
        if tc == vc or start < 1 or start > len(self.rows):
            raise ValueError("检查时间、电压列和数据起始行。")
        if vu not in VOLTS or (tc >= 0 and tu not in TIMES):
            raise ValueError("请确认两列的物理单位。")
        if tc < 0 and (not rate or not np.isfinite(rate) or rate <= 0):
            raise ValueError("没有时间列时需要提供正的采样率。")
        if tc >= 0 and re.search("freq|频率|hz", self.cols[tc], re.I):
            raise ValueError("频率列不能用作时间列。请选择时域电压记录。")
        n = len(self.rows) - start + 1
        if n < 16:
            raise ValueError("至少需要 16 个采样点。")
        t = np.empty(n)
        x = np.empty(n)
        for i in range(n):
            row = self.rows[start - 1 + i]
            try:
                t[i] = float(row[tc]) * TIMES[tu] if tc >= 0 else i / rate
                x[i] = float(row[vc]) * VOLTS[vu]
            except (ValueError, TypeError, IndexError, OverflowError):
                raise ValueError(
                    f"第 {start + i} 行缺失或非数值，请检查数据列或起始行。"
                ) from None
        invalid = np.flatnonzero(~np.isfinite(t) | ~np.isfinite(x))
        if invalid.size:
            raise ValueError(f"第 {start + invalid[0]} 行含非有限值。")
        validate(t, start)
        return Trace(
            f"{self.name} · {self.cols[vc]}",
            t,
            x,
            self.sha,
            dict(
                tc=tc,
                vc=vc,
                tu=tu,
                vu=vu,
                start=start,
                rate=rate,
                header=self.cols,
                units=self.units,
                kind=self.kind,
            ),
        )


def validate(t, start=1):
    dt = np.diff(t)
    bad = np.flatnonzero(dt <= 0)
    if bad.size:
        raise ValueError(f"第 {start + bad[0] + 1} 行时间倒序或重复。")
    step = float(np.median(dt))
    mask = abs(dt / step - 1) > 0.001000001
    if mask.any():
        raise ValueError(
            f"第 {start + np.argmax(mask) + 1} 行附近步长偏差超过 0.1%，请检查丢点、分段或时间精度。"
        )
    return step


def numeric(s):
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def unit(text):
    s = text.strip().replace("μ", "µ").replace("us", "µs").replace("uV", "µV")
    for key in [*TIMES, *VOLTS]:
        if re.search(r"(?:^|[\s_/(（\[])" + re.escape(key) + r"[\s）)\]]*$", s, re.I):
            return key
    return ""


def read_rows(path, data):
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(
            io.BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
        try:
            return [
                ["" if v is None else str(v) for v in row]
                for row in book.worksheets[0].values
            ]
        finally:
            book.close()
    if suffix == ".mat":
        from scipy.io import loadmat

        arrays = {
            k: a.squeeze()
            for k, a in loadmat(io.BytesIO(data)).items()
            if not k.startswith("_") and a.dtype.kind in "fiu" and a.squeeze().ndim == 1
        }
        if len(arrays) < 2 or len({len(v) for v in arrays.values()}) != 1:
            raise ValueError("MAT 需包含至少两个等长实数向量，分别为时间和电压。")
        return [list(arrays)] + list(zip(*arrays.values()))
    text = None
    for enc in (
        "utf-8-sig",
        "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "gb18030",
    ):
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            pass
    if not text or "\x00" in text:
        raise ValueError("无法识别的文本，请导出为 CSV、TXT、XLSX 或 MAT。")
    sample = text[:8192]
    sep = max(",;\t", key=sample.count)
    if sample.count(sep) == 0:
        return [[v.strip() for v in line.split()] for line in text.splitlines()]
    return list(csv.reader(io.StringIO(text), delimiter=sep, strict=True))


def read_table(path):
    path = Path(path)
    data = path.read_bytes()
    rows = read_rows(path, data)
    while rows and not any(str(x).strip() for x in rows[-1]):
        rows.pop()
    if not rows:
        raise ValueError("空文件。")
    area = rows[:500]
    width = max(map(len, area))
    if width > 256 or not width:
        raise ValueError("表格应包含 1–256 列，请检查分隔符。")

    def cols(r):
        return [i for i, v in enumerate(r) if numeric(v)]

    # Require a run of similar numeric rows; avoids preamble values such as record length.
    runs = [
        (len(cols(area[i])), i)
        for i in range(len(area) - 3)
        if cols(area[i]) and all(cols(area[i]) == cols(area[i + j]) for j in (1, 2, 3))
    ]
    if not runs:
        raise ValueError("未找到连续数值行，请检查文件格式和分隔符。")
    _, first = max(runs, key=lambda p: (p[0], -p[1]))
    numbers = cols(area[first])
    side = (
        any(str(r[0]).strip().lower() == "record length" for r in area if r)
        and width >= 5
        and sum(len(r) >= 5 and numeric(r[3]) and numeric(r[4]) for r in area) >= 4
    )
    if side:
        numbers = [3, 4]
        first = next(
            i
            for i, r in enumerate(area)
            if len(r) >= 5 and numeric(r[3]) and numeric(r[4])
        )
    else:
        # Include short numeric fragments preceding an invalid row so validation can flag it.
        for j in range(first - 1, -1, -1):
            r = area[j]
            if r and all(k < len(r) and numeric(r[k]) for k in numbers):
                first = j
            elif any(str(v).strip() for v in r) and not any(
                k < len(r) and numeric(r[k]) for k in numbers
            ):
                break
    headers = [f"列 {j + 1}" for j in range(width)]
    units = [""] * width
    rate = None
    kind = path.suffix[1:].upper()
    for r in area[:first]:
        cells = [str(v).strip() for v in r]
        if not cells:
            continue
        if cells[0].lower() in ("fft", "spectrum") or any(
            "fft" in x.lower() for x in cells[:3] if len(x) < 18
        ):
            raise ValueError("检测到 FFT 标识，请使用原始时域记录。")
        if (
            cells[0].lower()
            in (
                "model",
                "record length",
                "sample interval",
                "horizontal units",
                "vertical units",
            )
            and len(cells) > 1
        ):
            if (
                cells[0].lower() == "sample interval"
                and numeric(cells[1])
                and float(cells[1]) > 0
            ):
                rate = 1 / float(cells[1])
            continue
        if len(cells) < max(numbers) + 1:
            continue
        if cells[0].lower() == "second" and len(cells) >= 4 and numeric(cells[-1]):
            continue
        for j, c in enumerate(cells):
            u = unit(c)
            if u:
                units[j] = u
            if c and not numeric(c) and (not u or len(c.strip("()[]")) > len(u)):
                headers[j] = c
    tc = next(
        (
            j
            for j in numbers
            if units[j] in TIMES
            or re.search(r"time|时间|^x$|horizontal", headers[j], re.I)
        ),
        numbers[0] if len(numbers) > 1 else -1,
    )
    if tc >= 0 and re.search("freq|频率|hz", headers[tc], re.I):
        raise ValueError("检测到频率轴，请导出时域电压数据，不能对频谱重复执行 FFT。")
    channels = [j for j in numbers if j != tc and units[j] not in TIMES]
    # DS1000-style counter + seconds per sample, not literal timestamps.
    if (
        first >= 2
        and str(area[first - 1][0]).lower().strip() == "second"
        and len(area[first - 1]) >= 4
    ):
        info = area[first - 1]
        if (
            numeric(info[-1])
            and numeric(info[-2])
            and str(area[first - 2][-1]).strip().lower() == "increment"
        ):
            kind = "Start / Increment"
            for i in range(first, len(rows)):
                if rows[i] and numeric(rows[i][0]):
                    rows[i][0] = float(info[-2]) + float(rows[i][0]) * float(info[-1])
            units[0] = "s"
            for j in channels:
                if str(info[j]).strip().lower() == "volt":
                    units[j] = "V"
    if side:
        for row in area:
            if len(row) > 1 and str(row[0]).lower() in (
                "horizontal units",
                "vertical units",
            ):
                units[numbers[0 if str(row[0]).lower().startswith("h") else 1]] = unit(
                    str(row[1])
                )
        kind = "Record Length · side columns"
        first = next(
            (
                i
                for i, r in enumerate(area)
                if len(r) > numbers[1] and all(numeric(r[j]) for j in numbers)
            ),
            first,
        )
    return Table(
        path.name,
        hashlib.sha256(data).hexdigest(),
        rows,
        first + 1,
        headers,
        units,
        tc,
        channels,
        kind,
        rate,
    )


def demo(which=0):
    n = 8192
    t = np.arange(n) / 1024000
    a = 2 * np.pi * 1000 * t
    rng = np.random.default_rng(132)
    samples = [
        (
            "参考信号",
            0.16
            + 1.24 * np.sin(a)
            + 0.205 * np.sin(3 * a + 0.5)
            + 0.068 * np.sin(7 * a)
            + 0.009 * rng.standard_normal(n),
        ),
        (
            "滤波后",
            0.12
            + 1.08 * np.sin(a - 0.33)
            + 0.052 * np.sin(3 * a - 0.5)
            + 0.003 * rng.standard_normal(n),
        ),
        ("PWM  ·  35%", 3.3 * (np.arange(n) % 1024 < 358).astype(float)),
        (
            "电源纹波",
            3.3
            + 0.013 * np.sin(5 * a)
            + 0.004 * np.sin(12 * a)
            + 0.002 * rng.standard_normal(n),
        ),
    ]
    label, x = samples[which]
    return Trace(
        "示例 · " + label,
        t,
        x,
        hashlib.sha256(t.tobytes() + x.tobytes()).hexdigest(),
        {"demo": which},
    )
