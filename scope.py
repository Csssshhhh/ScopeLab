"""ScopeLab 0.1 · strict, offline reference implementation for one voltage channel."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks, windows

TIME = {"time_s": 1.0, "time_ms": 1e-3, "time_us": 1e-6, "time_ns": 1e-9}
VOLT = {"ch1_v": 1.0, "ch1_mv": 1e-3, "ch1_uv": 1e-6}
TOL = 1e-3


def load_csv(data):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    header = [s.strip().lower() for s in next(reader, [])]
    if len(header) != 2 or header[0] not in TIME or header[1] not in VOLT:
        raise ValueError(
            "只接受两列时域 CSV，如 time_s,ch1_V。请先确认数据类型及单位。"
        )
    rows = []
    for i, row in enumerate(reader, 2):
        if len(row) != 2:
            raise ValueError(f"第 {i} 行列数不对")
        try:
            rows.append([float(s) for s in row])
        except ValueError:
            raise ValueError(f"第 {i} 行缺失或非数值") from None
    if len(rows) < 16:
        raise ValueError("分析至少需要 16 点")
    t, x = (np.array(rows) * [TIME[header[0]], VOLT[header[1]]]).T
    if not np.all(np.isfinite(t)) or not np.all(np.isfinite(x)):
        raise ValueError("存在无穷值或 NaN，请检查源文件")
    return t, x


def analyze(t, x):
    dt = np.diff(t)
    if np.any(dt <= 0):
        raise ValueError("时间戳重复或倒序")
    step = float(np.median(dt))
    jitter = float(np.max(abs(dt / step - 1)))
    if jitter > TOL:
        raise ValueError(
            "采样间隔最大相对偏差超过 0.1%，请核对丢点或时间精度。未执行 FFT。"
        )
    n = len(x)
    dc = float(np.mean(x))
    ac = x - dc
    win = windows.hann(n, sym=False)
    amp = abs(np.fft.rfft(ac * win)) / win.sum()
    amp[1 : (-1 if n % 2 == 0 else None)] *= 2
    f = np.fft.rfftfreq(n, step)
    k = int(1 + np.argmax(amp[1:]))
    peaks = list(find_peaks(amp)[0])
    peaks = sorted(set(peaks + [k]), key=lambda i: -amp[i])
    floor = max(1e-12, 1e-10 * float(np.max(abs(x))), 0.01 * amp[k])
    if np.ptp(x) == 0:
        peaks = []
    candidates = [
        {"Hz": float(f[i]), "Vpk": float(amp[i])}
        for i in peaks
        if i > 0 and amp[i] > floor
    ][:3]
    metrics = dict(
        points=n,
        first_s=float(t[0]),
        last_s=float(t[-1]),
        sample_rate_Hz=1 / step,
        max_step_deviation=jitter,
        bin_Hz=1 / (n * step),
        mean_V=dc,
        min_V=float(x.min()),
        max_V=float(x.max()),
        Vpp=float(np.ptp(x)),
        rms_V=float(np.sqrt(np.mean(x * x))),
        ac_rms_V=float(np.sqrt(np.mean(ac * ac))),
        peaks=candidates,
        method="0.1 | all points | mean removed | periodic Hann | one-sided Vpk | no padding",
        peak_floor_V=float(floor),
    )
    return metrics, f, amp


def demo():
    t = np.arange(2000) / 100000
    angle = 2 * np.pi * 1000 * t
    x = 0.5 + np.sin(angle) + 0.1 * np.sin(3 * angle)
    return (
        "time_s,ch1_V\n" + "".join(f"{a:.9f},{b:.12f}\n" for a, b in zip(t, x))
    ).encode()


def report(folder, metrics, t, x, f, amp, label):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.family": ["Microsoft YaHei", "DejaVu Sans"],
            "axes.unicode_minus": False,
            "svg.fonttype": "path",
        }
    )
    fig = plt.figure(figsize=(12, 8), facecolor="#f4f7fa")
    ink, muted, teal = "#132c42", "#50677e", "#007d76"

    def put(xp, yp, s, size=11, color=ink, **kw):
        fig.text(xp, yp, s, color=color, fontsize=size, **kw)

    put(0.08, 0.934, "ScopeLab    /    单通道波形分析", 21, weight="bold")
    put(0.92, 0.935, label[:42], 11, teal, ha="right", parse_math=False)
    put(
        0.08,
        0.887,
        f"CH1    ·    {len(t):,} 点    ·    采样率 {metrics['sample_rate_Hz']:.7g} Hz    ·    频点间隔 {metrics['bin_Hz']:.6g} Hz    ·    全记录分析",
        11,
        muted,
    )
    for i, (name, key) in enumerate(
        [
            ("峰峰值", "Vpp"),
            ("直流均值", "mean_V"),
            ("总有效值", "rms_V"),
            ("交流有效值", "ac_rms_V"),
        ]
    ):
        put(0.08 + i * 0.218, 0.827, name, 11, muted)
        put(0.08 + i * 0.218, 0.78, f"{metrics[key]:.6g} V", 17, ink, weight="bold")
    for yp, title, a, b, color in [
        (0.493, "时域    /    电压 (V) · 时间 (ms)", (t - t[0]) * 1e3, x, teal),
        (
            0.166,
            "频域    /    单边峰值幅度 (Vpk) · 频率 (kHz)",
            f[1:] / 1e3,
            amp[1:],
            "#3659ae",
        ),
    ]:
        ax = fig.add_axes([0.08, yp, 0.84, 0.205])
        ax.plot(a, b, color=color, lw=1.45)
        ax.set_title(title, loc="left", fontsize=11, color=ink, pad=10)
        ax.set_xlim(a[0], a[-1])
        ax.tick_params(colors=muted, labelsize=9, length=0, pad=6)
        ax.grid(color="#e4ebf0")
        for spine in ax.spines.values():
            spine.set_visible(False)
    peaks = "      ".join(
        f"{p['Hz']:.6g} Hz  /  {p['Vpk']:.5g} Vpk" for p in metrics["peaks"]
    )
    put(0.08, 0.091, "候选谱峰     " + (peaks or "未检出"), 11, teal)
    put(
        0.08,
        0.045,
        "时间以首点为零。频谱去均值，使用周期 Hann 窗并校正增益，略去零频。谱峰不等同于基频，离散频点间的信号可能低估幅度。",
        9,
        muted,
    )
    for ext in ["png", "svg"]:
        fig.savefig(folder / ("report." + ext), dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description="无输入文件时生成模拟双频样例")
    ap.add_argument("source", type=Path, nargs="?")
    ap.add_argument("--out", type=Path, required=True, help="新目录，已有目录不会覆盖")
    args = ap.parse_args()
    try:
        data = args.source.read_bytes() if args.source else demo()
        t, x = load_csv(data)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            metrics, f, amp = analyze(t, x)
        label = args.source.name if args.source else "模拟数据 · 双频信号"
        metrics.update(source=label, sha256=hashlib.sha256(data).hexdigest())
        encoded = json.dumps(metrics, ensure_ascii=False, indent=2, allow_nan=False)
        args.out.mkdir(parents=True, exist_ok=False)
        if not args.source:
            (args.out / "demo.csv").write_bytes(data)
        (args.out / "metrics.json").write_text(encoded, encoding="utf-8")
        report(args.out, metrics, t, x, f, amp, label)
        print(encoded)
    except (ValueError, OSError, csv.Error, FloatingPointError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
