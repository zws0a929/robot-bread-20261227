#!/usr/bin/env python3
"""A tiny flour-dusted robot proudly hoists a hilariously lopsided loaf.

Pure standard library. Renders at 2x and box-downsamples for smooth edges,
then writes a deterministic 1024x1024 PNG.
"""
import math
import os
import struct
import zlib

W = H = 1024
S = 2  # supersample factor
RW, RH = W * S, H * S
px = bytearray(RW * RH * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def blend(x, y, color, alpha=1.0):
    if 0 <= x < RW and 0 <= y < RH and alpha > 0:
        i = (y * RW + x) * 3
        if alpha >= 1.0:
            px[i], px[i + 1], px[i + 2] = color
        else:
            px[i] = clamp(px[i] * (1 - alpha) + color[0] * alpha)
            px[i + 1] = clamp(px[i + 1] * (1 - alpha) + color[1] * alpha)
            px[i + 2] = clamp(px[i + 2] * (1 - alpha) + color[2] * alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
    cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
    ext = max(rx, ry) + 2
    ca, sa = math.cos(rot), math.sin(rot)
    # Row spans from the quadratic in dx; 2x supersampling smooths edges.
    qa = (ca / rx) ** 2 + (sa / ry) ** 2
    solid = bytes(color)
    for y in range(max(0, int(cy - ext)), min(RH - 1, int(cy + ext)) + 1):
        dy = y - cy
        qb = 2 * dy * (ca * sa / rx ** 2 - sa * ca / ry ** 2)
        qc = (dy * sa / rx) ** 2 + (dy * ca / ry) ** 2 - 1.0
        disc = qb * qb - 4 * qa * qc
        if disc < 0:
            continue
        root = math.sqrt(disc)
        x0 = max(0, int(cx + (-qb - root) / (2 * qa)))
        x1 = min(RW - 1, int(cx + (-qb + root) / (2 * qa)))
        if x1 < x0:
            continue
        if alpha >= 1.0:
            i = (y * RW + x0) * 3
            px[i:i + (x1 - x0 + 1) * 3] = solid * (x1 - x0 + 1)
        else:
            for x in range(x0, x1 + 1):
                blend(x, y, color, alpha)


def rrect(x0, y0, x1, y1, r, color, alpha=1.0):
    x0, y0, x1, y1, r = x0 * S, y0 * S, x1 * S, y1 * S, r * S
    solid = bytes(color)
    for y in range(max(0, int(y0)), min(RH - 1, int(y1)) + 1):
        qy = max(y0 + r - y, 0, y - (y1 - r))
        if qy > r:
            continue
        inset = r - math.sqrt(max(0.0, r * r - qy * qy))
        xa, xb = int(x0 + inset), int(x1 - inset)
        xa, xb = max(0, xa), min(RW - 1, xb)
        if alpha >= 1.0:
            i = (y * RW + xa) * 3
            px[i:i + (xb - xa + 1) * 3] = solid * (xb - xa + 1)
        else:
            for x in range(xa, xb + 1):
                blend(x, y, color, alpha)


def capsule(x0, y0, x1, y1, width, color, alpha=1.0):
    x0, y0, x1, y1, width = x0 * S, y0 * S, x1 * S, y1 * S, width * S
    lo_x, hi_x = int(min(x0, x1) - width), int(max(x0, x1) + width)
    lo_y, hi_y = int(min(y0, y1) - width), int(max(y0, y1) + width)
    dx, dy = x1 - x0, y1 - y0
    length2 = dx * dx + dy * dy or 1
    for y in range(lo_y, hi_y + 1):
        for x in range(lo_x, hi_x + 1):
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
            ex, ey = x - (x0 + t * dx), y - (y0 + t * dy)
            d = math.sqrt(ex * ex + ey * ey)
            if d <= width:
                a = alpha * (1.0 if d < width - 1.5 else max(0.0, (width - d) / 1.5))
                blend(x, y, color, a)


def poly(points, color, alpha=1.0):
    pts = [(x * S, y * S) for x, y in points]
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        nodes = []
        for i in range(len(pts)):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % len(pts)]
            if (ay <= y < by) or (by <= y < ay):
                nodes.append(ax + (y - ay) * (bx - ax) / (by - ay))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            xa = max(0, int(nodes[i]))
            xb = min(RW - 1, int(nodes[i + 1]))
            if alpha >= 1.0 and 0 <= y < RH and xb >= xa:
                j = (y * RW + xa) * 3
                px[j:j + (xb - xa + 1) * 3] = bytes(color) * (xb - xa + 1)
            else:
                for x in range(xa, xb + 1):
                    blend(x, y, color, alpha)


def arc(cx, cy, rx, ry, a0, a1, width, color, alpha=1.0):
    steps = 90
    prev = None
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if prev:
            capsule(prev[0], prev[1], p[0], p[1], width, color, alpha)
        prev = p


def background():
    top, mid, bot = (255, 236, 199), (255, 205, 150), (244, 164, 110)
    for y in range(RH):
        t = y / RH
        if t < 0.62:
            u = t / 0.62
            c = tuple(clamp(top[i] + (mid[i] - top[i]) * u) for i in range(3))
        else:
            u = (t - 0.62) / 0.38
            c = tuple(clamp(mid[i] + (bot[i] - mid[i]) * u) for i in range(3))
        row = bytes(c) * RW
        px[y * RW * 3:(y + 1) * RW * 3] = row
    # Big arched kitchen window / sun halo behind the hero loaf.
    ellipse(512, 470, 430, 455, (255, 244, 214), 0.85)
    ellipse(512, 470, 392, 420, (255, 226, 170), 0.75)
    # Tile hints low on the wall.
    for x in range(64, 1024, 128):
        capsule(x, 760, x, 905, 3, (222, 145, 96), 0.28)
    capsule(0, 830, 1024, 830, 3, (222, 145, 96), 0.28)
    # Hanging utensils, kept simple and far from the focal point.
    capsule(112, 150, 112, 300, 7, (146, 96, 66), 0.75)
    ellipse(112, 335, 34, 48, (176, 116, 78), 0.8)
    capsule(918, 140, 918, 275, 7, (146, 96, 66), 0.75)
    ellipse(918, 312, 40, 40, (196, 128, 82), 0.8)
    ellipse(918, 312, 27, 27, (255, 226, 170), 0.9)


TEAL = (38, 139, 143)
TEAL_D = (24, 96, 105)
CREAM = (255, 248, 231)
CORAL = (244, 114, 92)


def robot_arms():
    # Arms straining upward; the loaf (drawn next) overlaps the wrists.
    capsule(392, 800, 300, 610, 34, TEAL_D)
    capsule(300, 610, 338, 452, 30, TEAL)
    capsule(632, 800, 724, 600, 34, TEAL_D)
    capsule(724, 600, 690, 438, 30, TEAL)
    ellipse(300, 610, 38, 38, TEAL_D)
    ellipse(724, 600, 38, 38, TEAL_D)
    ellipse(300, 610, 18, 18, (255, 196, 92))
    ellipse(724, 600, 18, 18, (255, 196, 92))


def robot_front():
    # Body and apron.
    rrect(372, 742, 652, 940, 78, TEAL_D)
    rrect(388, 756, 636, 928, 66, TEAL)
    poly([(448, 782), (576, 782), (612, 928), (412, 928)], CREAM)
    capsule(448, 782, 576, 782, 10, CORAL)
    # Apron pocket with a tiny heart.
    rrect(472, 852, 552, 916, 18, (255, 226, 190))
    ellipse(496, 878, 17, 16, CORAL)
    ellipse(528, 878, 17, 16, CORAL)
    poly([(480, 884), (544, 884), (512, 914)], CORAL)
    # Neck and head shell.
    rrect(478, 724, 546, 772, 18, TEAL_D)
    ellipse(512, 930, 190, 26, (150, 84, 52), 0.35)  # counter shadow
    rrect(322, 540, 702, 772, 96, TEAL_D)
    rrect(338, 554, 686, 758, 84, (126, 199, 196))
    # Ear knobs.
    ellipse(322, 656, 34, 48, TEAL_D)
    ellipse(702, 656, 34, 48, TEAL_D)
    ellipse(322, 656, 17, 27, (255, 196, 92))
    ellipse(702, 656, 17, 27, (255, 196, 92))
    # Face screen.
    rrect(378, 584, 646, 736, 72, (24, 52, 66))
    rrect(392, 596, 632, 724, 62, (35, 74, 88))
    # Huge earnest eyes looking up at the loaf.
    for cx in (456, 568):
        ellipse(cx, 654, 42, 52, (255, 255, 255))
        ellipse(cx, 640, 25, 34, (22, 42, 54))
        ellipse(cx - 9, 626, 10, 13, (255, 255, 255))
        ellipse(cx + 10, 652, 6, 8, (140, 220, 225))
    # Raised worried-proud brows.
    arc(456, 606, 40, 22, math.pi * 1.12, math.pi * 1.82, 7, CREAM)
    arc(568, 606, 40, 22, math.pi * 1.18, math.pi * 1.88, 7, CREAM)
    # Open delighted mouth and rosy cheeks.
    ellipse(512, 706, 34, 25, (255, 248, 231))
    ellipse(512, 712, 24, 16, (146, 52, 58))
    ellipse(512, 720, 15, 8, (244, 130, 130))
    ellipse(410, 700, 30, 18, (255, 138, 122), 0.75)
    ellipse(614, 700, 30, 18, (255, 138, 122), 0.75)
    # Crooked chef hat, squashed by effort.
    ellipse(430, 528, 82, 58, (238, 226, 205))
    ellipse(512, 500, 96, 72, CREAM)
    ellipse(596, 526, 80, 56, (255, 252, 242))
    poly([(404, 548), (632, 522), (640, 578), (396, 596)], CREAM)
    capsule(404, 580, 638, 554, 8, (232, 214, 190))
    # Antenna poking through the hat, with a warm bulb.
    capsule(512, 492, 512, 446, 7, TEAL_D)
    ellipse(512, 438, 17, 17, (255, 196, 92))
    ellipse(506, 432, 6, 6, (255, 244, 200))


def loaf():
    # Steam curls first, so they sit behind the crust.
    for cx, cy, r in ((330, 92, 46), (512, 66, 56), (700, 96, 44)):
        arc(cx, cy, r, r * 0.72, math.pi * 0.15, math.pi * 1.25, 9,
            (255, 255, 255), 0.55)
    rot = -0.20
    # Drop shadow, then the great lopsided body: high left, drooping right.
    ellipse(532, 330, 352, 196, (166, 92, 48), 0.45, rot)
    ellipse(512, 302, 356, 202, (176, 99, 44), 1.0, rot)
    ellipse(500, 288, 340, 188, (205, 130, 58), 1.0, rot)
    ellipse(478, 262, 306, 158, (226, 158, 76), 1.0, rot)
    ellipse(448, 232, 252, 118, (240, 184, 102), 0.95, rot)
    # The droopy ear: one side gave up and slid down.
    ellipse(806, 386, 118, 148, (190, 112, 50), 1.0, 0.42)
    ellipse(796, 376, 96, 126, (218, 146, 70), 1.0, 0.42)
    ellipse(776, 350, 62, 88, (238, 178, 98), 0.9, 0.42)
    # A proud bump on the high side.
    ellipse(252, 252, 112, 96, (218, 146, 70), 1.0, -0.3)
    ellipse(244, 236, 86, 72, (238, 178, 98), 0.95, -0.3)
    # Toasted patches.
    for cx, cy, rx, ry in ((360, 330, 74, 38), (590, 356, 92, 42),
                           (680, 250, 64, 34), (300, 196, 54, 28)):
        ellipse(cx, cy, rx, ry, (188, 108, 48), 0.45, rot)
    # Pale scoring slashes, opening like little smiles.
    for cx, cy in ((348, 238), (500, 204), (646, 196)):
        arc(cx, cy, 62, 30, math.pi * 0.08, math.pi * 0.92, 17,
            (255, 232, 190))
        arc(cx, cy + 8, 52, 24, math.pi * 0.12, math.pi * 0.88, 8,
            (214, 146, 78), 0.8)
    # Flour dusting baked onto the crust.
    for cx, cy, rx, ry in ((420, 168, 92, 30), (610, 150, 76, 26),
                           (250, 300, 58, 24), (720, 318, 66, 26)):
        ellipse(cx, cy, rx, ry, (255, 250, 238), 0.5, rot)
    # A crack where the droop tore, showing soft crumb.
    poly([(748, 312), (782, 348), (762, 392), (728, 354)], (255, 238, 204), 0.9)
    poly([(752, 328), (772, 350), (760, 380), (740, 354)], (250, 222, 172), 0.9)


def counter():
    poly([(0, 908), (1024, 908), (1024, 1024), (0, 1024)], (176, 108, 66))
    poly([(0, 908), (1024, 908), (1024, 936), (0, 936)], (205, 140, 88))
    for x in range(90, 1024, 170):
        capsule(x, 944, x - 26, 1024, 4, (150, 88, 52), 0.5)


def props():
    # Tipped flour sack on the left, spilling its contents.
    poly([(92, 902), (120, 790), (226, 772), (258, 902)], (232, 205, 168))
    poly([(120, 790), (226, 772), (238, 822), (112, 838)], (214, 182, 140))
    ellipse(176, 846, 42, 34, (255, 250, 238), 0.9)
    ellipse(286, 912, 74, 22, (255, 250, 238), 0.95)
    ellipse(238, 922, 52, 16, (255, 255, 255), 0.9)
    # Rolling pin abandoned mid-chaos.
    capsule(96, 962, 330, 930, 20, (222, 168, 112))
    capsule(70, 966, 112, 960, 11, (168, 104, 62))
    capsule(318, 932, 362, 926, 11, (168, 104, 62))
    # Bowl on the right with dough escaping over the rim.
    ellipse(862, 884, 118, 58, (70, 150, 152))
    ellipse(862, 862, 124, 42, (96, 178, 178))
    ellipse(838, 842, 76, 44, (250, 228, 190))
    ellipse(902, 852, 58, 38, (246, 216, 172))
    ellipse(952, 896, 30, 52, (246, 216, 172))  # dough dripping down
    ellipse(952, 946, 24, 18, (246, 216, 172))
    ellipse(820, 826, 30, 16, (255, 248, 231), 0.8)
    # Two eggs, one cracked in triumph.
    ellipse(712, 934, 30, 38, (255, 244, 222))
    poly([(756, 916), (786, 900), (800, 928), (782, 950), (760, 944)],
         (255, 244, 222))
    ellipse(782, 946, 26, 12, (255, 196, 92))


def hands():
    # Mitten hands gripping the underside of the loaf.
    for cx, cy in ((338, 424), (690, 420)):
        ellipse(cx, cy, 46, 36, TEAL_D)
        ellipse(cx, cy - 4, 38, 29, TEAL)
        for dx in (-24, 0, 24):
            ellipse(cx + dx, cy - 30, 13, 18, TEAL)
        ellipse(cx - 12, cy - 12, 16, 9, (255, 255, 255), 0.55)


def flour_chaos():
    # Flour clouds bursting around the loaf and robot.
    for cx, cy, r in ((196, 430, 54), (838, 520, 62), (250, 640, 44),
                      (790, 680, 48), (512, 452, 40)):
        for dx, dy, rr in ((0, 0, r), (-r * 0.7, 10, r * 0.66),
                           (r * 0.7, 12, r * 0.6), (0, -r * 0.45, r * 0.62)):
            ellipse(cx + dx, cy + dy, rr, rr * 0.78, (255, 252, 244), 0.5)
    # Flour all over the robot: hat, cheeks, screen corner, apron.
    for cx, cy, rx, ry in ((470, 508, 58, 26), (600, 540, 44, 20),
                           (408, 716, 34, 20), (628, 612, 30, 18),
                           (512, 820, 66, 26), (452, 896, 40, 18),
                           (356, 600, 36, 24), (676, 700, 34, 22)):
        ellipse(cx, cy, rx, ry, (255, 255, 255), 0.62)
    # A perfect flour handprint on the apron.
    ellipse(580, 872, 20, 24, (255, 255, 255), 0.85)
    for dx, dy in ((-24, -30), (-8, -38), (8, -38), (24, -28), (34, -6)):
        ellipse(580 + dx, 872 + dy, 8, 15, (255, 255, 255), 0.85)
    # Deterministic drifting flour motes (seeded LCG, no randomness).
    seed = 20261227
    for _ in range(260):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        y = seed % 1024
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        r = 2 + seed % 6
        ellipse(x, y, r, r, (255, 255, 255), 0.35)
    # Sparkles of pride around the loaf.
    for cx, cy, r in ((150, 210, 30), (884, 190, 34), (806, 640, 24),
                      (208, 540, 22)):
        poly([(cx, cy - r), (cx + r * 0.24, cy - r * 0.24),
              (cx + r, cy), (cx + r * 0.24, cy + r * 0.24),
              (cx, cy + r), (cx - r * 0.24, cy + r * 0.24),
              (cx - r, cy), (cx - r * 0.24, cy - r * 0.24)],
             (255, 214, 110), 0.95)
    # Soft vignette to keep the thumbnail focal.
    for i in range(30):
        a = 0.05 * (30 - i) / 30
        d = i * 3
        capsule(d, d, 1024 - d, d, 3, (120, 62, 34), a)
        capsule(d, 1024 - d, 1024 - d, 1024 - d, 3, (120, 62, 34), a)
        capsule(d, d, d, 1024 - d, 3, (120, 62, 34), a)
        capsule(1024 - d, d, 1024 - d, 1024 - d, 3, (120, 62, 34), a)


def write_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        for x in range(W):
            r = g = b = 0
            for dy in range(S):
                base = ((y * S + dy) * RW + x * S) * 3
                for dx in range(S):
                    i = base + dx * 3
                    r += px[i]; g += px[i + 1]; b += px[i + 2]
            n = S * S
            raw += bytes((r // n, g // n, b // n))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    os.chmod(path, 0o644)


def main():
    background()
    robot_arms()
    loaf()
    counter()
    robot_front()
    props()
    hands()
    flour_chaos()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
