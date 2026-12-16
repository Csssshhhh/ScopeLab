"""Coherent single-tone measurements on the unpadded discrete spectrum."""

import numpy as np

from analysis_core import fmt


def ratio_db(n, d):
    return float(20 * np.log10(n / d)) if n > 0 and d > 0 else None


def coherent(o, f0):
    k = round(f0 / o.df)
    n = len(o.x)
    if k < 3 or k * 2 >= n // 2 or abs(f0 / o.df - k) > 1e-5:
        raise ValueError(
            "基波须对应整数频点、至少包含三个周期，且二次谐波需低于奈奎斯特频率。"
        )
    bins = np.fft.rfft(o.x - o.x.mean()) / n
    amplitude = 2 * abs(bins[k])
    if amplitude <= max(np.max(abs(bins)) * 0.0001, 1e-12):
        raise ValueError("指定基波过小，请核对频率。")
    if max(abs(bins[k - 1]), abs(bins[k + 1])) > 0.01 * abs(bins[k]):
        raise ValueError(
            "基波相邻频点超过基波的 1%，可能有泄漏或邻近信号。请选取整数周期后重试。"
        )
    harmonics = np.arange(2, min(10, (len(o.x) - 1) // (2 * k)) + 1)
    powers = 2 * abs(bins) ** 2
    if n % 2 == 0:
        powers[-1] *= 0.5
    spurs = powers.copy()
    spurs[[0, k]] = 0
    distortion = spurs[harmonics * k].sum()
    floor = powers[k] * 1e-24
    noise = spurs.copy()
    noise[harmonics * k] = 0

    def db(v):
        return ratio_db(np.sqrt(powers[k]), np.sqrt(v)) if v > floor else None

    return dict(
        frequency_Hz=k * o.df,
        amplitude_Vpk=amplitude,
        phase_rad=float(np.angle(bins[k])),
        thd_percent=100 * np.sqrt(distortion / powers[k]),
        sinad_dB=db(spurs.sum()),
        snr_dB=db(noise.sum()),
        sfdr_dB=db(spurs.max()),
        harmonics={int(i): 2 * abs(bins[i * k]) for i in harmonics},
    )


def describe(results, f0):
    if not np.isfinite(f0) or f0 <= 0:
        raise ValueError("请输入正的基波频率。")
    readings = [coherent(o, f0) for o in results]
    lines = ["单音分析  /  矩形窗 · 去均值 · 仅限已知相干采样", ""]
    for j, (o, r) in enumerate(zip(results, readings)):
        lines.extend(
            [
                "AB"[j] + "    " + o.trace.name,
                "基波    "
                + fmt(r["frequency_Hz"], "Hz")
                + "     "
                + fmt(r["amplitude_Vpk"], "Vpk"),
                "THD    "
                + fmt(r["thd_percent"], "%")
                + "       SINAD    "
                + fmt(r["sinad_dB"], "dB"),
                "SNR    "
                + fmt(r["snr_dB"], "dB")
                + "       SFDR    "
                + fmt(r["sfdr_dB"], "dB"),
                "    ".join(
                    f"H{k}  {fmt(v, 'Vpk', 4) if v > r['amplitude_Vpk'] * 1e-12 else '—'}"
                    for k, v in r["harmonics"].items()
                ),
                "",
            ]
        )
    if len(readings) == 2:
        a, b = readings
        lines.append(
            "B / A 基波增益    "
            + fmt(ratio_db(b["amplitude_Vpk"], a["amplitude_Vpk"]), "dB")
        )
        u, v = results
        if (
            u.trace.sha == v.trace.sha
            and np.array_equal(u.t, v.t)
            and u.trace.mapping.get("tc", -1) >= 0
            and u.trace.mapping.get("tc") == v.trace.mapping.get("tc")
        ):
            phase = np.degrees(b["phase_rad"] - a["phase_rad"])
            lines.append(f"共同时间轴下 B − A 相位    {(phase + 180) % 360 - 180:.4g}°")
        else:
            lines.append("未确认共用时间轴，不估计相位差。")
    lines.extend(
        [
            "",
            "基于当前滤波与选区。只计入低于奈奎斯特频率的 2–10 次谐波。SNR 排除这些谐波，SINAD 计入，SFDR 使用最强非直流杂散。残余低于数值下限时显示 —。相邻频点检查不能保证相干采样，请核对信号源。",
        ]
    )
    return "\n".join(lines)
