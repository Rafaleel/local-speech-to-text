"""Per-theme pill skins: each theme repaints the whole pill (case, buttons, status visuals, waveform)."""
import math
import random
import time

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QBrush, QColor, QFont, QLinearGradient, QPainterPath, QPen, QPolygonF, QRadialGradient
)

from src.ui import themes

NOPEN = Qt.PenStyle.NoPen
NOBRUSH = Qt.BrushStyle.NoBrush
CENTER = Qt.AlignmentFlag.AlignCenter


def C(color: str, alpha: int = 255) -> QColor:
    return themes.qcolor(color, alpha)


def mix(a: str, b: str, f: float) -> QColor:
    x, y = QColor(a), QColor(b)
    return QColor(*(int(u + (v - u) * f) for u, v in
                    ((x.red(), y.red()), (x.green(), y.green()), (x.blue(), y.blue()))))


def vgrad(rect: QRectF, top: QColor, bottom: QColor) -> QLinearGradient:
    grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    grad.setColorAt(0, top)
    grad.setColorAt(1, bottom)
    return grad


def stair_path(rect: QRectF, c: float) -> QPainterPath:
    l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    pts = [(l + 2*c, t), (r - 2*c, t), (r - 2*c, t + c), (r - c, t + c), (r - c, t + 2*c), (r, t + 2*c),
           (r, b - 2*c), (r - c, b - 2*c), (r - c, b - c), (r - 2*c, b - c), (r - 2*c, b), (l + 2*c, b),
           (l + 2*c, b - c), (l + c, b - c), (l + c, b - 2*c), (l, b - 2*c),
           (l, t + 2*c), (l + c, t + 2*c), (l + c, t + c), (l + 2*c, t + c)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    path.closeSubpath()
    return path


def chamfer_path(rect: QRectF, cuts: tuple) -> QPainterPath:
    """cuts = (top-left, top-right, bottom-right, bottom-left) chamfer sizes."""
    l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    tl, tr, br, bl = cuts
    pts = [(l + tl, t), (r - tr, t), (r, t + tr), (r, b - br), (r - br, b), (l + bl, b), (l, b - bl), (l, t + tl)]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    path.closeSubpath()
    return path


def pixels(p, cx, cy, rows, scale, color):
    """Draw a bitmap of '0'/'1' rows centered on (cx, cy)."""
    p.setPen(NOPEN)
    p.setBrush(color)
    x0 = cx - len(rows[0]) * scale / 2
    y0 = cy - len(rows) * scale / 2
    for j, row in enumerate(rows):
        for i, bit in enumerate(row):
            if bit == "1":
                p.drawRect(QRectF(x0 + i * scale, y0 + j * scale, scale, scale))


def bars(p, rect, levels, t, glow=False):
    """Default waveform: rounded bars fading in from the left."""
    p.setPen(NOPEN)
    for index, level in enumerate(levels):
        height = 2 + level * (rect.height() - 3)
        bar = QRectF(index * 6, (rect.height() - height) / 2, 3, height)
        if glow:
            p.setBrush(C(t["ink"], 30))
            p.drawRoundedRect(bar.adjusted(-1.5, -1.5, 1.5, 1.5), 3, 3)
        p.setBrush(C(t["ink"], 100 + index * 11))
        p.drawRoundedRect(bar, 1.5, 1.5)


def seg_wave(p, rect, levels, t, cell=3, gap=1, step=6):
    rows = max(1, int(rect.height() // (cell + gap)))
    for index, level in enumerate(levels):
        lit = max(1, round(level * rows))
        for k in range(lit):
            top = k == lit - 1 and lit > 3
            p.setBrush(C("#ffffff", 220) if top else C(t["ink"], 120 + index * 9))
            p.drawRect(QRectF(index * step, rect.height() - (k + 1) * (cell + gap) + gap, cell, cell))


def default_status(p, ctx, t):
    """Centered growing glow while transcribing, check on success, '!' on error."""
    track = ctx.track
    cx, cy = track.center().x(), track.center().y()
    p.setPen(NOPEN)
    if ctx.state == "transcribing":
        half = ctx.phase * track.width() / 2
        glow = QLinearGradient(cx - half, 0, cx + half, 0)
        glow.setColorAt(0.0, C(t["glow"], 0))
        glow.setColorAt(0.5, C(t["glow"], int(230 * (1 - ctx.phase)) + 25))
        glow.setColorAt(1.0, C(t["glow"], 0))
        p.setBrush(QBrush(glow))
        p.drawRoundedRect(QRectF(cx - half, cy - 1.5, 2 * half, 3), 1.5, 1.5)
    elif ctx.state in ("success", "error"):
        ok = ctx.state == "success"
        p.setPen(QPen(C(t["glow"] if ok else t["err"]), 2.2, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if ok:
            p.drawPolyline([QPointF(cx - 6, cy), QPointF(cx - 2, cy + 4), QPointF(cx + 6, cy - 4)])
        else:
            p.drawLine(QPointF(cx, cy - 6), QPointF(cx, cy + 1))
            p.drawPoint(QPointF(cx, cy + 6))


class Skin:
    size = (282, 54)
    margins = (10, 8, 10, 8)
    spacing = 9
    record = 36
    trail = 32
    audio_margins = (8, 8)
    antialias = True
    blinks = False
    trail_icons = True  # False when the skin draws the menu/cancel buttons as objects of its own
    header_pad = 0  # extra room under the window header for the skin's ornament
    row_inset = 0  # extra left room in history rows for the skin's mark

    def body(self, p, ctx, t):
        raise NotImplementedError

    def button(self, p, r, kind, t, st):
        c = C(t["err"] if st.recording else t["accent"])
        if kind == "record":
            c.setAlpha(150 if st.recording else 46)
        else:
            c = C(t["text"], 26 if st.hover else 0)
        if st.hover and kind == "record":
            c.setAlpha(c.alpha() + 32)
        p.setPen(NOPEN)
        p.setBrush(c)
        p.drawEllipse(r)

    def status(self, p, ctx, t):
        default_status(p, ctx, t)

    def wave(self, p, rect, levels, t):
        bars(p, rect, levels, t)

    # Window hooks: themes that are a real object carry it into the history/settings windows.
    def header(self, p, rect, t, tab):
        pass

    def row(self, p, rect, t, duration):
        pass

    def section(self, p, rect, t, _=None):
        pass

    def empty(self, p, rect, t, searching):
        pass


class Glass(Skin):
    def body(self, p, ctx, t):
        rect = QRectF(0, 0, ctx.w, ctx.h).adjusted(1.5, 1.5, -1.5, -1.5)
        top, bot = QColor(t["pill_top"]), QColor(t["pill_bot"])
        if ctx.rec:
            err = QColor(t["err"])
            top = QColor((top.red() * 3 + err.red()) // 4, (top.green() * 3 + err.green()) // 4,
                         (top.blue() * 3 + err.blue()) // 4)
        top.setAlpha(t["pill_alpha"])
        bot.setAlpha(t["pill_alpha"])
        p.setBrush(QBrush(vgrad(rect, top, bot)))
        p.setPen(QPen(C(t["err"] if ctx.rec else t["rim"], 190), 1.2))
        p.drawRoundedRect(rect, t["pill_r"], t["pill_r"])


    def status(self, p, ctx, t):
        if ctx.state not in ("idle", "settling"):
            default_status(p, ctx, t)
            return
        cx, cy = ctx.track.center().x(), ctx.track.center().y()
        p.setPen(NOPEN)
        for dx, r, a in ((-16, 2.4, 110), (0, 3.2, 230), (16, 2.4, 110)):
            p.setBrush(C(t["rim"], a))
            p.drawEllipse(QPointF(cx + dx, cy), r, r)


class Terminal(Skin):
    size = (330, 62)
    margins = (10, 20, 10, 6)
    blinks = True

    def _mono(self, t, size, bold=True):
        font = QFont(t["font"], size)
        font.setBold(bold)
        return font

    def body(self, p, ctx, t):
        r = QRectF(1, 1, ctx.w - 2, ctx.h - 2)
        p.setBrush(C("#040704", 248))
        p.setPen(QPen(C(t["accent"], 150), 1))
        p.drawRoundedRect(r, 3, 3)
        clip = QPainterPath()
        clip.addRoundedRect(r, 3, 3)
        p.save()
        p.setClipPath(clip)
        p.setPen(NOPEN)
        p.setBrush(C(t["accent"], 34))
        p.drawRect(QRectF(1, 1, ctx.w - 2, 14))
        for i, color in enumerate((t["err"], "#d8c04a", t["accent"])):
            p.setBrush(C(color, 190))
            p.drawRect(QRectF(8 + i * 10, 5, 6, 6))
        p.setFont(self._mono(t, 7, False))
        p.setPen(C(t["muted"]))
        p.drawText(QRectF(0, 1, ctx.w, 14), CENTER, "voice-to-text — zsh")
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        for y in range(16, int(ctx.h), 3):
            p.drawLine(0, y, int(ctx.w), y)
        p.restore()

    def button(self, p, r, kind, t, st):
        color = t["err"] if st.recording else t["accent"]
        p.setBrush(C(color, 190) if st.recording else C(color, 40 if st.hover else 0))
        p.setPen(QPen(C(color, 200 if kind == "record" or st.hover else 0), 1))
        p.drawRect(r.adjusted(1, 1, -1, -1))

    def status(self, p, ctx, t):
        tr, cy = ctx.track, ctx.track.center().y()
        p.setFont(self._mono(t, 14))
        if ctx.state in ("idle", "settling"):
            p.setPen(C(t["accent"]))
            p.drawText(QPointF(tr.left() + 6, cy + 5), "$")
            if ctx.blink:
                p.setPen(NOPEN)
                p.setBrush(C(t["accent"]))
                p.drawRect(QRectF(tr.left() + 22, cy - 7, 9, 14))
        elif ctx.state == "transcribing":
            cells, lit = 13, 1 + int(ctx.phase * 7)
            start = tr.center().x() - cells * 8 / 2
            p.setPen(NOPEN)
            for i in range(cells):
                on = abs(i - cells // 2) < lit
                p.setBrush(C(t["accent"], 235 if on else 38))
                p.drawRect(QRectF(start + i * 8, cy - 5, 6, 10))
        elif ctx.state in ("success", "error"):
            ok = ctx.state == "success"
            p.setPen(C(t["accent"] if ok else t["err"]))
            p.drawText(tr, CENTER, "OK" if ok else "ERR")

    def wave(self, p, rect, levels, t):
        seg_wave(p, rect, levels, t, cell=3, gap=1)


class Hud(Skin):
    size = (304, 58)
    margins = (14, 8, 14, 8)
    record = 34
    antialias = True

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        r = QRectF(1, 1, w - 2, h - 2)
        path = chamfer_path(r, (12, 0, 12, 0))
        p.setBrush(QBrush(vgrad(r, C(t["pill_top"], t["pill_alpha"]), C(t["pill_bot"], t["pill_alpha"]))))
        p.setPen(QPen(C(t["err"] if ctx.rec else t["accent"], 170), 1))
        p.drawPath(path)
        p.save()
        p.setClipPath(path)
        p.setPen(QPen(C(t["accent"], 12), 1))
        for x in range(0, int(w), 12):
            p.drawLine(x, 0, x, int(h))
        p.setPen(QPen(C(t["accent"], 85), 1))
        for i, x in enumerate(range(8, int(w) - 8, 6)):
            p.drawLine(x, int(h) - 3, x, int(h) - (7 if i % 5 == 0 else 5))
        p.restore()
        p.setPen(QPen(C(t["accent"]), 2))
        for cx, cy, dx, dy in ((r.right(), r.top(), -1, 1), (r.left(), r.bottom(), 1, -1)):
            p.drawLine(QPointF(cx, cy + dy * 10), QPointF(cx, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * 10, cy))
        p.setPen(NOPEN)
        p.setBrush(C(t["accent"], 190))
        p.drawRect(QRectF(0, 18, 3, h - 36))
        p.drawRect(QRectF(w - 3, 18, 3, h - 36))

    def button(self, p, r, kind, t, st):
        color = t["err"] if st.recording else t["accent"]
        plate = chamfer_path(r.adjusted(1, 1, -1, -1), (7, 0, 7, 0))
        p.setBrush(C(color, 150 if st.recording else (60 if st.hover else 30)))
        p.setPen(QPen(C(color, 210), 1))
        p.drawPath(plate)
        if kind == "record":
            p.setPen(QPen(C(color, 130), 1))
            p.drawLine(QPointF(r.left() + 3, r.bottom() + 1), QPointF(r.right() - 3, r.bottom() + 1))

    def status(self, p, ctx, t):
        tr, cx, cy = ctx.track, ctx.track.center().x(), ctx.track.center().y()
        p.setPen(NOPEN)
        if ctx.state in ("idle", "settling"):
            for i in range(-3, 4):
                p.setBrush(C(t["accent"], 220 if i == 0 else 70 - abs(i) * 12))
                p.drawRect(QRectF(cx + i * 12 - 3, cy - 3, 6, 6))
        elif ctx.state == "transcribing":
            count = 21
            half = ctx.phase * count / 2
            for i in range(count):
                dist = abs(i - count // 2)
                alpha = int(235 * max(0.0, 1 - dist / max(half, 1))) if dist <= half else 30
                p.setBrush(C(t["accent"], max(alpha, 30)))
                p.drawRect(QRectF(cx + (i - count // 2) * 7 - 2.5, cy - 4, 5, 8))
        elif ctx.state == "success":
            p.setPen(QPen(C(t["accent"]), 2))
            p.setBrush(NOBRUSH)
            p.drawEllipse(QPointF(cx, cy), 10, 10)
            p.drawPolyline([QPointF(cx - 5, cy), QPointF(cx - 1, cy + 4), QPointF(cx + 5, cy - 4)])
        elif ctx.state == "error":
            p.setPen(QPen(C(t["err"]), 2))
            p.setBrush(NOBRUSH)
            p.drawPolygon(QPolygonF([QPointF(cx, cy - 10), QPointF(cx + 11, cy + 8), QPointF(cx - 11, cy + 8)]))
            p.drawLine(QPointF(cx, cy - 3), QPointF(cx, cy + 2))

    def wave(self, p, rect, levels, t):
        seg_wave(p, rect, levels, t, cell=2, gap=1)


class Wood(Skin):
    size = (300, 68)
    margins = (14, 9, 14, 12)
    record = 40
    trail = 32
    audio_margins = (10, 10)

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        r = QRectF(2, 2, w - 4, h - 8)
        p.setPen(NOPEN)
        p.setBrush(C("#000000", 95))
        p.drawRoundedRect(r.translated(0, 4), 13, 13)
        p.setBrush(QBrush(vgrad(r, C(t["pill_top"]), C(t["pill_bot"]))))
        p.setPen(QPen(C("#1a0b03", 230), 1.3))
        p.drawRoundedRect(r, 13, 13)
        clip = QPainterPath()
        clip.addRoundedRect(r, 13, 13)
        p.save()
        p.setClipPath(clip)
        p.setBrush(NOBRUSH)
        for i, y in enumerate(range(int(r.top()) + 2, int(r.bottom()), 3)):
            dark = i % 3 != 0
            p.setPen(QPen(C("#1a0900", 38 + (i % 4) * 9) if dark else C("#ffd9a0", 26), 1))
            grain = QPainterPath(QPointF(r.left(), y))
            grain.cubicTo(w * .28, y - 2 - i % 3, w * .62, y + 2 + i % 2, r.right(), y - 1 + i % 2)
            p.drawPath(grain)
        for k in range(4):  # knot
            p.setPen(QPen(C("#1a0900", 44), 1))
            p.drawEllipse(QPointF(w * .67, r.center().y() - 6), 14 + k * 5, 6 + k * 2.4)
        p.restore()
        p.setPen(QPen(C("#ffe1b0", 105), 1.2))
        p.drawLine(QPointF(r.left() + 13, r.top() + 1.5), QPointF(r.right() - 13, r.top() + 1.5))
        p.setPen(QPen(C("#000000", 90), 1.2))
        p.drawLine(QPointF(r.left() + 13, r.bottom() - 1.5), QPointF(r.right() - 13, r.bottom() - 1.5))
        for sx, sy in ((r.left() + 8, r.top() + 8), (r.right() - 8, r.top() + 8),
                       (r.left() + 8, r.bottom() - 8), (r.right() - 8, r.bottom() - 8)):
            self._screw(p, sx, sy)
        slot = ctx.track.adjusted(-3, 5, 3, -5)
        p.setPen(QPen(C("#000000", 140), 1.2))
        p.setBrush(C("#1b0c04", 150))
        p.drawRoundedRect(slot, 9, 9)
        p.setPen(QPen(C("#ffd9a0", 70), 1))
        p.drawLine(QPointF(slot.left() + 9, slot.bottom() + 1.5), QPointF(slot.right() - 9, slot.bottom() + 1.5))

    @staticmethod
    def _screw(p, x, y):
        grad = QRadialGradient(QPointF(x - 1, y - 1), 4.5)
        grad.setColorAt(0, C("#f3d58a"))
        grad.setColorAt(1, C("#7a5018"))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(C("#2a1507"), 0.8))
        p.drawEllipse(QPointF(x, y), 3.3, 3.3)
        p.setPen(QPen(C("#2a1507", 220), 1))
        p.drawLine(QPointF(x - 2, y + 1.2), QPointF(x + 2, y - 1.2))

    def button(self, p, r, kind, t, st):
        radius = min(r.width(), r.height()) / 2 - 2
        c = r.center()
        off = 1.2 if st.pressed else 0
        p.setPen(NOPEN)
        p.setBrush(C("#000000", 115))
        p.drawEllipse(QPointF(c.x(), c.y() + 2), radius, radius)
        rg = QRadialGradient(QPointF(c.x() - radius * .3, c.y() - radius * .35 + off), radius * 1.25)
        rg.setColorAt(0, C("#fbe9a6"))
        rg.setColorAt(.45, C("#d6a443"))
        rg.setColorAt(1, C("#744a12"))
        p.setBrush(QBrush(rg))
        p.setPen(QPen(C("#341d07"), 1.3))
        p.drawEllipse(QPointF(c.x(), c.y() + off), radius, radius)
        dish = QLinearGradient(c.x(), c.y() - radius, c.x(), c.y() + radius)
        dish.setColorAt(0, C("#7d5216", 160))
        dish.setColorAt(1, C("#f3d98f", 140))
        p.setBrush(QBrush(dish))
        p.setPen(NOPEN)
        p.drawEllipse(QPointF(c.x(), c.y() + off), radius * .68, radius * .68)
        if st.recording:
            p.setBrush(NOBRUSH)
            p.setPen(QPen(C(t["err"], 230), 2.2))
            p.drawEllipse(QPointF(c.x(), c.y() + off), radius * .86, radius * .86)
        if st.hover:
            p.setPen(NOPEN)
            p.setBrush(C("#ffffff", 30))
            p.drawEllipse(QPointF(c.x(), c.y() + off), radius, radius)

    def status(self, p, ctx, t):
        tr, cx, cy = ctx.track, ctx.track.center().x(), ctx.track.center().y()
        if ctx.state in ("idle", "settling"):
            p.setPen(QPen(C("#000000", 130), 1))
            p.drawLine(QPointF(cx - 34, cy), QPointF(cx + 34, cy))
            p.setPen(QPen(C("#ffd9a0", 70), 1))
            p.drawLine(QPointF(cx - 34, cy + 1), QPointF(cx + 34, cy + 1))
            p.setPen(NOPEN)
            p.setBrush(C("#000000", 130))
            p.drawPolygon(QPolygonF([QPointF(cx, cy - 4), QPointF(cx + 4, cy), QPointF(cx, cy + 4), QPointF(cx - 4, cy)]))
            return
        if ctx.state == "transcribing":
            radius = max(4.0, ctx.phase * tr.width() / 2)
            glow = QRadialGradient(QPointF(cx, cy), radius)
            glow.setColorAt(0, C(t["glow"], int(210 * (1 - ctx.phase)) + 30))
            glow.setColorAt(1, C(t["glow"], 0))
            p.setPen(NOPEN)
            p.setBrush(QBrush(glow))
            p.drawEllipse(QPointF(cx, cy), radius, min(radius, tr.height() / 2 - 3))
        default_status(p, ctx, t)

    def wave(self, p, rect, levels, t):
        bars(p, rect, levels, t, glow=True)


class Eco(Skin):
    size = (292, 62)
    margins = (14, 9, 14, 9)
    record = 40

    @staticmethod
    def _leaf(p, x, y, length, angle, alpha):
        p.save()
        p.translate(x, y)
        p.rotate(angle)
        leaf = QPainterPath(QPointF(0, 0))
        leaf.quadTo(length * .5, -length * .42, length, 0)
        leaf.quadTo(length * .5, length * .42, 0, 0)
        p.setPen(QPen(C("#b4ffc7", alpha), 0.8))
        p.setBrush(C("#7dff9b", alpha // 3))
        p.drawPath(leaf)
        p.drawLine(QPointF(0, 0), QPointF(length * .9, 0))
        p.restore()

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        r = QRectF(3, 3, w - 6, h - 6)
        for width, a in ((7, 18), (4, 36)):
            p.setBrush(NOBRUSH)
            p.setPen(QPen(C(t["glow"], a), width))
            p.drawRoundedRect(r, h / 2 - 3, h / 2 - 3)
        p.setBrush(QBrush(vgrad(r, C(t["pill_top"], 232), C(t["pill_bot"], 238))))
        p.setPen(QPen(C(t["err"] if ctx.rec else t["rim"], 190), 1.2))
        p.drawRoundedRect(r, h / 2 - 3, h / 2 - 3)
        path = QPainterPath()
        path.addRoundedRect(r, h / 2 - 3, h / 2 - 3)
        p.save()
        p.setClipPath(path)
        glow = QRadialGradient(QPointF(w / 2, h / 2), w * .42)
        glow.setColorAt(0, C(t["glow"], 46))
        glow.setColorAt(1, C(t["glow"], 0))
        p.setPen(NOPEN)
        p.setBrush(QBrush(glow))
        p.drawRect(r)
        self._leaf(p, r.left() + 62, r.bottom() + 2, 30, -52, 90)
        self._leaf(p, r.right() - 60, r.top() - 2, 30, 128, 90)
        self._leaf(p, r.center().x() + 30, r.bottom() + 3, 22, -110, 70)
        for i, (fx, fy) in enumerate(((.3, .3), (.52, .78), (.7, .22), (.83, .66), (.18, .72))):
            a = 90 + int(80 * math.sin(ctx.ms / 450 + i * 1.7))
            p.setBrush(C("#f4ffb0", max(a, 20)))
            p.drawEllipse(QPointF(w * fx, h * fy), 1.5, 1.5)
        p.restore()

    def button(self, p, r, kind, t, st):
        color = t["err"] if st.recording else t["accent"]
        radius = min(r.width(), r.height()) / 2 - 3
        c = r.center()
        if kind == "record" and st.disabled:  # busy: flat pale orb, dark icon stays readable
            p.setPen(QPen(C(t["glow"], 150), 1.4))
            p.setBrush(mix(color, "#ffffff", .62))
            p.drawEllipse(c, radius, radius)
            return
        if kind == "record":
            for extra, a in ((5, 22), (2.5, 42)):
                p.setPen(NOPEN)
                p.setBrush(C(color, a + (20 if st.hover else 0)))
                p.drawEllipse(c, radius + extra, radius + extra)
            rg = QRadialGradient(QPointF(c.x() - radius * .35, c.y() - radius * .4), radius * 1.4)
            rg.setColorAt(0, mix(color, "#ffffff", .55))
            rg.setColorAt(.55, C(color, 215))
            rg.setColorAt(1, mix(color, "#000000", .55))
            p.setBrush(QBrush(rg))
            p.setPen(QPen(C(color, 120), 1))
            p.drawEllipse(c, radius, radius)
        else:
            p.setPen(NOPEN)
            p.setBrush(C(t["accent"], 85 if st.hover else 38))
            p.drawEllipse(c, radius, radius)

    def status(self, p, ctx, t):
        tr, cx, cy = ctx.track, ctx.track.center().x(), ctx.track.center().y()
        if ctx.state in ("idle", "settling"):  # a tiny sprout
            p.setPen(QPen(C(t["accent"], 220), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            stem = QPainterPath(QPointF(cx, cy + 10))
            stem.quadTo(cx + 1, cy, cx, cy - 4)
            p.setBrush(NOBRUSH)
            p.drawPath(stem)
            self._leaf(p, cx, cy - 1, 11, -35, 230)
            self._leaf(p, cx, cy + 2, 10, -145, 230)
        elif ctx.state == "transcribing":  # ripples from the center
            p.setBrush(NOBRUSH)
            for k in range(3):
                f = (ctx.phase + k / 3) % 1
                p.setPen(QPen(C(t["glow"], int(190 * (1 - f))), 1.6))
                p.drawEllipse(QPointF(cx, cy), 6 + f * tr.width() * .4, 2 + f * tr.height() * .38)
        else:
            default_status(p, ctx, t)


class Lofi(Skin):
    size = (332, 76)
    margins = (12, 24, 12, 8)
    audio_margins = (40, 40)

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        r = QRectF(2, 2, w - 4, h - 4)
        p.setBrush(C("#000000", 70))
        p.setPen(NOPEN)
        p.drawRoundedRect(r.translated(2, 3), 10, 10)
        p.setBrush(QBrush(vgrad(r, C(t["pill_top"]), C(t["pill_bot"]))))
        p.setPen(QPen(C("#241c30", 230), 1.6))
        p.drawRoundedRect(r, 10, 10)
        label = QRectF(r.left() + 38, r.top() + 5, r.width() - 76, 15)
        p.setBrush(C("#f6e7da", 240))
        p.setPen(QPen(C("#241c30", 140), 1))
        p.drawRoundedRect(label, 3, 3)
        p.setPen(QPen(C(t["accent"], 220), 1.5))
        p.drawLine(QPointF(label.left() + 5, label.bottom() - 3), QPointF(label.right() - 5, label.bottom() - 3))
        font = QFont(t["font"], 7)
        font.setBold(True)
        p.setFont(font)
        p.setPen(C("#4a3a5c"))
        p.drawText(label.adjusted(0, -1, 0, -3), CENTER, "lo-fi beats · side A")
        for sx, sy in ((r.left() + 8, r.top() + 8), (r.right() - 8, r.top() + 8),
                       (r.left() + 8, r.bottom() - 8), (r.right() - 8, r.bottom() - 8)):
            p.setPen(QPen(C("#241c30", 200), 1))
            p.setBrush(C("#d9c3b5"))
            p.drawEllipse(QPointF(sx, sy), 3, 3)
            p.drawLine(QPointF(sx - 2, sy), QPointF(sx + 2, sy))
        win = ctx.track.adjusted(-4, 0, 4, 0)
        p.setBrush(C("#1d1726", 240))
        p.setPen(QPen(C(t["rim"], 140), 1))
        p.drawRoundedRect(win, 8, 8)
        radius = min(win.height() / 2 - 4, 14.0)
        spin = math.radians(ctx.ms * .2) if ctx.state in ("recording", "transcribing") else 0.0
        reels = (QPointF(win.left() + radius + 6, win.center().y()), QPointF(win.right() - radius - 6, win.center().y()))
        p.setPen(QPen(C("#a98a6c", 200), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        tape_y = win.bottom() - 4  # below the reels, so the tape never runs into them
        p.drawLine(QPointF(win.left() + 14, tape_y), QPointF(win.right() - 14, tape_y))
        for index, c in enumerate(() if getattr(ctx, "hint", False) else reels):  # a hint needs the room
            p.setPen(QPen(C("#241c30"), 1))
            p.setBrush(C("#f6e7da", 235))
            p.drawEllipse(c, radius, radius)
            p.setBrush(C("#1d1726"))
            p.drawEllipse(c, radius * .42, radius * .42)
            p.setPen(QPen(C("#f6e7da"), 1.4))
            for k in range(6):
                a = spin * (1 if index == 0 else 1) + k * math.pi / 3
                p.drawLine(QPointF(c.x() + math.cos(a) * radius * .2, c.y() + math.sin(a) * radius * .2),
                           QPointF(c.x() + math.cos(a) * radius * .42, c.y() + math.sin(a) * radius * .42))

    def button(self, p, r, kind, t, st):
        color = t["err"] if st.recording else (t["accent"] if kind == "record" else "#f6e7da")
        off = 1 if st.pressed else 0
        rr = r.adjusted(2, 2, -3, -3)
        p.setPen(NOPEN)
        p.setBrush(C("#000000", 90))
        p.drawRoundedRect(rr.translated(2, 2), 10, 10)
        p.setBrush(mix(color, "#ffffff", .18) if st.hover else C(color))
        p.setPen(QPen(C("#241c30", 230), 1.6))
        p.drawRoundedRect(rr.translated(off, off), 10, 10)

    def status(self, p, ctx, t):
        if ctx.state in ("idle", "settling", "transcribing"):
            return
        tr, cx, cy = ctx.track, ctx.track.center().x(), ctx.track.center().y()
        if ctx.state == "success":  # a musical note
            p.setPen(NOPEN)
            p.setBrush(C(t["glow"]))
            p.drawEllipse(QPointF(cx - 3, cy + 6), 4.5, 3.5)
            p.setPen(QPen(C(t["glow"]), 2))
            p.drawLine(QPointF(cx + 1, cy + 5), QPointF(cx + 1, cy - 8))
            p.drawLine(QPointF(cx + 1, cy - 8), QPointF(cx + 7, cy - 5))
        else:
            default_status(p, ctx, t)


class Rpg(Skin):
    size = (312, 68)
    margins = (14, 10, 14, 10)
    record = 40
    antialias = False
    blinks = True
    HEART = ("01100110", "11111111", "11111111", "01111110", "00111100", "00011000")
    ARROW = ("1111111", "0111110", "0011100", "0001000")
    STAR = ("0001000", "0001000", "1111111", "0111110", "0011100", "0110110", "1100011")
    CROSS = ("1000001", "0100010", "0010100", "0001000", "0010100", "0100010", "1000001")

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        r = QRectF(1, 1, w - 2, h - 2)
        p.setPen(QPen(C("#0a0614"), 1))
        p.setBrush(C("#0a0614"))
        p.drawPath(stair_path(r, 3))
        inner = r.adjusted(3, 3, -3, -3)
        p.setBrush(QBrush(vgrad(inner, C(t["pill_top"]), C(t["pill_bot"]))))
        p.setPen(QPen(C(t["err"] if ctx.rec else t["rim"]), 3))
        p.drawPath(stair_path(inner, 3))
        p.setBrush(NOBRUSH)
        p.setPen(QPen(C(t["accent"], 150), 1))
        p.drawRect(inner.adjusted(5, 5, -5, -5))
        p.setPen(NOPEN)
        p.setBrush(C(t["accent"]))
        for cx, cy in ((9, 9), (w - 13, 9), (9, h - 13), (w - 13, h - 13)):
            p.drawRect(QRectF(cx, cy, 4, 4))

    def button(self, p, r, kind, t, st):
        base = t["err"] if st.recording else ("#4d3a7c" if not st.hover else "#5d4890")
        rr = r.adjusted(1, 1, -1, -1)
        off = 1 if st.pressed else 0
        p.setPen(NOPEN)
        p.setBrush(C("#0a0614"))
        p.drawPath(stair_path(rr, 2))
        inner = rr.adjusted(2, 2, -2, -2).translated(off, off)
        p.setBrush(C(base))
        p.drawRect(inner)
        p.setBrush(C("#ffffff", 100))
        p.drawRect(QRectF(inner.left(), inner.top(), inner.width(), 2))
        p.drawRect(QRectF(inner.left(), inner.top(), 2, inner.height()))
        p.setBrush(C("#000000", 110))
        p.drawRect(QRectF(inner.left(), inner.bottom() - 2, inner.width(), 2))
        p.drawRect(QRectF(inner.right() - 2, inner.top(), 2, inner.height()))

    def status(self, p, ctx, t):
        tr, cx, cy = ctx.track, ctx.track.center().x(), ctx.track.center().y()
        if ctx.state in ("idle", "settling"):
            for i in (-1, 0, 1):
                pixels(p, cx + i * 22, cy, self.HEART, 2, C(t["err"], 200 if ctx.blink or i else 90))
        elif ctx.state == "transcribing":
            lit = int(ctx.phase * 3) % 3
            p.setPen(NOPEN)
            for i in range(3):
                p.setBrush(C(t["glow"] if i == lit else t["muted"], 255 if i == lit else 110))
                p.drawRect(QRectF(cx - 22 + i * 16, cy - 4 - (4 if i == lit else 0), 8, 8))
        elif ctx.state == "success":
            pixels(p, cx, cy, self.STAR, 3, C(t["glow"]))
        elif ctx.state == "error":
            pixels(p, cx, cy, self.CROSS, 3, C(t["err"]))

    def wave(self, p, rect, levels, t):
        seg_wave(p, rect, levels, t, cell=3, gap=1)


class Stalker(Skin):
    size = (344, 94)
    margins = (16, 26, 16, 12)
    record = 46
    trail = 32
    audio_margins = (12, 12)

    def body(self, p, ctx, t):
        w, h = ctx.w, ctx.h
        case = QRectF(2, 16, w - 4, h - 20)
        for width, color in ((4.2, "#0a0a06"), (2.2, "#c9c9ae")):  # antenna with dark outline
            p.setPen(QPen(C(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(58, 16), QPointF(46, 2))
        p.setPen(NOPEN)
        p.setBrush(C(t["err"]))
        p.drawEllipse(QPointF(46, 2.5), 2.6, 2.6)
        p.setBrush(C("#1a1a12"))
        p.drawRect(QRectF(52, 13, 12, 5))
        p.setBrush(C("#000000", 110))
        p.drawRoundedRect(case.translated(0, 3), 5, 5)
        p.setBrush(QBrush(vgrad(case, C(t["pill_top"]), C(t["pill_bot"]))))
        p.setPen(QPen(C("#090a06"), 1.6))
        p.drawRoundedRect(case, 5, 5)
        clip = QPainterPath()
        clip.addRoundedRect(case, 5, 5)
        p.save()
        p.setClipPath(clip)
        p.setPen(NOPEN)
        for fx, fy, rx, ry, a in ((.2, .85, 38, 9, 46), (.78, .15, 30, 7, 38), (.55, .95, 46, 6, 40)):
            p.setBrush(C(t["err"], a))
            p.drawEllipse(QPointF(w * fx, 16 + (h - 20) * fy), rx, ry)
        p.setPen(QPen(C("#ffffff", 26), 1))
        for x1, y1, x2, y2 in ((30, 30, 62, 26), (210, 80, 260, 84), (120, 22, 150, 25), (290, 40, 318, 36)):
            p.drawLine(x1, y1, x2, y2)
        p.restore()
        p.setPen(QPen(C("#ffffff", 40), 1))
        p.drawLine(QPointF(case.left() + 6, case.top() + 1.5), QPointF(case.right() - 6, case.top() + 1.5))
        panel = case.adjusted(5, 5, -5, -5)
        p.setBrush(NOBRUSH)
        p.setPen(QPen(C("#000000", 110), 1))
        p.drawRoundedRect(panel, 3, 3)
        for rx, ry in ((panel.left(), panel.top()), (panel.right(), panel.top()),
                       (panel.left(), panel.bottom()), (panel.right(), panel.bottom()),
                       (panel.center().x() - 40, panel.top()), (panel.center().x() + 40, panel.bottom())):
            self._rivet(p, rx, ry)
        font = QFont("DejaVu Sans Mono", 7)
        font.setBold(True)
        p.setFont(font)
        p.setPen(C(t["accent"], 150))
        p.drawText(QRectF(74, 17, 70, 10), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Р-105М")
        win = ctx.track.adjusted(-4, 3, 4, -3)
        p.setBrush(QBrush(vgrad(win, C("#171204"), C("#3d300c"))))
        p.setPen(QPen(C("#000000", 220), 2))
        p.drawRoundedRect(win, 3, 3)
        font = QFont("DejaVu Sans Mono", 6)
        p.setFont(font)
        for i, x in enumerate(range(int(win.left()) + 8, int(win.right()) - 6, 5)):
            major = i % 5 == 0
            p.setPen(QPen(C(t["accent"], 175 if major else 95), 1))
            p.drawLine(QPointF(x, win.bottom() - 3), QPointF(x, win.bottom() - (10 if major else 6)))
            if i % 10 == 0:
                p.setPen(C(t["accent"], 130))
                p.drawText(QRectF(x - 8, win.top() + 1, 16, 9), CENTER, str(4 + i // 5))
        p.setPen(QPen(C("#ffffff", 45), 1))
        p.drawLine(QPointF(win.left() + 4, win.top() + 1.5), QPointF(win.right() - 4, win.top() + 1.5))
        self._lamp(p, ctx, t, QPointF(w - 24, 31))

    @staticmethod
    def _rivet(p, x, y):
        grad = QRadialGradient(QPointF(x - .8, y - .8), 3.6)
        grad.setColorAt(0, C("#c8c8aa"))
        grad.setColorAt(1, C("#3a3a2a"))
        p.setPen(QPen(C("#000000", 150), 0.7))
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(x, y), 2.3, 2.3)

    @staticmethod
    def _lamp(p, ctx, t, c):
        state = ctx.state
        if state == "error" or state == "recording":
            color, on = t["err"], True
        elif state == "success":
            color, on = "#8fdc5a", True
        elif state == "transcribing":
            color, on = t["glow"], ctx.phase < .5
        else:
            color, on = t["glow"], False
        if on:
            p.setPen(NOPEN)
            p.setBrush(C(color, 55))
            p.drawEllipse(c, 9, 9)
        rg = QRadialGradient(QPointF(c.x() - 1.2, c.y() - 1.2), 5)
        rg.setColorAt(0, C(color) if on else C("#6b5a22"))
        rg.setColorAt(1, mix(color, "#000000", .55) if on else C("#2a2208"))
        p.setPen(QPen(C("#000000", 220), 1))
        p.setBrush(QBrush(rg))
        p.drawEllipse(c, 4.5, 4.5)

    def button(self, p, r, kind, t, st):
        if kind == "record":
            self._knob(p, r, t, st)
            return
        plate = r.adjusted(3, 5, -3, -5)
        off = 1 if st.pressed else 0
        p.setPen(QPen(C("#000000", 220), 1.2))
        p.setBrush(QBrush(vgrad(plate, C("#6a6b52" if st.hover else "#575842"), C("#2b2c1f"))))
        p.drawRoundedRect(plate.translated(0, off), 3, 3)
        p.setPen(QPen(C("#ffffff", 55), 1))
        p.drawLine(QPointF(plate.left() + 3, plate.top() + 1.5 + off), QPointF(plate.right() - 3, plate.top() + 1.5 + off))
        self._rivet(p, plate.left() + 3.5, plate.top() + 3.5 + off)
        self._rivet(p, plate.right() - 3.5, plate.bottom() - 3.5 + off)

    def _knob(self, p, r, t, st):
        c = r.center()
        radius = min(r.width(), r.height()) / 2 - 2
        if st.recording:
            p.setPen(NOPEN)
            p.setBrush(C(t["err"], 70))
            p.drawEllipse(c, radius + 2, radius + 2)
        p.setPen(NOPEN)
        p.setBrush(C("#000000", 130))
        p.drawEllipse(QPointF(c.x(), c.y() + 2), radius, radius)
        p.setBrush(C("#17170f"))
        p.setPen(QPen(C("#000000"), 1.2))
        p.drawEllipse(c, radius, radius)
        p.setPen(QPen(C("#5a5b44"), 1.4))
        for k in range(30):  # knurled edge
            a = k * 2 * math.pi / 30
            p.drawLine(QPointF(c.x() + math.cos(a) * (radius - 3.2), c.y() + math.sin(a) * (radius - 3.2)),
                       QPointF(c.x() + math.cos(a) * radius, c.y() + math.sin(a) * radius))
        face = radius - 4
        rg = QRadialGradient(QPointF(c.x() - face * .3, c.y() - face * .35), face * 1.3)
        rg.setColorAt(0, C("#a3a38a" if st.hover else "#8a8a72"))
        rg.setColorAt(1, C("#2d2d21"))
        p.setPen(QPen(C("#000000", 200), 1))
        p.setBrush(QBrush(rg))
        p.drawEllipse(c, face, face)
        angle = math.radians(35 if st.recording else -50)
        p.setPen(QPen(C(t["err"] if st.recording else t["accent"], 235), 2.6, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(c.x() + math.cos(angle) * face * .55, c.y() + math.sin(angle) * face * .55),
                   QPointF(c.x() + math.cos(angle) * face * .92, c.y() + math.sin(angle) * face * .92))

    def status(self, p, ctx, t):
        win = ctx.track.adjusted(-4, 3, 4, -3)
        if ctx.state == "transcribing":
            f = .5 + .5 * math.sin(ctx.phase * 2 * math.pi)
        elif ctx.state in ("success", "error"):
            f = .5
        else:
            f = .42
        x = win.left() + 10 + f * (win.width() - 20)
        p.setPen(QPen(C(t["err"], 60), 4))
        p.drawLine(QPointF(x, win.top() + 3), QPointF(x, win.bottom() - 2))
        p.setPen(QPen(C(t["err"], 240), 1.5))
        p.drawLine(QPointF(x, win.top() + 2), QPointF(x, win.bottom() - 1))

    def wave(self, p, rect, levels, t):
        p.setPen(QPen(C(t["ink"], 230), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        for index, level in enumerate(levels):
            half = 1 + level * (rect.height() / 2 - 1)
            x = index * 6 + 1.5
            p.drawLine(QPointF(x, rect.height() / 2 - half), QPointF(x, rect.height() / 2 + half))


G_L, G, G_D, EMBER = "#fff0b8", "#f2c14e", "#b07a16", "#d9573f"
LAP_T, LAP_B, SILV, BEZEL, STAR, PYR, ROSE, NIGHT = (
    "#173a85", "#071440", "#c9d3ee", "#d5ddf2", "#f2f6ff", "#f2c14e", "#ff7a8a", "#020616")


def pen(color, width, alpha=255, cap=Qt.PenCapStyle.RoundCap):
    return QPen(C(color, alpha), width, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin)


def gold(y0, y1):
    grad = QLinearGradient(0, y0, 0, y1)
    for at, color in ((0, G_L), (.45, G), (1, G_D)):
        grad.setColorAt(at, C(color))
    return QBrush(grad)


def spaced_font(family, px, spacing, bold=False):
    font = QFont(family)
    font.setPixelSize(px)
    font.setBold(bold)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def hexagon(cx, cy, s):
    return QPolygonF([QPointF(cx + s * math.cos(math.radians(a)), cy + s * .86 * math.sin(math.radians(a)))
                      for a in range(0, 360, 60)])


def ring(p, c, rx, ry, rot, color, width):
    """Rotated ellipse with a dark outline, as an engraved metal ring."""
    p.save()
    p.translate(c)
    p.rotate(rot)
    p.setBrush(NOBRUSH)
    for w, col in ((width + 1.6, NIGHT), (width, color)):
        p.setPen(pen(col, w))
        p.drawEllipse(QPointF(0, 0), rx, ry)
    p.restore()


def plectrum_path(cx, top, h):
    w = h * .5
    path = QPainterPath(QPointF(cx, top))
    path.cubicTo(cx + w, top, cx + w * 1.18, top + h * .5, cx, top + h)
    path.cubicTo(cx - w * 1.18, top + h * .5, cx - w, top, cx, top)
    return path


def sun(p, x, y, r=5.5, color=PYR):
    p.setPen(pen(color, 1))
    for a in range(0, 360, 30):
        rad = math.radians(a)
        p.drawLine(QPointF(x + (r + 1.5) * math.cos(rad), y + (r + 1.5) * math.sin(rad)),
                   QPointF(x + (r + 4.5) * math.cos(rad), y + (r + 4.5) * math.sin(rad)))
    p.setPen(NOPEN)
    p.setBrush(C(color))
    p.drawEllipse(QPointF(x, y), r, r)


class Kithara(Skin):
    """Apollo's kithara: tortoise-shell soundbox to record, strings for the voice, plectrum for the menu."""
    size = (346, 92)
    margins = (3, 13, 2, 13)
    spacing = 6
    record = 66
    trail = 28
    audio_margins = (10, 40)
    trail_icons = False
    header_pad = 12
    STRINGS = (33, 39, 45, 51, 57)
    X0, X1 = 73, 296  # bridge and crossbar

    def body(self, p, ctx, t):
        arms = QPainterPath(QPointF(62, 20))
        arms.cubicTo(130, 10, 220, 8, 290, 12)
        arms.cubicTo(302, 12, 308, 6, 304, 1)
        arms.moveTo(62, 72)
        arms.cubicTo(130, 82, 220, 84, 290, 80)
        arms.cubicTo(302, 80, 308, 86, 304, 91)
        p.setBrush(NOBRUSH)
        p.setPen(pen("#000000", 9.5))
        p.drawPath(arms)
        p.setPen(QPen(gold(0, 92), 6.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(arms)
        board = QRectF(62, 24, 236, 44)
        p.setPen(pen(G_D, .8))
        p.setBrush(QBrush(vgrad(board, C(t["pill_top"], 240), C(t["pill_bot"], 240))))
        p.drawRoundedRect(board, 5, 5)
        p.setFont(spaced_font("FreeSerif", 6, 2.4))
        p.setPen(C(G, 115))
        p.drawText(QRectF(62, 59, 236, 8), CENTER, "ΑΠΟΛΛΩΝΟΣ ΚΙΘΑΡΑ")
        for w, brush in ((8.5, C("#000000")), (5.5, gold(0, 92))):
            p.setPen(QPen(QBrush(brush), w))
            p.drawLine(QPointF(296, 6), QPointF(296, 86))
        p.setPen(pen("#000000", .8))
        p.setBrush(gold(30, 60))
        for y in self.STRINGS:
            p.drawEllipse(QPointF(304, y), 2.6, 2.6)
        p.setPen(NOPEN)
        p.drawRoundedRect(QRectF(68, 29, 5, 34), 1.5, 1.5)
        cord = QPainterPath(QPointF(296, 82))
        cord.cubicTo(306, 92, 322, 84, 330, 60)
        p.setBrush(NOBRUSH)
        p.setPen(QPen(C(G_D), .9, Qt.PenStyle.DashLine))
        p.drawPath(cord)
        self._strings(p, ctx)
        if ctx.state == "recording" and not ctx.hint:
            p.setPen(pen(G_D, .7))
            p.setBrush(C("#07060a"))
            p.drawRoundedRect(ctx.clock.adjusted(-5, 1, 5, -1), 3, 3)

    def _strings(self, p, ctx):
        state, n = ctx.state, len(ctx.levels)
        span = self.X1 - self.X0
        xp = self.X0 + ctx.phase * span
        if state == "transcribing":  # the plectrum sweep lights the strings it has passed
            sweep = QLinearGradient(xp - 14, 0, xp, 0)
            sweep.setColorAt(0, C(G, 0))
            sweep.setColorAt(1, C(G, 90))
            p.setPen(NOPEN)
            p.setBrush(QBrush(sweep))
            p.drawRect(QRectF(xp - 14, 28, 14, 36))
            p.setPen(pen(G_L, 1.2))
            p.drawLine(QPointF(xp, 28), QPointF(xp, 64))
        for i, y in enumerate(self.STRINGS):
            if state == "error" and i == 2:  # the middle string snaps and curls
                p.setPen(pen(EMBER, 1.1))
                p.setBrush(NOBRUSH)
                left = QPainterPath(QPointF(self.X0, y))
                left.lineTo(168, y)
                left.quadTo(176, y, 175, y + 6)
                right = QPainterPath(QPointF(self.X1, y))
                right.lineTo(206, y)
                right.quadTo(198, y, 199, y - 6)
                p.drawPath(left)
                p.drawPath(right)
                continue
            color, width, alpha = G, 1.0, 140
            points = [QPointF(self.X0, y), QPointF(self.X1, y)]
            if state == "recording":
                level = ctx.levels[-1 - (i * 2) % n] if n else 0
                amp = 1 + 3.4 * level
                k = 2 + i % 3
                beat = math.cos(ctx.ms * .03 + i)
                points = [QPointF(x, y + amp * beat * math.sin(math.pi * (x - self.X0) / span * k)
                                  * math.sin(math.pi * (x - self.X0) / span))
                          for x in range(self.X0, self.X1 + 1, 2)]
                color, width, alpha = G_L, 1.1, 255
            elif state == "transcribing":
                points = [QPointF(x, y + (1.6 * math.sin(x * .35 + i + ctx.ms * .02) if x < xp else 0))
                          for x in range(self.X0, self.X1 + 1, 2)]
                color, alpha = G_L, 230
            elif state == "success":
                p.setPen(pen(G, 4, 50))
                p.drawPolyline(points)
                color, width, alpha = G_L, 1.3, 255
            p.setPen(pen(color, width, alpha))
            p.drawPolyline(points)

    def button(self, p, r, kind, t, st):
        c = r.center()
        if kind == "record":
            rx, ry = r.width() / 2 - 5, r.height() / 2 - 2
            if st.recording:
                p.setPen(NOPEN)
                p.setBrush(C(EMBER, 64))
                p.drawEllipse(c, rx + 4, ry + 2)
            shell = QRadialGradient(QPointF(c.x() - rx * .2, c.y() - ry * .3), ry * 1.4)
            shell.setColorAt(0, C("#4a3a1e" if st.hover else "#3b2e18"))
            shell.setColorAt(1, C("#0d0a06"))
            p.setBrush(QBrush(shell))
            p.setPen(QPen(gold(r.top(), r.bottom()), 2.4 if st.hover else 2))
            p.drawEllipse(c, rx, ry)
            p.setBrush(NOBRUSH)
            p.setPen(pen(G, 1, 200))
            p.drawEllipse(c, rx - 7, ry - 7)
            p.setPen(pen(G, .9, 200))
            for a in range(0, 360, 30):  # the plates of the shell
                rad = math.radians(a)
                p.drawLine(QPointF(c.x() + (rx - 7) * math.cos(rad), c.y() + (ry - 7) * math.sin(rad)),
                           QPointF(c.x() + rx * math.cos(rad), c.y() + ry * math.sin(rad)))
            p.setPen(pen(G, 1.1))
            for dy in (-18, 18):
                p.drawPolygon(hexagon(c.x(), c.y() + dy, 6))
            p.setBrush(C(EMBER, 235) if st.recording else C("#0d0a06"))
            p.drawPolygon(hexagon(c.x(), c.y(), 12))
            return
        cancel = kind == "cancel"
        path = plectrum_path(c.x(), r.top() + 1, r.height() - 2)
        p.setPen(pen("#000000", 1))
        p.setBrush(C(EMBER) if cancel else (C(G_L) if st.hover else gold(r.top(), r.bottom())))
        p.drawPath(path.translated(0, 1 if st.pressed else 0))
        p.setBrush(NOBRUSH)
        p.setPen(pen("#ffffff", 1, 90))
        p.drawArc(QRectF(c.x() - 5, r.top() + 4, 10, 6), 20 * 16, 140 * 16)
        if cancel:  # cutting the thread: a dark cross on the ember plectrum
            p.setPen(pen("#1a0703", 2))
            p.drawLine(QPointF(c.x() - 4, c.y() - 5), QPointF(c.x() + 4, c.y() + 3))
            p.drawLine(QPointF(c.x() + 4, c.y() - 5), QPointF(c.x() - 4, c.y() + 3))

    def status(self, p, ctx, t):
        pass  # every state lives on the strings, drawn in body()

    def wave(self, p, rect, levels, t):
        pass  # the voice plays the strings, drawn in body()

    def header(self, p, rect, t, tab):
        y = rect.bottom() - 10
        p.setPen(NOPEN)
        p.setBrush(gold(y + 2, y + 8))
        p.drawRect(QRectF(rect.left(), y + 2, rect.width(), 6))
        p.setBrush(C("#000000", 150))
        p.drawRect(QRectF(rect.left(), y + 8, rect.width(), 1))
        p.setPen(pen("#000000", .8))
        p.setBrush(gold(y + 2, y + 8))
        x = rect.left() + 30
        while x < rect.right():  # tuning pegs along the crossbar
            p.drawEllipse(QPointF(x, y + 5), 3.2, 3.2)
            x += 64
        if tab.isValid():  # the active tab is a plucked string
            p.setPen(pen(G, 1.4))
            p.setBrush(NOBRUSH)
            x0, x1 = tab.left() + 8, tab.right() - 8
            p.drawPolyline([QPointF(x, tab.bottom() - 2 + 2.2 * math.sin((x - x0) / (x1 - x0) * 3 * math.pi))
                            for x in range(int(x0), int(x1) + 1)])

    def row(self, p, rect, t, duration):
        # A string under each entry, plucked along a length that grows with the recording.
        y, x0, x1 = rect.bottom() - 4, rect.left() + 14, rect.right() - 14
        plucked = x0 + (x1 - x0) * min(1.0, duration / 60) ** .5
        p.setPen(pen(G, .8, 64))
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        p.setPen(pen(G, 1.4, 215))
        p.drawLine(QPointF(x0, y), QPointF(plucked, y))
        p.setPen(NOPEN)
        p.setBrush(C(G))
        p.drawEllipse(QPointF(x0, y), 2.6, 2.6)
        p.setBrush(C(G_L))
        p.drawEllipse(QPointF(plucked, y), 1.8, 1.8)

    def section(self, p, rect, t, _=None):
        p.setPen(NOPEN)
        p.setBrush(gold(rect.top(), rect.top() + 4))
        p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), 4))
        p.setPen(pen("#000000", .7))
        for x in (rect.left() + 6, rect.right() - 6):
            p.drawEllipse(QPointF(x, rect.top() + 2), 2.4, 2.4)

    def empty(self, p, rect, t, searching):
        cx, top = rect.center().x(), rect.top() + 30
        p.setBrush(NOBRUSH)
        if searching:  # a broken string, the same error as the pill
            y = top + 36
            p.setPen(pen(EMBER, 2.2))
            left = QPainterPath(QPointF(cx - 70, y))
            left.lineTo(cx - 14, y)
            left.quadTo(cx - 8, y, cx - 9, y + 7)
            right = QPainterPath(QPointF(cx + 70, y))
            right.lineTo(cx + 14, y)
            right.quadTo(cx + 8, y, cx + 9, y - 7)
            p.drawPath(left)
            p.drawPath(right)
            p.setPen(NOPEN)
            p.setBrush(C(G))
            for x in (cx - 72, cx + 72):
                p.drawEllipse(QPointF(x, y), 4, 4)
            return
        # The kithara still without strings: every recording becomes one.
        x0 = cx - 70
        p.setPen(pen(G, 2.4))
        p.drawEllipse(QPointF(x0 + 14, top + 36), 13, 16)
        arms = QPainterPath(QPointF(x0 + 27, top + 22))
        arms.cubicTo(x0 + 60, top + 16, x0 + 100, top + 15, x0 + 132, top + 17)
        arms.moveTo(x0 + 27, top + 50)
        arms.cubicTo(x0 + 60, top + 56, x0 + 100, top + 57, x0 + 132, top + 55)
        p.drawPath(arms)
        p.drawLine(QPointF(x0 + 136, top + 10), QPointF(x0 + 136, top + 62))
        p.setPen(NOPEN)
        p.setBrush(C(G))
        for k in range(5):
            p.drawEllipse(QPointF(x0 + 141, top + 26 + k * 5), 1.6, 1.6)


class Armillary(Skin):
    """Armillary sphere on a lapis plaque: the zodiac band is the track, the sun walks it."""
    size = (334, 86)
    margins = (10, 11, 11, 15)
    spacing = 8
    record = 60
    trail = 28
    audio_margins = (10, 10)
    trail_icons = False
    header_pad = 30
    row_inset = 22
    ZOD = ("ΚΡ", "ΤΑ", "ΔΙ", "ΚΑ", "ΛΕ", "ΠΑ", "ΖΥ", "ΣΚ", "ΤΟ", "ΑΙ", "ΥΔ", "ΙΧ")  # Greek sign names, abbreviated
    Z0, Z1, CY = 82, 294, 43
    FLECKS = (lambda rng: [(rng.uniform(60, 320), rng.uniform(20, 66), rng.uniform(.5, 1.2), rng.randint(120, 230))
                           for _ in range(22)])(random.Random(9))  # pyrite in the lapis, same on every paint

    def body(self, p, ctx, t):
        plaque = QRectF(48, 15, 282, 56)
        p.setPen(NOPEN)
        p.setBrush(C("#000000", 100))
        p.drawRoundedRect(plaque.translated(0, 3), 28, 28)
        p.setBrush(QBrush(vgrad(plaque, C(LAP_T), C(LAP_B))))
        p.setPen(pen(BEZEL, 3))
        p.drawRoundedRect(plaque, 28, 28)
        p.setBrush(NOBRUSH)
        p.setPen(pen(NIGHT, 1))
        p.drawRoundedRect(plaque.adjusted(3.5, 3.5, -3.5, -3.5), 24.5, 24.5)
        p.setPen(NOPEN)
        for x, y, r, a in self.FLECKS:
            p.setBrush(C(PYR, a))
            p.drawEllipse(QPointF(x, y), r, r)
        z0, z1, cy, state = self.Z0, self.Z1, self.CY, ctx.state
        rec = state == "recording"
        cw = (z1 - z0) / 12
        p.setPen(pen(SILV, .8, 180))
        p.drawLine(QPointF(z0, 27), QPointF(z1, 27))
        p.drawLine(QPointF(z0, 59), QPointF(z1, 59))
        p.setPen(pen(SILV, .5, 64))
        for i in range(13):
            p.drawLine(QPointF(z0 + i * cw, 27), QPointF(z0 + i * cw, 59))
        sun_i = {"transcribing": int(ctx.phase * 12) % 12, "success": 11}.get(state, 6)
        p.setFont(spaced_font("FreeSans", 5 if rec else 7, .4))
        for i, sign in enumerate(self.ZOD):
            lit = state == "success" or (state == "transcribing" and i == sun_i)
            p.setPen(C(PYR if state == "success" and i == 11 else SILV, 36 if rec else (230 if lit else 80)))
            p.drawText(QRectF(z0 + i * cw, 28 if rec else 37, cw, 10), CENTER, sign)
        p.setFont(spaced_font("FreeSans", 5, 2.2))
        p.setPen(C(SILV, 180))
        p.drawText(QRectF(z0, 61, z1 - z0, 8), CENTER, "ΟΥΡΑΝΟΣ · ΖΩΔΙΑΚΟΣ")
        if rec:
            self._ecliptic(p, ctx)
        elif state in ("transcribing", "success", "error"):
            sx = z0 + (sun_i + .5) * cw
            if state == "transcribing":
                trail = QLinearGradient(z0, 0, sx, 0)
                trail.setColorAt(0, C(PYR, 0))
                trail.setColorAt(1, C(PYR, 72))
                p.setPen(NOPEN)
                p.setBrush(QBrush(trail))
                p.drawRect(QRectF(z0, 30, sx - z0, 26))
            sun(p, sx, cy - 2)
            if state == "error":  # an eclipse
                p.setBrush(NOBRUSH)
                p.setPen(pen(ROSE, 1.2))
                p.drawEllipse(QPointF(sx, cy - 2), 7.5, 7.5)
                p.setPen(NOPEN)
                p.setBrush(C(LAP_B))
                p.drawEllipse(QPointF(sx + 1.2, cy - 2), 5.6, 5.6)
        stand = QPolygonF([QPointF(30, 73), QPointF(50, 73), QPointF(44, 67), QPointF(36, 67)])
        p.setPen(pen(NIGHT, .8))
        p.setBrush(C(BEZEL))
        p.drawPolygon(stand)
        if rec:  # the sphere spins while it listens
            c, spin = QPointF(40, 41), ctx.ms * .12
            p.setBrush(NOBRUSH)
            p.setPen(QPen(C(STAR, 128), 1, Qt.PenStyle.DashLine))
            p.drawEllipse(c, 33, 33)
            p.setPen(pen(STAR, 2, 190))
            for a in (200, 20):
                p.drawArc(QRectF(c.x() - 31, c.y() - 31, 62, 62), int((-a - spin) * 16), -38 * 16)

    def _ecliptic(self, p, ctx):
        """On a flat sky map the ecliptic is a sine wave around the equator: the voice drives its height."""
        eq, levels = self.CY + 1, ctx.levels or [0.0]
        x0, x1 = ctx.clock.right() + 10, self.Z1 - 4
        if ctx.hint or x1 - x0 < 40:  # a hint replaces the wave; a huge timer font leaves no room
            return
        n = len(levels) - 1

        def height(x):
            f = (x - x0) / (x1 - x0) * n
            i = min(int(f), n)
            k = f - i
            return 2 + 11 * (levels[i] * (1 - k) + levels[min(i + 1, n)] * k)

        def y(x):
            return eq - height(x) * math.sin((x - x0) / 168 * 2 * math.pi * 3.2 - ctx.ms * .004)

        p.setPen(QPen(C(SILV, 140), .6, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x0, eq), QPointF(x1, eq))
        curve = [QPointF(x0 + i * .5, y(x0 + i * .5)) for i in range(int((x1 - x0) / .5) + 1)]
        p.setPen(pen(STAR, 3.6, 46))
        p.drawPolyline(curve)
        p.setPen(pen(STAR, 1.3))
        p.drawPolyline(curve)
        p.setPen(NOPEN)
        for k in range(7):  # the seven classical planets ride it, brightest where the voice is loudest
            x = x0 + (k + .5) * (x1 - x0) / 7
            h = height(x)
            p.setBrush(C(STAR, 40))
            p.drawEllipse(QPointF(x, y(x)), 3 + h / 5, 3 + h / 5)
            p.setBrush(C(STAR))
            p.drawEllipse(QPointF(x, y(x)), 1.3 + h / 9, 1.3 + h / 9)
        p.setPen(pen(SILV, .7))
        p.setBrush(C("#06102f"))
        box = ctx.clock.adjusted(-6, 0, 6, 0)
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)

    def button(self, p, r, kind, t, st):
        c = r.center()
        if kind == "record":
            moving = st.recording or st.disabled  # disabled = transcribing
            tilt = (time.monotonic() * 40) % 360 if moving else 0
            p.setPen(NOPEN)
            p.setBrush(C("#06102f", 217))
            p.drawEllipse(c, 27, 27)
            ring(p, c, 26, 26, 0, STAR if st.hover else BEZEL, 2.2)
            ring(p, c, 26, 8, -10 + tilt, SILV, 1.6)
            ring(p, c, 26, 11, 22 + tilt * 1.4, SILV, 1.4)
            ring(p, c, 25, 13, -34 - tilt, PYR, 2.2)
            p.setPen(pen(PYR if st.recording else SILV, 1.2))
            p.setBrush(C(PYR) if st.recording else C(LAP_B))
            p.drawEllipse(c, 11, 11)
            return
        if kind == "cancel":
            p.setPen(pen(ROSE, 2 if st.hover else 1.8))
            p.drawLine(QPointF(c.x() - 6, c.y() - 6), QPointF(c.x() + 6, c.y() + 6))
            p.drawLine(QPointF(c.x() + 6, c.y() - 6), QPointF(c.x() - 6, c.y() + 6))
            return
        # Kronos (Saturn) opens the menu
        p.setPen(NOPEN)
        p.setBrush(C(STAR if st.hover else SILV))
        p.drawEllipse(c, 5.5, 5.5)
        ring(p, c, 10.5, 3, -18, STAR, 1.2)

    def status(self, p, ctx, t):
        pass  # the sun on the zodiac band, drawn in body()

    def wave(self, p, rect, levels, t):
        pass  # the voice moves the ecliptic, drawn in body()

    def header(self, p, rect, t, tab):
        top, w = rect.bottom() - 32, rect.width()

        def arc(x):
            return top + 4 + 9 * ((x - w / 2) / (w / 2)) ** 2

        p.setBrush(NOBRUSH)
        p.setPen(pen(SILV, 1.1, 204))
        p.drawPolyline([QPointF(x, arc(x)) for x in range(0, int(w) + 1, 8)])
        p.setPen(pen(SILV, .8, 150))
        for x in range(10, int(w), 10):
            p.drawLine(QPointF(x, arc(x)), QPointF(x, arc(x) + (5 if x % 60 == 0 else 2.5)))
        p.setFont(spaced_font("FreeSans", 8, .8))
        p.setPen(C(SILV, 140))
        step = w / 12
        for i, sign in enumerate(self.ZOD):
            x = step * (i + .5)
            p.drawText(QRectF(x - 12, arc(x) + 6, 24, 10), CENTER, sign)
        if tab.isValid():  # the sun stands over the active tab
            x = tab.center().x()
            sun(p, x, arc(x), 4.2)

    def row(self, p, rect, t, duration):
        # A catalogue star whose magnitude (size) is the recording's duration.
        r = 1.6 + 4.4 * min(1.0, duration / 60) ** .5
        c = QPointF(rect.left() + 16, rect.top() + 22)
        p.setPen(NOPEN)
        p.setBrush(C(STAR, 36))
        p.drawEllipse(c, r * 2.2, r * 2.2)
        p.setPen(pen(STAR, .7, 150))
        p.drawLine(QPointF(c.x(), c.y() - r * 1.9), QPointF(c.x(), c.y() + r * 1.9))
        p.drawLine(QPointF(c.x() - r * 1.9, c.y()), QPointF(c.x() + r * 1.9, c.y()))
        p.setPen(NOPEN)
        p.setBrush(C(STAR))
        p.drawEllipse(c, r, r)

    def section(self, p, rect, t, _=None):
        p.setBrush(NOBRUSH)
        p.setPen(pen(NIGHT, 1.5))
        p.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 19, 19)

    def empty(self, p, rect, t, searching):
        c = QPointF(rect.center().x(), rect.top() + 72)
        if searching:  # an empty orbit
            p.setBrush(NOBRUSH)
            p.setPen(QPen(C(SILV), 1.6, Qt.PenStyle.DotLine))
            p.drawEllipse(c, 34, 34)
            p.setPen(NOPEN)
            p.setBrush(C(SILV, 160))
            p.drawEllipse(QPointF(c.x(), c.y() - 34), 3, 3)
            return
        ring(p, c, 40, 40, 0, SILV, 2.2)
        ring(p, c, 40, 13, -12, SILV, 1.4)
        ring(p, c, 39, 20, -34, PYR, 2)
        p.setPen(NOPEN)
        p.setBrush(C("#3a68e0"))
        p.drawEllipse(c, 7, 7)


SKINS = {
    "kithara": Kithara(), "armillary": Armillary(),
    "glass": Glass(), "terminal": Terminal(), "hud": Hud(), "wood": Wood(),
    "eco": Eco(), "lofi": Lofi(), "rpg": Rpg(), "stalker": Stalker(),
}


def skin_for(theme: dict) -> Skin:
    return SKINS[theme["style"]]
