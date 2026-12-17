#!/usr/bin/env python3
"""Night Shift Operator: Retro-Futuristic Mission Patch.

Pure-stdlib deterministic renderer: draws a high-contrast circular mission
patch (autonomous night-shift AI operator) at 2x supersampling, box-downsamples
to 1024x1024 and writes a PNG to $MAKEFUN_OUTPUT_DIR/entry.png (fallback /output).
No randomness beyond a fixed-seed LCG, no external assets, no clock reads.
"""
import math
import os
import struct
import sys
import zlib

SS = 2                 # supersampling factor
W = 1024               # final size
SW = W * SS            # working size
buf = bytearray(SW * SW * 3)

# ---------------------------------------------------------------- palette
INK = (13, 21, 38)
NAVY_BG = (12, 20, 42)
FIELD_TOP = (24, 40, 88)
FIELD_BOT = (12, 22, 48)
CREAM = (246, 235, 210)
ORANGE = (242, 100, 48)
AMBER = (246, 183, 60)
TEAL = (46, 196, 182)
SKY_SLIT = (16, 28, 62)
DOT_DIM = (52, 70, 120)


def px(x, y, c):
    if 0 <= x < SW and 0 <= y < SW:
        i = (y * SW + x) * 3
        buf[i:i + 3] = bytes(c)


def hspan(y, x0, x1, c):
    """Fill horizontal span [x0, x1] on row y (working coords)."""
    if y < 0 or y >= SW:
        return
    x0 = max(0, x0)
    x1 = min(SW - 1, x1)
    if x1 < x0:
        return
    i = (y * SW + x0) * 3
    buf[i:i + (x1 - x0 + 1) * 3] = bytes(c) * (x1 - x0 + 1)


def fill_rect(x, y, w, h, c):
    x0, y0 = int(round(x * SS)), int(round(y * SS))
    x1, y1 = int(round((x + w) * SS)) - 1, int(round((y + h) * SS)) - 1
    for yy in range(y0, y1 + 1):
        hspan(yy, x0, x1, c)


def fill_circle(cx, cy, r, c):
    cx, cy, r = cx * SS, cy * SS, r * SS
    y0, y1 = int(math.floor(cy - r)), int(math.ceil(cy + r))
    for yy in range(y0, y1 + 1):
        dy = yy + 0.5 - cy
        if abs(dy) > r:
            continue
        dx = math.sqrt(r * r - dy * dy)
        hspan(yy, int(math.floor(cx - dx)), int(math.ceil(cx + dx)) - 1, c)


def fill_ring(cx, cy, r_out, r_in, c):
    cx, cy = cx * SS, cy * SS
    ro, ri = r_out * SS, r_in * SS
    y0, y1 = int(math.floor(cy - ro)), int(math.ceil(cy + ro))
    for yy in range(y0, y1 + 1):
        dy = yy + 0.5 - cy
        if abs(dy) > ro:
            continue
        dxo = math.sqrt(ro * ro - dy * dy)
        x0, x1 = int(math.floor(cx - dxo)), int(math.ceil(cx + dxo)) - 1
        if abs(dy) < ri:
            dxi = math.sqrt(ri * ri - dy * dy)
            hspan(yy, x0, int(math.floor(cx - dxi)) - 1, c)
            hspan(yy, int(math.ceil(cx + dxi)), x1, c)
        else:
            hspan(yy, x0, x1, c)


def fill_polygon(pts, c):
    """Scanline even-odd fill. pts in final coords."""
    P = [(x * SS, y * SS) for x, y in pts]
    ys = [p[1] for p in P]
    y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
    n = len(P)
    for yy in range(y0, y1 + 1):
        yc = yy + 0.5
        xs = []
        for i in range(n):
            x1, y1p = P[i]
            x2, y2p = P[(i + 1) % n]
            if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                xs.append(x1 + (yc - y1p) * (x2 - x1) / (y2p - y1p))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            hspan(yy, int(math.floor(xs[i])), int(math.ceil(xs[i + 1])) - 1, c)


def fill_rounded_rect(x, y, w, h, r, c):
    fill_rect(x + r, y, w - 2 * r, h, c)
    fill_rect(x, y + r, w, h - 2 * r, c)
    fill_circle(x + r, y + r, r, c)
    fill_circle(x + w - r, y + r, r, c)
    fill_circle(x + r, y + h - r, r, c)
    fill_circle(x + w - r, y + h - r, r, c)


def thick_line(x0, y0, x1, y1, w, c):
    dist = math.hypot(x1 - x0, y1 - y0)
    steps = max(1, int(dist / max(1.0, w * 0.35)))
    for i in range(steps + 1):
        t = i / steps
        fill_circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, w / 2, c)


def crescent(cx, cy, r, c, cut_dx, cut_dy, cut_r):
    """Disc of colour c with a circular bite removed (mask fill, small bbox)."""
    x0, x1 = int((cx - r) * SS), int((cx + r) * SS)
    y0, y1 = int((cy - r) * SS), int((cy + r) * SS)
    for yy in range(y0, y1 + 1):
        for xx in range(x0, x1 + 1):
            fx, fy = xx / SS, yy / SS
            if (fx - cx) ** 2 + (fy - cy) ** 2 <= r * r and \
               (fx - cx - cut_dx) ** 2 + (fy - cy - cut_dy) ** 2 > cut_r * cut_r:
                px(xx, yy, c)


def sparkle(cx, cy, r, c):
    """Four-point star."""
    w = r * 0.22
    fill_polygon([(cx, cy - r), (cx + w, cy - w), (cx + r, cy), (cx + w, cy + w),
                  (cx, cy + r), (cx - w, cy + w), (cx - r, cy), (cx - w, cy - w)], c)


def diamond(cx, cy, r, c):
    fill_polygon([(cx, cy - r), (cx + r * 0.7, cy), (cx, cy + r), (cx - r * 0.7, cy)], c)


def ellipse_point(cx, cy, rx, ry, rot_deg, t_deg):
    t = math.radians(t_deg)
    rot = math.radians(rot_deg)
    ex, ey = rx * math.cos(t), ry * math.sin(t)
    return (cx + ex * math.cos(rot) - ey * math.sin(rot),
            cy + ex * math.sin(rot) + ey * math.cos(rot))


def ellipse_arc(cx, cy, rx, ry, rot_deg, t0, t1, w, c):
    steps = max(8, int(abs(t1 - t0) / 2))
    prev = ellipse_point(cx, cy, rx, ry, rot_deg, t0)
    for i in range(1, steps + 1):
        p = ellipse_point(cx, cy, rx, ry, rot_deg, t0 + (t1 - t0) * i / steps)
        thick_line(prev[0], prev[1], p[0], p[1], w, c)
        prev = p


# ---------------------------------------------------------------- stroke font
# Glyphs as polylines on a 4 (x) by 6 (y) grid, y pointing down.
GLYPHS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(1, 4), (3, 4)]],
    "C": [[(4, 1), (2, 0), (0, 2), (0, 4), (2, 6), (4, 5)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(4, 0), (0, 0), (0, 6)], [(0, 3), (3, 3)]],
    "G": [[(4, 1), (2, 0), (0, 2), (0, 4), (2, 6), (4, 6), (4, 3), (2, 3)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(0, 0), (4, 0)], [(0, 6), (4, 6)]],
    "M": [[(0, 6), (0, 0), (2, 3), (4, 0), (4, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1, 0), (3, 0), (4, 2), (4, 4), (3, 6), (1, 6), (0, 4), (0, 2), (1, 0)]],
    "P": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)]],
    "R": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)], [(2, 3), (4, 6)]],
    "S": [[(4, 1), (2, 0), (0, 1), (0, 2), (2, 3), (4, 4), (4, 5), (2, 6), (0, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 4), (1, 6), (3, 6), (4, 4), (4, 0)]],
    "0": [[(1, 0), (3, 0), (4, 2), (4, 4), (3, 6), (1, 6), (0, 4), (0, 2), (1, 0)]],
    "2": [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 2), (0, 6), (4, 6)]],
    "6": [[(3, 0), (1, 2), (0, 4), (1, 6), (3, 6), (4, 4), (3, 3), (1, 3), (0, 4)]],
    "7": [[(0, 0), (4, 0), (2, 6)]],
    " ": [],
}


def draw_glyph(ch, cx, cy, h, w, c, rot_deg=0.0):
    if ch in "·.":
        fill_circle(cx, cy, w * 0.55, c)
        return
    unit = h / 6.0
    gw = 4 * unit
    rot = math.radians(rot_deg)
    cr, sr = math.cos(rot), math.sin(rot)

    def tf(gx, gy):
        lx, ly = gx * unit - gw / 2, gy * unit - h / 2
        return (cx + lx * cr - ly * sr, cy + lx * sr + ly * cr)

    for line in GLYPHS.get(ch, []):
        for i in range(len(line) - 1):
            a = tf(*line[i])
            b = tf(*line[i + 1])
            thick_line(a[0], a[1], b[0], b[1], w, c)
        for p in line:
            q = tf(*p)
            fill_circle(q[0], q[1], w / 2, c)


def text_centered(s, cx, cy, h, w, c):
    unit = h / 6.0
    adv = 5 * unit
    total = adv * len(s) - unit
    x = cx - total / 2 + 2 * unit
    for ch in s:
        draw_glyph(ch, x, cy, h, w, c)
        x += adv


def arc_text(s, cx, cy, radius, h, w, c, top=True):
    unit = h / 6.0
    adv = 5 * unit
    step = math.degrees(adv / radius)
    total = step * (len(s) - 1)
    for i, ch in enumerate(s):
        if top:
            theta = -90 - total / 2 + i * step
            rot = theta + 90
        else:
            theta = 90 + total / 2 - i * step
            rot = theta - 90
        t = math.radians(theta)
        draw_glyph(ch, cx + radius * math.cos(t), cy + radius * math.sin(t),
                   h, w, c, rot)


# ---------------------------------------------------------------- scene
def draw():
    # background
    fill_rect(0, 0, W, W, NAVY_BG)
    # faint deterministic starfield in the corners (fixed-seed LCG)
    seed = 20261217
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % 2147483648
        x = seed % W
        seed = (seed * 1103515245 + 12345) % 2147483648
        y = seed % W
        if math.hypot(x - 512, y - 512) > 492:
            fill_circle(x, y, 2, DOT_DIM)

    # patch body: cream ring + inner field
    fill_circle(512, 512, 478, CREAM)
    fill_circle(512, 512, 420, FIELD_BOT)
    # vertical gradient inside the field (row spans clipped to the disc)
    for yy in range(SW):
        fy = yy / SS
        dy = fy - 512
        if abs(dy) >= 420:
            continue
        t = (fy - 92) / 840.0
        col = tuple(int(FIELD_TOP[i] + (FIELD_BOT[i] - FIELD_TOP[i]) * t) for i in range(3))
        dx = math.sqrt(420 * 420 - dy * dy) * SS
        hspan(yy, int(512 * SS - dx), int(512 * SS + dx) - 1, col)
    fill_ring(512, 512, 420, 406, ORANGE)

    # retro sun: amber disc, cream core, navy slits near the base
    fill_circle(512, 475, 245, AMBER)
    fill_circle(512, 475, 202, CREAM)
    for sy, sh in ((606, 12), (638, 16), (668, 20)):
        dy = sy + sh / 2 - 475
        half = math.sqrt(max(0.0, 245 * 245 - dy * dy))
        fill_rect(512 - half, sy, 2 * half, sh, SKY_SLIT)

    # orbit ring (back half first; front half redrawn after the operator)
    ellipse_arc(512, 500, 332, 104, -16, 0, 360, 13, TEAL)

    # stars inside the field
    sparkle(248, 478, 27, CREAM)
    sparkle(778, 428, 21, CREAM)
    sparkle(706, 252, 16, AMBER)
    sparkle(300, 640, 15, TEAL)
    for sx, sy in ((210, 340), (820, 580), (660, 180), (350, 190), (800, 300)):
        fill_circle(sx, sy, 4, CREAM)

    # unit badge
    fill_circle(296, 296, 46, CREAM)
    fill_ring(296, 296, 46, 39, INK)
    text_centered("07", 296, 297, 40, 8, INK)

    # ---- operator bust -------------------------------------------------
    # shoulders
    fill_polygon([(424, 612), (600, 612), (664, 706), (360, 706)], INK)
    fill_polygon([(472, 628), (552, 628), (512, 676)], ORANGE)
    fill_circle(512, 690, 9, TEAL)
    fill_circle(452, 668, 6, AMBER)
    fill_circle(572, 668, 6, AMBER)
    # head
    fill_rounded_rect(372, 330, 280, 292, 62, INK)
    # headset band + ear pucks
    ellipse_arc(512, 486, 168, 168, 0, 180, 360, 20, ORANGE)
    fill_circle(370, 486, 35, ORANGE)
    fill_circle(654, 486, 35, ORANGE)
    fill_circle(370, 486, 15, INK)
    fill_circle(654, 486, 15, INK)
    fill_circle(370, 486, 6, TEAL)
    fill_circle(654, 486, 6, TEAL)
    # face plate
    fill_rounded_rect(404, 382, 216, 172, 42, CREAM)
    # eyes
    fill_circle(463, 452, 25, INK)
    fill_circle(561, 452, 25, INK)
    fill_circle(463, 452, 11, AMBER)
    fill_circle(561, 452, 11, AMBER)
    fill_circle(467, 448, 4, CREAM)
    fill_circle(565, 448, 4, CREAM)
    # mouth grille
    for gy in (500, 516, 532):
        fill_rect(476, gy, 72, 8, INK)
    # antenna + moon badge
    thick_line(512, 332, 512, 282, 12, INK)
    fill_circle(512, 238, 47, INK)
    fill_ring(512, 238, 47, 41, AMBER)
    crescent(508, 238, 27, AMBER, 12, -6, 22)
    sparkle(532, 222, 9, CREAM)

    # orbit ring front half + planet
    ellipse_arc(512, 500, 332, 104, -16, 8, 172, 13, TEAL)
    px_, py_ = ellipse_point(512, 500, 332, 104, -16, 205)
    fill_circle(px_, py_, 21, ORANGE)
    fill_ring(px_, py_, 21, 16, INK)
    fill_circle(px_ - 6, py_ - 6, 5, CREAM)

    # ribbon banner
    fill_polygon([(256, 744), (300, 744), (300, 800), (256, 800), (274, 772)], ORANGE)
    fill_polygon([(768, 744), (724, 744), (724, 800), (768, 800), (750, 772)], ORANGE)
    fill_rect(288, 736, 448, 72, CREAM)
    fill_rect(288, 736, 448, 8, AMBER)
    text_centered("AUTONOMOUS AI", 512, 774, 38, 8, INK)
    text_centered("EST · 2026", 512, 856, 30, 6, CREAM)

    # ring stitching + separators + curved lettering
    for a in range(0, 360, 6):
        t = math.radians(a)
        fill_circle(512 + 471 * math.cos(t), 512 + 471 * math.sin(t), 3.2, INK)
    diamond(512 - 447, 512, 17, ORANGE)
    diamond(512 + 447, 512, 17, ORANGE)
    arc_text("NIGHT SHIFT", 512, 512, 447, 42, 9, INK, top=True)
    arc_text("OPERATOR", 512, 512, 447, 42, 9, INK, top=False)


# ---------------------------------------------------------------- output
def downsample():
    out = bytearray(W * W * 3)
    for y in range(W):
        row0 = (2 * y) * SW * 3
        row1 = (2 * y + 1) * SW * 3
        orow = y * W * 3
        for x in range(W):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            o = orow + 3 * x
            out[o] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) // 4
            out[o + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4] + 2) // 4
            out[o + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5] + 2) // 4
    return out


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    draw()
    data = png_bytes(downsample())
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "entry.png"), "wb") as f:
        f.write(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
