"""Two native Qt plots with min/max decimation, cursors, pan and zoom."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from analysis_core import fmt

GREEN = "#45e4bd"
GOLD = "#ffb969"
INK = "#d8e3ef"
MUTED = "#92a4bc"
GRID = "#233145"
BG = "#101925"
FONT = "Microsoft YaHei UI"
MONO = "Consolas"


def font(px=13, weight=400, family=FONT):
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(weight))
    return f


def line(p, x, y, X, Y, color, w=1, dash=False):
    pen = QPen(QColor(color), w)
    if dash:
        pen.setStyle(Qt.DashLine)
    p.setPen(pen)
    p.drawLine(QPointF(x, y), QPointF(X, Y))


def label(
    p, rect, txt, color=MUTED, px=12, align=Qt.AlignCenter, face=MONO, bold=False
):
    p.setPen(QColor(color))
    p.setFont(font(px, 600 if bold else 400, face))
    p.drawText(rect, align, txt)


def ticks(lo, hi, num):
    step = (hi - lo) / max(1, num)
    mag = 10.0 ** np.floor(np.log10(step))
    step = min(mag * i for i in [1, 2, 2.5, 5, 10] if mag * i >= step * 0.999999)
    return (
        np.arange(np.ceil(lo / step - 1e-9), np.floor(hi / step + 1e-9) + 1) * step
        + 0.0
    )


def factor(lo, hi, unit):
    if unit == "V²/Hz":
        return 1, unit
    if unit == "dB":
        return 1, unit
    m = max(abs(lo), abs(hi))
    n = int(np.clip(3 * np.floor(np.log10(m) / 3), -12, 9)) if m else 0
    return 10.0**n, {
        -12: "p",
        -9: "n",
        -6: "µ",
        -3: "m",
        0: "",
        3: "k",
        6: "M",
        9: "G",
    }[n] + unit


def slim(xs, ys, w):
    if len(xs) < w * 3:
        return xs, ys
    stride = int(np.ceil(len(xs) / w))
    size = (len(xs) // stride) * stride
    blocks = ys[:size].reshape(-1, stride)
    offsets = np.arange(0, size, stride)
    ids = np.column_stack(
        (blocks.argmin(axis=1) + offsets, blocks.argmax(axis=1) + offsets)
    )
    ids = np.r_[np.sort(ids, axis=1).ravel(), np.arange(size, len(xs))]
    return xs[ids], ys[ids]


def draw_chart(
    p,
    rect,
    results,
    frequency=False,
    scale="Vpk",
    limits=None,
    light=False,
    cursors=None,
    hover=None,
):
    p.save()
    p.translate(rect.x(), rect.y())
    w, h = rect.width(), rect.height()
    r = QRectF(75, 12, w - 94, h - 46)
    grid = "#dee6ed" if light else GRID
    muted = "#47576b" if light else MUTED
    colors = ("#007769", "#b2580c") if light else (GREEN, GOLD)
    series = []
    for o in results:
        if frequency:
            x, y = o.freq, o.amp
            if scale == "dB":
                y = 20 * np.log10(np.maximum(y, 1e-9))
            if scale == "PSD":
                y = o.psd
        else:
            x, y = o.t, o.x
        series.append((x, y))
    x0, x1 = limits or (min(x[0] for x, y in series), max(x[-1] for x, y in series))
    visible = []
    for x, y in series:
        i = max(0, x.searchsorted(x0) - 1)
        j = x.searchsorted(x1, side="right") + 1
        visible.append((x[i:j], y[i:j]))
    parts = [y for x, y in visible if len(y)]
    lo = min((float(np.min(y)) for y in parts), default=0.0)
    hi = max((float(np.max(y)) for y in parts), default=1.0)
    pad = (hi - lo) * 0.15 or max(0.01, abs(hi) * 0.1)
    lo -= pad
    hi += pad
    if frequency and scale != "dB":
        lo = 0.0

    def xp(val):
        return r.left() + r.width() * (val - x0) / (x1 - x0)

    def yp(val):
        return r.bottom() - r.height() * (val - lo) / (hi - lo)

    sx, ux = factor(x0, x1, "Hz" if frequency else "s")
    sy, uy = factor(
        lo, hi, {"PSD": "V²/Hz", "Vpk": "Vpk", "dB": "dB"}[scale] if frequency else "V"
    )
    for v in ticks(x0, x1, max(2, int(r.width() / 90))):
        a = xp(v)
        line(p, a, r.top(), a, r.bottom(), grid)
        label(p, QRectF(a - 48, r.bottom() + 5, 96, 22), f"{v / sx:.6g} {ux}", muted)
    for v in ticks(lo, hi, max(2, int(r.height() / 36))):
        a = yp(v)
        line(
            p,
            r.left(),
            a,
            r.right(),
            a,
            grid if abs(v) > 1e-20 or light else "#384c63",
            1,
            not frequency and abs(v) < 1e-20,
        )
        label(
            p,
            QRectF(0, a - 11, 66, 22),
            f"{v / sy:.5g}",
            muted,
            12,
            Qt.AlignVCenter | Qt.AlignRight,
        )
    label(p, QRectF(1, 0, 46, 16), uy, muted, 11)
    line(p, r.left(), r.bottom(), r.right(), r.bottom(), grid)
    p.setRenderHint(QPainter.Antialiasing)
    p.save()
    p.setClipRect(r.adjusted(-1, -1, 1, 1))
    for idx, (x, y) in reversed(list(enumerate(visible))):
        if len(x) == 0:
            continue
        xx, yy = slim(x, y, int(r.width()))
        a = xp(xx)
        b = yp(yy)
        path = QPainterPath(QPointF(a[0], b[0]))
        for m, n in zip(a[1:], b[1:]):
            path.lineTo(float(m), float(n))
        if not light:
            grad = QLinearGradient(0, r.top(), 0, r.bottom())
            grad.setColorAt(0, QColor(("#24" if not idx else "#13") + colors[idx][1:]))
            grad.setColorAt(1, QColor("#03" + colors[idx][1:]))
            area = QPainterPath(path)
            area.lineTo(a[-1], r.bottom())
            area.lineTo(a[0], r.bottom())
            p.fillPath(area, grad)
        pen = QPen(QColor(colors[idx]), 1.6 if not idx else 1.4)
        if light and idx:
            pen.setStyle(Qt.DashLine)
        p.strokePath(path, pen)
    p.restore()
    if frequency:
        prev = []
        for k in results[0].peaks[:3]:
            fx = series[0][0][k]
            if fx < x0 or fx > x1:
                continue
            xx, yy = xp(fx), yp(series[0][1][k])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colors[0]))
            p.drawEllipse(QPointF(xx, yy), 3.4, 3.4)
            center = min(max(r.left() + 38, xx), r.right() - 38)
            if not any(abs(center - old) < 80 for old in prev):
                label(
                    p,
                    QRectF(center - 46, max(-2, yy - 26), 92, 22),
                    fmt(fx, "Hz", 4),
                    colors[0],
                    12,
                    bold=True,
                )
                prev.append(center)
    if cursors:
        a, b = [xp(v) for v in cursors]
        p.fillRect(
            QRectF(min(a, b), r.top(), abs(a - b), r.height()).intersected(r),
            QColor("#186aa4ff"),
        )
        for i, xx in enumerate([a, b]):
            if r.left() <= xx <= r.right():
                line(p, xx, r.top(), xx, r.bottom(), "#80b6ff", 1, True)
                p.fillRect(QRectF(xx - 9, r.top(), 18, 17), QColor("#8abdff"))
                label(p, QRectF(xx - 9, r.top(), 18, 17), str(i + 1), BG)
    if hover is not None and x0 <= hover <= x1:
        xx = xp(hover)
        line(p, xx, r.top(), xx, r.bottom(), "#95a9c1", 1, True)
        vals = []
        for j, (x, y) in enumerate(series):
            if x[0] <= hover <= x[-1]:
                i = min(len(x) - 1, x.searchsorted(hover))
                if i > 0 and abs(x[i - 1] - hover) < abs(x[i] - hover):
                    i -= 1
                vals.append(
                    (
                        "AB"[j]
                        + "   "
                        + fmt(
                            y[i],
                            {"PSD": "V²/Hz", "dB": "dB", "Vpk": "Vpk"}[scale]
                            if frequency
                            else "V",
                            6,
                        ),
                        colors[j],
                    )
                )
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(colors[j]))
                p.drawEllipse(QPointF(xp(x[i]), yp(y[i])), 4, 4)
        left = xx + 12 if xx < r.right() - 185 else xx - 177
        box = QRectF(left, r.top() + 8, 164, 32 + len(vals) * 21)
        p.setPen(QPen(QColor("#394c64")))
        p.setBrush(QColor("#f1172435"))
        p.drawRoundedRect(box, 6, 6)
        for j, (txt, c) in enumerate(
            [(fmt(hover, "Hz" if frequency else "s", 7), INK)] + vals
        ):
            label(
                p,
                QRectF(left + 10, r.top() + 13 + j * 21, 145, 20),
                txt,
                c,
                13,
                Qt.AlignLeft | Qt.AlignVCenter,
            )
    p.restore()


class Chart(QWidget):
    changed = Signal()

    def __init__(self, frequency=False):
        super().__init__()
        self.frequency = frequency
        self.scale = "Vpk"
        self.results = []
        self.cursor_mode = False
        self.drag = None
        self.setMouseTracking(True)
        self.setMinimumSize(320, 132)
        self.setCursor(Qt.CrossCursor)
        self.reset()

    def reset(self):
        self.limits = None
        self.hover = None
        self.cursors = None
        self.update()
        self.changed.emit()

    def domain(self):
        xs = [o.freq if self.frequency else o.t for o in self.results]
        end = max(x[-1] for x in xs)
        if self.frequency and self.limits is None:
            peaks = [o.freq[k] for o in self.results for k in o.peaks[:4]]
            if peaks:
                return 0, min(
                    end, max(max(peaks) * 1.35, max(o.df for o in self.results) * 50)
                )
        return min(x[0] for x in xs), end

    def full(self):
        self.reset()
        if self.frequency:
            self.limits = 0, max(o.freq[-1] for o in self.results)
            self.update()

    def view(self):
        return self.limits or self.domain()

    def paintEvent(self, event):
        if not self.results:
            return
        p = QPainter(self)
        try:
            draw_chart(
                p,
                QRectF(self.rect()),
                self.results,
                self.frequency,
                self.scale,
                self.view(),
                False,
                self.cursors,
                self.hover,
            )
        finally:
            p.end()

    def value(self, pos):
        a, b = self.view()
        return a + (b - a) * min(1, max(0, (pos.x() - 75) / (self.width() - 94)))

    def setview(self, a, b):
        if self.frequency:
            lo, hi = 0, max(o.freq[-1] for o in self.results)
        else:
            lo, hi = self.domain()
        span = min(hi - lo, max(b - a, (hi - lo) * 1e-7))
        start = max(lo, min(a, hi - span))
        self.limits = (start, start + span)
        self.update()

    def wheelEvent(self, event):
        if not self.results:
            return
        v = self.value(event.position())
        a, b = self.view()
        f = 0.78 if event.angleDelta().y() > 0 else 1 / 0.78
        self.setview(v + (a - v) * f, v + (b - v) * f)

    def mousePressEvent(self, event):
        if not self.results:
            return
        if event.button() == Qt.RightButton:
            self.reset()
            return
        self.drag = (event.position().x(), self.view())
        if (
            self.cursor_mode
            or event.modifiers() & Qt.ShiftModifier
            and not self.frequency
        ):
            v = self.value(event.position())
            self.cursors = (v, v)
            self.drag = ("gate", v)

    def mouseMoveEvent(self, event):
        if not self.results:
            return
        self.hover = self.value(event.position())
        if self.drag is not None:
            px, limits = self.drag
            if px == "gate":
                self.cursors = tuple(sorted([limits, self.hover]))
                self.changed.emit()
            else:
                a, b = limits
                delta = (px - event.position().x()) * (b - a) / (self.width() - 94)
                self.setview(a + delta, b + delta)
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def mouseDoubleClickEvent(self, event):
        self.drag = None
        self.full()
