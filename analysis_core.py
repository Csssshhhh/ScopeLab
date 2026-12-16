"""Deterministic measurements for ScopeLab. No LLM is involved here."""

from dataclasses import dataclass

import numpy as np
from scipy import signal

from records import validate

WINDOWS = {
    "Hann": "hann",
    "Hamming": "hamming",
    "Blackman": "blackman",
    "Flat-top": "flattop",
    "矩形窗": "boxcar",
}
FILTERS = {
    "无": "none",
    "低通": "lowpass",
    "高通": "highpass",
    "带通": "bandpass",
    "带阻": "bandstop",
    "陷波": "notch",
    "滑动平均": "mean",
    "中值": "median",
}
LABELS = {
    "Vpp": ("峰峰值", "V"),
    "rms": ("总有效值", "V"),
    "ac": ("交流有效值", "V"),
    "mean": ("平均值", "V"),
    "max": ("最大值", "V"),
    "min": ("最小值", "V"),
    "frequency": ("频率", "Hz"),
    "period": ("周期", "s"),
    "duty": ("占空比", "%"),
    "width": ("正脉宽", "s"),
    "rise": ("上升时间", "s"),
    "fall": ("下降时间", "s"),
    "jitter": ("周期标准差", "s"),
    "peak": ("最高谱峰频率", "Hz"),
    "amplitude": ("谱峰幅度", "Vpk"),
    "band": ("带内有效值", "V"),
}


def fmt(value, unit="", digits=5):
    if value is None or not np.isfinite(value):
        return "—"
    scale = 1
    prefix = ""
    if unit and unit not in ("%", "dB") and value:
        power = int(
            np.clip(3 * np.floor(np.log10(abs(value) * (1 + 1e-12)) / 3), -12, 9)
        )
        if unit == "V²/Hz":
            return f"{value:.{digits}g} {unit}"
        scale = 10.0**power
        prefix = {-12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G"}[
            power
        ]
    return f"{value / scale:.{digits}g} {prefix}{unit}".strip()


@dataclass(frozen=True)
class Config:
    window: str = "Hann"
    remove_dc: bool = True
    mode: str = "无"
    low: float = 10000.0
    high: float = 50000.0
    size: int = 5
    start: float | None = None
    stop: float | None = None
    band_lo: float = 0.0
    band_hi: float = 0.0

    def __post_init__(self):
        if (
            self.window not in WINDOWS
            or self.mode not in FILTERS
            or type(self.remove_dc) is not bool
        ):
            raise ValueError("无效的窗函数或滤波模式。")
        for n in [self.low, self.high, self.band_lo, self.band_hi]:
            if not isinstance(n, (int, float)) or not np.isfinite(n) or n < 0:
                raise ValueError("频率设置无效。")
        for n in [self.start, self.stop]:
            if n is not None and (
                not isinstance(n, (int, float)) or not np.isfinite(n)
            ):
                raise ValueError("时间设置无效。")
        if (
            type(self.size) is not int
            or not 1 <= self.size <= 9999
            or self.size % 2 != 1
        ):
            raise ValueError("窗口点数需为 1–9999 的奇数。")
        if (
            (self.start is None) != (self.stop is None)
            or self.start is not None
            and self.stop <= self.start
        ):
            raise ValueError("请设置递增的时间范围。")


@dataclass
class Result:
    trace: object
    config: Config
    t: np.ndarray
    x: np.ndarray
    freq: np.ndarray
    amp: np.ndarray
    psd: np.ndarray
    values: dict
    peaks: list
    warnings: list
    fs: float
    df: float
    deviation: float


def filtered(data, fs, c):
    mode = FILTERS[c.mode]
    if mode == "none":
        return data
    if mode in ("mean", "median"):
        if c.size > len(data):
            raise ValueError("滤波窗口大于数据长度。")
        from scipy.ndimage import median_filter, uniform_filter1d

        return (uniform_filter1d if mode == "mean" else median_filter)(
            data, size=c.size
        )
    if not 0 < c.low < fs / 2:
        raise ValueError("截止频率必须大于 0，且小于采样率的一半。")
    if mode == "notch":
        b, a = signal.iirnotch(c.low, 30, fs)
        return signal.filtfilt(b, a, data)
    cutoff = c.low
    if mode in ("bandpass", "bandstop"):
        if not c.low < c.high < fs / 2:
            raise ValueError("需满足 0 < 下限 < 上限 < 采样率的一半。")
        cutoff = [c.low, c.high]
    sos = signal.butter(4, cutoff, btype=mode, fs=fs, output="sos")
    if len(data) < 32:
        raise ValueError("双向滤波至少需要 32 点。")
    return signal.sosfiltfilt(sos, data)


def edges(t, x):
    """Interpolate half-level crossings qualified by a 10% hysteresis band."""
    lo, hi = np.percentile(x, [2, 98])
    if hi <= lo:
        return {}
    y = (x - lo) / (hi - lo)

    def crossings(z, level):
        ids = np.flatnonzero((z[:-1] < level) & (z[1:] >= level))
        return t[ids] + (level - z[ids]) * (t[ids + 1] - t[ids]) / (z[ids + 1] - z[ids])

    def qualified(z):
        pre = crossings(-z, -0.4)
        mid = crossings(z, 0.5)
        post = crossings(z, 0.6)
        if z[0] <= 0.4:
            pre = np.r_[t[0], pre]
        if not len(post) or not len(pre) or not len(mid):
            return np.array([])
        # One transition per excursion from <=40% to >=60%.
        ends = np.unique(np.searchsorted(post, pre))
        ends = ends[ends < len(post)]
        starts = pre[np.searchsorted(pre, post[ends]) - 1]
        ids = np.searchsorted(mid, starts)
        ids = ids[ids < len(mid)]
        return mid[ids]

    r = qualified(y)
    d = qualified(1 - y)
    if len(r) < 4 or len(d) < 3:
        return {}
    periods = np.diff(r)
    period = float(np.median(periods))
    if period < 5 * (t[1] - t[0]) or np.std(periods) / period > 0.12:
        return {}
    idx = np.searchsorted(d, r[:-1])
    m = idx < len(d)
    width = d[idx[m]] - r[:-1][m]
    width = width[(width > 0) & (width < period)]
    if len(width) < 3:
        return {}
    res = dict(
        period=period,
        frequency=1 / period,
        jitter=float(np.std(periods)),
        width=float(np.median(width)),
    )
    # Time at the 50% crossing is meaningful even for a sine; duty/rise require plateaus.
    if np.mean((y < 0.08) | (y > 0.92)) > 0.7:
        res["duty"] = 100 * res["width"] / period
        for key, z, center in (("rise", y, r), ("fall", 1 - y, d)):
            bottom = crossings(z, 0.1)
            top = crossings(z, 0.9)
            a = np.searchsorted(bottom, center) - 1
            b = np.searchsorted(top, center)
            mask = (a >= 0) & (b < len(top))
            spans = top[b[mask]] - bottom[a[mask]]
            spans = spans[(spans >= 2 * (t[1] - t[0])) & (spans < period / 2)]
            if len(spans) >= 3:
                res[key] = float(np.median(spans))
    else:
        res.pop("width")
    return res


def analyze(trace, c=Config()):
    t = trace.time
    step = validate(t)
    fs = 1 / step
    warnings = []
    raw = filtered(trace.volts, fs, c)
    if c.mode != "无":
        warnings.append("使用" + c.mode + "滤波，记录两端可能存在边界效应。")
    if c.start is not None:
        if c.start < t[0] - step * 0.01 or c.stop > t[-1] + 1.01 * step:
            raise ValueError("选区超出记录范围，请检查两个记录的时间轴。")
        i, j = np.searchsorted(t, [c.start, c.stop])
        t, raw = t[i:j], raw[i:j]
    n = len(raw)
    if n < 16:
        raise ValueError("选区不足 16 点，请扩大范围。")
    if not np.isfinite(raw).all():
        raise ValueError("滤波结果无效。")
    mean = float(raw.mean())
    ac = raw - mean
    values = dict(
        mean=mean,
        Vpp=float(np.ptp(raw)),
        max=float(raw.max()),
        min=float(raw.min()),
        rms=float(np.sqrt(np.mean(raw**2))),
        ac=float(np.sqrt(np.mean(ac**2))),
    )
    values.update(edges(t, raw))
    if "period" not in values:
        warnings.append("未检测到足够稳定的完整周期，频率和周期留空。")
    if (
        values["Vpp"]
        and max(np.mean(raw == raw.max()), np.mean(raw == raw.min())) > 0.05
    ):
        warnings.append("存在重复极值，请检查方波平台或量程削顶。")
    if not c.remove_dc:
        warnings.append("频谱保留直流，低频谱线可能受直流泄漏影响。")
    win = signal.get_window(WINDOWS[c.window], n)
    spec = abs(np.fft.rfft((ac if c.remove_dc else raw) * win))
    amp = spec / win.sum()
    psd = spec**2 / (fs * (win @ win))
    for v in [amp, psd]:
        v[1 : -1 if n % 2 == 0 else None] *= 2
    freq = np.fft.rfftfreq(n, step)
    df = fs / n
    candidates = signal.find_peaks(amp)[0]
    if amp[-1] > amp[-2]:
        candidates = np.append(candidates, len(amp) - 1)
    if not values["Vpp"]:
        candidates = []
    floor = max(1e-12, float(np.max(amp[1:])) * 0.01)
    peaks = [
        int(i) for i in sorted(candidates, key=lambda i: -amp[i])[:5] if amp[i] > floor
    ]
    if peaks:
        k = peaks[0]
        values.update(peak=float(freq[k]), amplitude=float(amp[k]))
        if k < 3:
            warnings.append("主峰靠近直流，建议增加采样时长。")
        if k > n * 0.4:
            warnings.append("主峰靠近奈奎斯特频率，建议提高采样率复测。")
    if c.band_lo or c.band_hi:
        if not c.band_lo < c.band_hi <= fs / 2 * (1 + 1e-10):
            raise ValueError("分析频带需满足 0 ≤ 下限 < 上限 ≤ 采样率的一半。")
        band = (freq >= c.band_lo - df * 1e-8) & (freq <= c.band_hi + df * 1e-8)
        if not band.any():
            raise ValueError("所选频带内没有频点。")
        values["band"] = float(np.sqrt(np.sum(psd[band]) * df))
    if not all(np.isfinite(v) for v in values.values()) or not np.isfinite(psd).all():
        raise ValueError("数值超出可分析范围。")
    return Result(
        trace,
        c,
        t,
        raw,
        freq,
        amp,
        psd,
        values,
        peaks,
        warnings,
        fs,
        df,
        float(np.max(abs(np.diff(t) / step - 1))),
    )


def summary(results, question=""):
    a = results[0]
    v = a.values
    lines = [
        f"记录 A 的峰峰值为 {fmt(v['Vpp'], 'V')}，交流有效值为 {fmt(v['ac'], 'V')}。"
    ]
    if a.peaks:
        lines.append(
            "最强候选谱峰位于 "
            + fmt(v["peak"], "Hz")
            + "，幅度 "
            + fmt(v["amplitude"], "Vpk")
            + "。"
        )
    if len(results) == 2:
        b = results[1]
        if not np.isclose(a.fs, b.fs, atol=0) or len(a.t) != len(b.t):
            lines.append("两次采集的采样率或点数不同，建议统一条件后再比较频谱。")
        u = b.values["ac"] - v["ac"]
        ratio = f"（{u / v['ac']:+.2%}）" if v["ac"] > 1e-12 else ""
        lines.append(
            "B 相对 A 的交流有效值变化为 "
            + fmt(u, "V")
            + ratio
            + "。请确认测点、探头及带宽一致。"
        )
    if any(w in question.lower() for w in ["噪", "干扰", "毛刺", "波动", "电源"]):
        lines.append(
            "交流有效值包含有用信号。建议比较无输入与正常工作时的记录，固定测点、带宽和采样率；单次采集无法定位干扰源。"
        )
    if any(w in question.lower() for w in ["频", "fft", "窗"]):
        lines.append(
            f"频点间隔为 {fmt(a.df, 'Hz')}。谱峰可能是谐波，非整周期采样会影响幅度。试用 Flat-top 核查幅度。"
        )
    if any(w in question.lower() for w in ["rms", "有效值", "均值"]):
        lines.append("总有效值包含直流分量。交流有效值是先减去均值再计算的 RMS。")
    for i, r in enumerate(results):
        lines.extend(f"{'AB'[i]} · " + w for w in r.warnings)
    return "\n".join(lines)
