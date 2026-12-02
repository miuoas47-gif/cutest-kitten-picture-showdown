#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown — make.fun program/v1 entry.

A pure-stdlib Python program (no network, no third-party packages) that
draws one endearing kitten picture, "Mochi", with a small software
rasterizer and writes it as a single PNG to the output directory:

    $MAKEFUN_OUTPUT_DIR/entry.png   (default /output/entry.png)

The picture is fully deterministic: the same bytes come out of every run.

Scene: a tiny ginger tabby kitten with big amber eyes peeks out of a warm
knitted basket, paws over the rim, a ball of red yarn beside her and a
little heart floating by her cheek. Her name tag reads "Mochi".
"""

import math
import os
import struct
import sys
import zlib

W = 1024
H = 1024
OUT_NAME = "entry.png"

# ---------------------------------------------------------------- palette
CREAM = (255, 233, 201)
PEACH = (255, 217, 168)
WARM = (247, 185, 138)
GINGER = (242, 166, 90)
GINGER_DARK = (222, 138, 53)
GINGER_DEEP = (201, 110, 38)
FUR_LIGHT = (255, 241, 220)
PINK = (232, 122, 138)
PINK_SOFT = (242, 160, 168)
BROWN = (138, 90, 51)
TERRA = (201, 111, 74)
TERRA_DARK = (168, 84, 56)
TERRA_DEEP = (143, 70, 48)
YARN = (217, 79, 61)
YARN_DARK = (178, 52, 40)
EYE_AMBER = (232, 163, 61)
EYE_DEEP = (185, 122, 30)
WHITE = (255, 255, 255)
INK = (40, 24, 16)


class Canvas:
    """An RGB canvas of bytearray rows with simple shape primitives."""

    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.rows = [bytearray(width * 3) for _ in range(height)]

    # -- low level ------------------------------------------------------
    def _blend_px(self, x, y, color, alpha):
        if x < 0 or x >= self.w or y < 0 or y >= self.h:
            return
        row = self.rows[y]
        i = x * 3
        if alpha >= 1.0:
            row[i] = color[0]
            row[i + 1] = color[1]
            row[i + 2] = color[2]
        elif alpha > 0.0:
            inv = 1.0 - alpha
            row[i] = int(row[i] * inv + color[0] * alpha)
            row[i + 1] = int(row[i + 1] * inv + color[1] * alpha)
            row[i + 2] = int(row[i + 2] * inv + color[2] * alpha)

    def span(self, y, x0, x1, color, alpha=1.0):
        """Fill a horizontal run of pixels on row y (x0 inclusive, x1 exclusive)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w, int(x1))
        if x1 <= x0:
            return
        row = self.rows[y]
        if alpha >= 1.0:
            row[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)
        elif alpha > 0.0:
            inv = 1.0 - alpha
            for x in range(x0, x1):
                i = x * 3
                row[i] = int(row[i] * inv + color[0] * alpha)
                row[i + 1] = int(row[i + 1] * inv + color[1] * alpha)
                row[i + 2] = int(row[i + 2] * inv + color[2] * alpha)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(max(0, y0), min(self.h, y1)):
            self.span(y, x0, x1, color, alpha)

    # -- shapes ---------------------------------------------------------
    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, feather=0):
        """Fill an ellipse; feather>0 first draws a slightly larger,
        faint copy so the edge looks soft."""
        if feather > 0:
            self.ellipse(cx, cy, rx + feather, ry + feather, color,
                         alpha * 0.30)
        for y in range(max(0, cy - ry), min(self.h, cy + ry + 1)):
            dy = (y - cy) / float(ry)
            t = 1.0 - dy * dy
            if t < 0.0:
                continue
            dx = rx * math.sqrt(t)
            self.span(y, cx - dx, cx + dx + 1, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0, feather=0):
        self.ellipse(cx, cy, r, r, color, alpha, feather)

    def polygon(self, points, color, alpha=1.0):
        """Scanline-fill a polygon given as [(x, y), ...]."""
        ys = [p[1] for p in points]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)))
        n = len(points)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, y1p = points[i]
                x2, y2p = points[(i + 1) % n]
                if y1p == y2p:
                    continue
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    t = (y - y1p) / float(y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.span(y, xs[j], xs[j + 1] + 1, color, alpha)

    def curve(self, p0, p1, p2, color, radius, alpha=1.0, steps=48):
        """Draw a thick quadratic Bezier curve by stamping circles."""
        for i in range(steps + 1):
            t = i / float(steps)
            u = 1.0 - t
            x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
            self.circle(int(round(x)), int(round(y)), radius, color, alpha)

    def line(self, p0, p1, color, radius, alpha=1.0):
        # Enough stamps that the stroke is solid, never dotted.
        dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        steps = max(24, int(dist / max(1.0, radius * 1.2)) + 1)
        mid = ((p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0)
        self.curve(p0, mid, p1, color, radius, alpha, steps=steps)

    def round_rect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        self.circle(x0 + r, y0 + r, r, color, alpha)
        self.circle(x1 - r, y0 + r, r, color, alpha)
        self.circle(x0 + r, y1 - r, r, color, alpha)
        self.circle(x1 - r, y1 - r, r, color, alpha)

    def heart(self, cx, cy, s, color, alpha=1.0):
        """A little heart of overall size s, centred near (cx, cy)."""
        r = s * 0.32
        self.circle(int(cx - r * 0.62), int(cy - r * 0.35), int(r), color, alpha)
        self.circle(int(cx + r * 0.62), int(cy - r * 0.35), int(r), color, alpha)
        self.polygon([
            (cx - r * 1.28, cy - r * 0.05),
            (cx + r * 1.28, cy - r * 0.05),
            (cx, cy + s * 0.62),
        ], color, alpha)


# ------------------------------------------------------------------- font
# A tiny 5x7 bitmap font, just the letters the name tag needs.
FONT_5X7 = {
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "o": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "c": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "h": ("10000", "10000", "10110", "11001", "10001", "10001", "10001"),
    "i": ("00100", "00000", "01100", "00100", "00100", "00100", "01110"),
}


def draw_text(canvas, x, y, text, scale, color):
    for ch in text:
        glyph = FONT_5X7.get(ch)
        if glyph is None:
            x += 6 * scale
            continue
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    canvas.rect(x + col_i * scale, y + row_i * scale,
                                x + (col_i + 1) * scale,
                                y + (row_i + 1) * scale, color)
        x += 6 * scale


# ------------------------------------------------------------------ scene
def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_background(cv):
    # Warm vertical gradient, cream at the top to soft peach at the bottom.
    for y in range(H):
        t = y / float(H - 1)
        if t < 0.55:
            col = lerp(CREAM, PEACH, t / 0.55)
        else:
            col = lerp(PEACH, WARM, (t - 0.55) / 0.45)
        cv.rows[y][:] = bytes(col) * W
    # A soft golden glow behind where the kitten will sit.
    for i in range(26, 0, -1):
        a = 0.012 + (26 - i) * 0.0012
        cv.ellipse(512, 430, int(150 + i * 15), int(130 + i * 13),
                   (255, 246, 224), alpha=a)
    # Gentle out-of-focus bokeh dots, barely there.
    for (x, y, r, a) in [(150, 200, 90, 0.10), (880, 180, 70, 0.10),
                         (850, 850, 110, 0.08), (120, 800, 80, 0.08),
                         (930, 480, 55, 0.08), (90, 470, 60, 0.08)]:
        cv.circle(x, y, r, (255, 214, 150), alpha=a, feather=6)


def draw_tail(cv):
    # A curled striped tail peeking out behind the basket on the right,
    # tapering toward its tip as it curls inward.
    path = [(905, 960), (965, 830), (975, 700), (935, 615), (875, 610)]
    pts = []
    for i in range(len(path) - 1):
        x0, y0 = path[i]
        x1, y1 = path[i + 1]
        for s in range(16):
            t = s / 16.0
            pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    pts.append(path[-1])
    total = len(pts)
    for i, (x, y) in enumerate(pts):
        # 36 px at the base, narrowing to 22 px at the tip.
        r = 36 - 14 * (i / float(total - 1))
        cv.circle(int(x), int(y), int(r), GINGER, feather=3)
    # Darker bands across the tail, perpendicular to its direction.
    for (x, y, dx, dy) in [(960, 800, -30, 8), (968, 700, -32, 4),
                           (925, 640, -26, -14)]:
        cv.line((x + dx, y + dy), (x - dx, y - dy), GINGER_DARK, 5,
                alpha=0.85)


def draw_basket(cv):
    # The basket body: a big warm dome, cut off by the bottom edge.
    for y in range(700, H):
        dy = (y - 1080) / 380.0
        t = 1.0 - dy * dy
        if t <= 0.0:
            continue
        dx = 435 * math.sqrt(t)
        # Knit stripes: alternate two terracotta tones every 34 px.
        band = (y // 34) % 2
        col = TERRA if band == 0 else (193, 102, 66)
        cv.span(y, 512 - dx, 512 + dx + 1, col)
    # Vertical knit stitches, faint, offset every other band.
    for y0 in range(712, H - 8, 34):
        off = 23 if ((y0 // 34) % 2 == 0) else 0
        for x in range(140 + off, 900, 46):
            dy = (y0 + 8 - 1080) / 380.0
            if 1.0 - dy * dy <= 0.0:
                continue
            dx = 435 * math.sqrt(1.0 - dy * dy)
            if 512 - dx + 12 < x < 512 + dx - 12:
                cv.rect(x, y0, x + 3, y0 + 16, TERRA_DEEP, alpha=0.45)
    # The rim: a darker band across the top of the basket, with a
    # shadowed opening the kitten sits in.
    cv.ellipse(512, 735, 435, 95, TERRA_DARK, feather=3)
    cv.ellipse(512, 728, 405, 78, TERRA_DEEP)


def draw_kitten(cv):
    # ---- ears (behind the head) ----
    cv.polygon([(370, 300), (310, 140), (480, 235)], GINGER)
    cv.polygon([(654, 300), (714, 140), (544, 235)], GINGER)
    cv.polygon([(372, 272), (336, 182), (438, 238)], PINK_SOFT)
    cv.polygon([(652, 272), (688, 182), (586, 238)], PINK_SOFT)

    # ---- chest, peeking above the rim ----
    cv.ellipse(512, 790, 165, 115, GINGER, feather=4)
    cv.ellipse(512, 800, 92, 100, FUR_LIGHT, feather=4)

    # ---- head ----
    cv.ellipse(512, 470, 235, 210, GINGER, feather=4)
    # Cheek fluff.
    cv.ellipse(300, 540, 52, 60, GINGER, feather=4)
    cv.ellipse(724, 540, 52, 60, GINGER, feather=4)
    # Forehead tabby stripes.
    for (x, y, rx, ry) in [(512, 298, 15, 36), (468, 308, 12, 30),
                           (556, 308, 12, 30)]:
        cv.ellipse(x, y, rx, ry, GINGER_DARK, alpha=0.8, feather=2)
    # Soft blush.
    cv.ellipse(385, 565, 34, 20, PINK_SOFT, alpha=0.55, feather=4)
    cv.ellipse(639, 565, 34, 20, PINK_SOFT, alpha=0.55, feather=4)

    # ---- eyes: big, amber, full of light ----
    for cx in (425, 599):
        cv.ellipse(cx, 465, 52, 62, EYE_DEEP, feather=2)
        cv.ellipse(cx, 465, 46, 56, EYE_AMBER, feather=2)
        cv.ellipse(cx, 462, 30, 40, (244, 190, 84), feather=2)
        # Tall dark pupil, gazing slightly upward.
        cv.ellipse(cx, 462, 15, 48, INK, feather=1)
        # Two bright highlights: the sparkle that melts viewers.
        cv.circle(cx - 16, 438, 14, WHITE, feather=1)
        cv.circle(cx + 12, 490, 6, WHITE, alpha=0.9, feather=1)
        # Upper lid line.
        cv.curve((cx - 52, 425), (cx, 402), (cx + 52, 425),
                 GINGER_DARK, 4, alpha=0.7)

    # ---- muzzle, nose, mouth ----
    cv.ellipse(512, 585, 105, 62, FUR_LIGHT, feather=4)
    cv.polygon([(490, 538), (534, 538), (512, 568)], PINK)
    cv.circle(512, 542, 10, PINK)
    cv.curve((512, 570), (496, 592), (478, 592), BROWN, 3, alpha=0.85)
    cv.curve((512, 570), (528, 592), (546, 592), BROWN, 3, alpha=0.85)

    # ---- whiskers ----
    for (x0, y0, x1, y1) in [(430, 575, 298, 544), (430, 590, 302, 590),
                             (430, 605, 308, 636)]:
        cv.line((x0, y0), (x1, y1), (255, 250, 238), 2, alpha=0.85)
    for (x0, y0, x1, y1) in [(594, 575, 726, 544), (594, 590, 722, 590),
                             (594, 605, 716, 636)]:
        cv.line((x0, y0), (x1, y1), (255, 250, 238), 2, alpha=0.85)

    # ---- paws draped over the basket rim ----
    # A ginger rim first, so each paw reads apart from the white chest.
    for cx in (398, 626):
        cv.ellipse(cx, 752, 60, 36, GINGER_DARK, alpha=0.9, feather=2)
        cv.ellipse(cx, 750, 55, 31, FUR_LIGHT, feather=2)
        for dx in (-22, 0, 22):
            cv.line((cx + dx, 760), (cx + dx, 780), (190, 130, 80), 2,
                    alpha=0.9)


def draw_yarn(cv):
    # A ball of red yarn beside the basket, thread trailing toward Mochi.
    cv.circle(190, 900, 68, YARN, feather=3)
    cv.curve((135, 860), (190, 830), (245, 862), YARN_DARK, 5, alpha=0.8)
    cv.curve((130, 905), (190, 935), (250, 905), YARN_DARK, 5, alpha=0.8)
    cv.curve((150, 945), (195, 885), (235, 945), YARN_DARK, 5, alpha=0.7)
    cv.curve((255, 880), (330, 905), (430, 860), YARN_DARK, 4, alpha=0.8)


def draw_extras(cv):
    # A little heart floating by her cheek.
    cv.heart(778, 330, 74, PINK, alpha=0.95)
    cv.heart(778, 330, 52, (245, 140, 155), alpha=0.9)
    # Name tag on the basket.
    cv.round_rect(452, 895, 572, 939, 10, FUR_LIGHT)
    cv.round_rect(452, 895, 572, 939, 10, BROWN, alpha=0.0)  # no-op keep
    draw_text(cv, 466, 907, "Mochi", 3, BROWN)


def render():
    cv = Canvas(W, H)
    draw_background(cv)
    draw_tail(cv)
    draw_basket(cv)
    draw_kitten(cv)
    draw_yarn(cv)
    draw_extras(cv)
    return cv


# -------------------------------------------------------------------- png
def _chunk(kind, data):
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def write_png(cv, path):
    raw = bytearray()
    for row in cv.rows:
        raw.append(0)  # filter: none
        raw += row
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += _chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    os.chmod(path, 0o644)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, OUT_NAME)
    cv = render()
    size = write_png(cv, path)
    print("wrote %s (%d bytes)" % (path, size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
