#!/usr/bin/env python3
# =====================================================================
#  NEON DECK // MECHA-DJ  --  artwork generator for the Innioasis Y2
#  "Reborn" skin.  Pillow + standard library only, no downloads/fonts.
#  Every PNG named in skin.json is drawn here in code, supersampled
#  at 4x and downscaled with LANCZOS.  Output goes to ./images/.
#  Semi-transparent ink is drawn on a overlay layer and alpha-composited
#  (ImageDraw alone does not blend), so glows/bevels stay clean.
# =====================================================================
import math, os, random
from PIL import Image, ImageDraw, ImageFilter, ImageChops

SS   = 4                                  # supersampling factor
HERE = os.path.dirname(os.path.abspath(__file__))
# Output: images/ beside the shipped skin (or the folder given as the first argument).
import sys
OUT  = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "skins", "mecha-dj", "images")
os.makedirs(OUT, exist_ok=True)

CYAN   = (0, 229, 255)
MAG    = (255, 43, 214)
AMBER  = (255, 179, 0)
WHITE  = (235, 248, 255)

AREA = 0
COUNT = 0

def A(c, a=255):  return (c[0], c[1], c[2], a)
def mix(c1, c2, t):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * t)) for i in range(3))
def B(*v):        return [x * SS for x in v]          # final px -> SS px
def new(w, h, c=(0, 0, 0, 0)):
    return Image.new("RGBA", (w * SS, h * SS), c)

def D(im):
    # draw into a persistent transparent ink layer; flush() blends it down
    ov = getattr(im, "_ink", None)
    if ov is None:
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        im._ink = ov
    return ImageDraw.Draw(ov)

def flush(im):
    ov = getattr(im, "_ink", None)
    if ov is not None:
        im.alpha_composite(ov)
        ImageDraw.Draw(ov).rectangle([0, 0, im.size[0] - 1, im.size[1] - 1],
                                     fill=(0, 0, 0, 0))

def save(im, w, h, name):
    global AREA, COUNT
    assert w <= 480 and h <= 360, name
    flush(im)
    im.resize((w, h), Image.LANCZOS).save(os.path.join(OUT, name))
    AREA += w * h; COUNT += 1
    print("  %-16s %3d x %3d" % (name, w, h))

def vgrad(w, h, c1, c2):                              # top -> bottom
    m = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGBA", (w, h), A(c2)),
                           Image.new("RGBA", (w, h), A(c1)), m)

def hgrad(w, h, c1, c2):                              # left -> right
    m = Image.linear_gradient("L").transpose(Image.ROTATE_90).resize((w, h))
    return Image.composite(Image.new("RGBA", (w, h), A(c2)),
                           Image.new("RGBA", (w, h), A(c1)), m)

def rmask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    return m

def glow(im, paint, color, blur, alpha=255):
    flush(im)
    m = Image.new("L", im.size, 0)
    paint(ImageDraw.Draw(m))
    m = m.filter(ImageFilter.GaussianBlur(blur * SS))
    if alpha < 255:
        m = m.point(lambda v: v * alpha // 255)
    lay = Image.new("RGBA", im.size, A(color, 0))
    lay.putalpha(m)
    im.alpha_composite(lay)

def neon(im, pts, color, w=1.2, blur=3, alpha=255, core=True):
    pts = [(x * SS, y * SS) for x, y in pts]
    glow(im, lambda d: d.line(pts, fill=255, width=max(1, int(w * SS))),
         color, blur, alpha)
    d = D(im)
    d.line(pts, fill=A(color, alpha), width=max(1, int(w * SS)))
    if core:
        flush(im)
        d.line(pts, fill=A(WHITE, alpha), width=max(1, int(w * SS * 0.4)))

def brush(im, box, seed=1, n=70, amax=12):
    rnd = random.Random(seed); d = D(im)
    x0, y0, x1, y1 = B(*box)
    for _ in range(n):
        y = rnd.uniform(y0 + 2 * SS, y1 - 2 * SS)
        c = A(WHITE if rnd.random() < 0.5 else (0, 0, 0), rnd.randint(2, amax))
        d.line([x0 + rnd.uniform(4 * SS, 10 * SS), y,
                x1 - rnd.uniform(4 * SS, 10 * SS), y], fill=c, width=1)

def panel(im, box, r, top, bot, seed=1):
    flush(im)
    x0, y0, x1, y1 = B(*box)
    w, h = int(x1 - x0), int(y1 - y0)
    im.paste(vgrad(w, h, top, bot), (int(x0), int(y0)), rmask(w, h, r * SS))
    d = D(im)
    d.rounded_rectangle(B(*box), r * SS, outline=A(mix(top, WHITE, 0.18), 160), width=SS)
    d.line([x0 + (r + 1) * SS, y0 + SS * 0.75, x1 - (r + 1) * SS, y0 + SS * 0.75],
           fill=A(mix(top, WHITE, 0.45), 170), width=SS)
    d.line([x0 + (r + 1) * SS, y1 - SS * 0.75, x1 - (r + 1) * SS, y1 - SS * 0.75],
           fill=A((0, 0, 0), 150), width=SS)
    brush(im, box, seed)
    flush(im)

def rivet(im, cx, cy, r=2.6, slot=True):
    d = D(im); cx, cy, r = cx * SS, cy * SS, r * SS
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=A((10, 14, 20)))
    d.ellipse([cx - r * .72, cy - r * .72, cx + r * .72, cy + r * .72], fill=A((74, 88, 104)))
    d.ellipse([cx - r * .55, cy - r * .62, cx + r * .05, cy - r * .05], fill=A((168, 186, 204)))
    if slot:
        d.line([cx - r * .5, cy + r * .35, cx + r * .5, cy - r * .35],
               fill=A((12, 16, 22)), width=max(1, int(SS * 0.7)))

def screw(im, cx, cy, r=3.0):
    rivet(im, cx, cy, r, slot=False)
    d = D(im); cx, cy, r = cx * SS, cy * SS, r * SS
    d.line([cx - r * .5, cy, cx + r * .5, cy], fill=A((12, 16, 22)), width=max(1, int(SS * .7)))
    d.line([cx, cy - r * .5, cx, cy + r * .5], fill=A((12, 16, 22)), width=max(1, int(SS * .7)))

def cone(im, cx, cy, r, ring):
    d = D(im); X, Y, R = cx * SS, cy * SS, r * SS
    glow(im, lambda dd: dd.ellipse([X - R, Y - R, X + R, Y + R],
         outline=255, width=int(1.4 * SS)), ring, 2.5, 150)
    d.ellipse([X - R, Y - R, X + R, Y + R], fill=A((13, 18, 26)),
              outline=A((64, 78, 94)), width=SS)
    d.ellipse([X - R * .86, Y - R * .86, X + R * .86, Y + R * .86],
              outline=A((28, 36, 48)), width=int(2.4 * SS))
    for f, c in [(0.70, (24, 31, 42)), (0.52, (36, 46, 60)), (0.34, (52, 64, 80))]:
        rr = R * f
        d.ellipse([X - rr, Y - rr, X + rr, Y + rr], fill=A(c))
    rr = R * 0.22
    d.ellipse([X - rr, Y - rr, X + rr, Y + rr], fill=A((120, 140, 160)))
    d.ellipse([X - rr * .7, Y - rr * .85, X + rr * .1, Y - rr * .1], fill=A((205, 224, 240)))
    flush(im)
    d.ellipse([X - R * .94, Y - R * .94, X + R * .94, Y + R * .94],
              outline=A(ring, 110), width=max(1, int(SS * 0.8)))
    for a in (45, 135, 225, 315):
        rad = math.radians(a)
        rivet(im, cx + math.cos(rad) * r * 0.93, cy + math.sin(rad) * r * 0.93, 1.4, slot=False)

def hazard(im, box):
    flush(im)
    x0, y0, x1, y1 = B(*box)
    w, h = int(x1 - x0), int(y1 - y0)
    t = Image.new("RGBA", (w, h), A((14, 18, 24)))
    td = D(t); st = 5 * SS
    for x in range(-h, w + st, st):
        td.polygon([(x, h), (x + h, 0), (x + h + 2.4 * SS, 0), (x + 2.4 * SS, h)],
                   fill=A(AMBER, 210))
    flush(t)
    im.paste(t, (int(x0), int(y0)), rmask(w, h, 2 * SS))
    D(im).rounded_rectangle(B(*box), 2 * SS, outline=A((8, 10, 14)), width=SS)

def button(im, box, lit):
    d = D(im)
    d.rounded_rectangle(B(*box), 2 * SS, fill=A((16, 22, 31)),
                        outline=A((74, 88, 104)), width=SS)
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    glow(im, lambda dd: dd.ellipse(B(cx - 2, cy - 2, cx + 2, cy + 2), fill=255), lit, 1.8, 200)
    d.ellipse(B(cx - 1.6, cy - 1.6, cx + 1.6, cy + 1.6), fill=A(lit))

# ---------------------------------------------------------------- bg
def make_bg():
    W, H = 480, 360
    im = new(W, H)
    im.alpha_composite(vgrad(W * SS, H * SS, (11, 16, 28), (4, 6, 11)))
    d = D(im); rnd = random.Random(7)
    # distant skyline with lit windows
    x = 0
    while x < W:
        bw = rnd.randint(14, 34); bh = rnd.randint(18, 72)
        d.rectangle(B(x, 120 - bh, x + bw, 120), fill=A((12, 18, 30)))
        for _ in range(max(1, bw * bh // 60)):
            wx = rnd.randint(x + 2, x + bw - 3); wy = rnd.randint(122 - bh, 117)
            wc = mix((12, 18, 30), rnd.choice([CYAN, MAG, AMBER]), 0.35)
            d.rectangle([wx * SS, wy * SS, wx * SS + SS, wy * SS + SS], fill=A(wc))
        x += bw + rnd.randint(3, 9)
    d.line(B(0, 120, W, 120), fill=A(CYAN, 20), width=SS)
    # perspective grid floor
    for bx in range(-160, 641, 40):
        sx = 240 + (bx - 240) * 0.5
        d.line(B(sx, 250, bx, 360), fill=A(CYAN, 22), width=SS)
    for y in (252, 257, 264, 273, 284, 297, 312, 329, 348):
        d.line(B(0, y, W, y), fill=A(CYAN, 15), width=SS)
    neon(im, [(0, 250), (W, 250)], MAG, 1.0, 3.0, 70, core=False)
    # ambient light pools
    glow(im, lambda dd: dd.ellipse(B(250, 40, 486, 260), fill=255), CYAN, 26, 52)
    glow(im, lambda dd: dd.ellipse(B(-20, 20, 180, 230), fill=255), MAG, 26, 40)
    # header strip
    panel(im, (0, 0, 480, 32), 0, (36, 46, 60), (15, 21, 31), seed=3)
    rivet(im, 7, 16, 2.4); rivet(im, 473, 16, 2.4)
    hazard(im, (300, 7, 326, 25))
    neon(im, [(0, 32), (480, 32)], CYAN, 1.2, 3, 200)
    # left chassis: robot bay + chest speakers
    panel(im, (10, 40, 142, 246), 10, (42, 54, 70), (17, 23, 33), seed=11)
    for sx, sy in [(18, 48), (134, 48), (18, 238), (134, 238)]:
        screw(im, sx, sy, 2.8)
    d = D(im)
    d.rounded_rectangle(B(18, 48, 134, 152), 8 * SS, fill=A((9, 13, 21)),
                        outline=A(CYAN, 45), width=SS)
    d.rounded_rectangle(B(18, 156, 134, 178), 4 * SS, fill=A((8, 12, 19)),
                        outline=A((40, 52, 66)), width=SS)
    cone(im, 46, 208, 23, CYAN)
    cone(im, 106, 208, 23, MAG)
    for k in range(5):
        yy = 196 + k * 6
        d.rounded_rectangle(B(70, yy, 82, yy + 3), 1.5 * SS, fill=A((6, 9, 14)))
        d.line(B(71, yy + 3, 81, yy + 3), fill=A((90, 106, 124), 70), width=max(1, int(0.6 * SS)))
    neon(im, [(20, 242), (132, 242)], MAG, 0.9, 2.2, 120, core=False)
    # spectrum housing
    panel(im, (144, 86, 240, 252), 8, (30, 40, 54), (13, 19, 29), seed=21)
    for sx, sy in [(150, 246), (234, 246)]:
        rivet(im, sx, sy, 1.8)
    d = D(im)
    for xx in (150, 180, 210):
        d.rounded_rectangle(B(xx, 108, xx + 24, 232), 4 * SS, fill=A((5, 8, 13)),
                            outline=A((30, 40, 54)), width=SS)
        d.line(B(xx + 2, 109.5, xx + 22, 109.5), fill=A((0, 0, 0), 160), width=SS)
    # turntable plinth
    panel(im, (262, 52, 474, 248), 12, (48, 60, 76), (19, 25, 37), seed=31)
    for sx, sy in [(272, 62), (464, 62), (272, 238), (464, 238)]:
        screw(im, sx, sy, 3.0)
    d = D(im)
    d.ellipse(B(274, 56, 462, 244), fill=A((8, 11, 17)))
    d.ellipse(B(274, 56, 462, 244), outline=A((74, 90, 108)), width=int(1.6 * SS))
    d.ellipse(B(277, 59, 459, 241), outline=A((10, 14, 20)), width=SS)
    glow(im, lambda dd: dd.ellipse(B(278, 60, 458, 240), outline=255, width=int(1.6 * SS)),
         CYAN, 3.5, 110)
    d.ellipse(B(278, 60, 458, 240), outline=A(CYAN, 90), width=max(1, int(0.8 * SS)))
    hazard(im, (280, 56, 308, 64))
    button(im, (312, 56, 324, 64), CYAN)
    button(im, (328, 56, 340, 64), MAG)
    neon(im, [(264, 60), (264, 240)], MAG, 1.0, 2.5, 130, core=False)
    neon(im, [(472, 60), (472, 240)], CYAN, 1.0, 2.5, 130, core=False)
    # HUD corner brackets
    d = D(im)
    for cx, cy, dx, dy in [(6, 40, 1, 1), (474, 40, -1, 1), (6, 354, 1, -1), (474, 354, -1, -1)]:
        d.line(B(cx, cy, cx + 10 * dx, cy), fill=A(CYAN, 120), width=SS)
        d.line(B(cx, cy, cx, cy + 10 * dy), fill=A(CYAN, 120), width=SS)
    # bottom tick ruler
    for xx in range(16, 465, 12):
        ln = 5 if (xx - 16) % 60 == 0 else 3
        d.line(B(xx, 356, xx, 356 - ln), fill=A(CYAN, 60), width=max(1, int(0.7 * SS)))
    # soft diagonal glass sheen
    flush(im)
    sh = new(W, H); sd = D(sh)
    sd.polygon([(0, 0), (150 * SS, 0), (40 * SS, H * SS), (0, H * SS)], fill=A(WHITE, 7))
    flush(sh)
    sh = sh.filter(ImageFilter.GaussianBlur(10 * SS))
    im.alpha_composite(sh)
    # vignette
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse([W * SS * .10, H * SS * .05, W * SS * .90, H * SS * .95], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(24 * SS))
    dk = Image.new("RGBA", im.size, (0, 0, 0, 255))
    dk.putalpha(m.point(lambda v: (255 - v) * 40 // 100))
    im.alpha_composite(dk)
    # fine speckle
    for _ in range(1400):
        xx = rnd.randint(0, W * SS - 1); yy = rnd.randint(0, H * SS - 1)
        d.point((xx, yy), fill=A(WHITE if rnd.random() < 0.5 else (0, 0, 0), rnd.randint(3, 9)))
    save(im, W, H, "bg.png")

# ------------------------------------------------------------- robot
MOUTHS = [[4, 8, 12, 7, 4], [9, 5, 7, 12, 8], [3, 10, 6, 8, 11], [7, 12, 5, 9, 6]]

def robot_frame(im, dy, blink, mi, ant_a):
    d = D(im); s = SS
    d.rounded_rectangle(B(20, 100, 92, 116), 8 * s, fill=A((26, 34, 46)))
    d.rounded_rectangle(B(20, 100, 92, 116), 8 * s, outline=A((70, 84, 100), 160), width=s)
    d.rectangle(B(48, 86 + dy, 64, 104), fill=A((40, 50, 64)))
    for yy in (93, 97, 101):
        d.line(B(48, yy + dy, 64, yy + dy), fill=A((16, 22, 30)), width=s)
    d.ellipse(B(34, 96, 78, 106), fill=A((0, 0, 0), 90))
    y0, y1 = 18 + dy, 88 + dy
    panel(im, (22, y0, 90, y1), 11, (98, 114, 134), (36, 46, 60), seed=5)
    d = D(im)
    d.line(B(56, y0 + 3, 56, y1 - 3), fill=A((0, 0, 0), 40), width=s)
    for rx, ry in [(27, y0 + 5), (85, y0 + 5), (27, y1 - 5), (85, y1 - 5)]:
        rivet(im, rx, ry, 2.0)
    # headphone band + pad
    d.arc(B(14, y0 - 12, 98, y0 + 34), 180, 360, fill=A((18, 24, 32)), width=int(6 * s))
    d.arc(B(16, y0 - 10, 96, y0 + 32), 180, 360, fill=A((110, 128, 148), 160), width=int(1.6 * s))
    d.rounded_rectangle(B(48, y0 - 14, 64, y0 - 8), 3 * s, fill=A((24, 32, 42)),
                        outline=A((90, 106, 124), 150), width=s)
    # antenna
    d.line(B(80, y0 + 2, 88, 4), fill=A((120, 138, 158)), width=int(1.6 * s))
    glow(im, lambda dd: dd.ellipse(B(85, 1, 91, 7), fill=255), AMBER, 2.2, ant_a)
    d.ellipse(B(86, 2, 90, 6), fill=A(AMBER, ant_a))
    d.ellipse(B(86.6, 2.6, 88.4, 4.4), fill=A(WHITE, ant_a))
    # ear cups (cyan left, magenta right)
    for cx, ring in [(17, CYAN), (95, MAG)]:
        cy = 54 + dy
        d.ellipse(B(cx - 13, cy - 13, cx + 13, cy + 13), fill=A((16, 22, 30)),
                  outline=A((70, 84, 100)), width=s)
        d.ellipse(B(cx - 9, cy - 9, cx + 9, cy + 9), fill=A((30, 40, 52)))
        glow(im, lambda dd, cx=cx, cy=cy: dd.ellipse(B(cx - 7, cy - 7, cx + 7, cy + 7),
             outline=255, width=int(1.6 * s)), ring, 2.0, 200)
        d.ellipse(B(cx - 7, cy - 7, cx + 7, cy + 7), outline=A(ring, 220), width=int(1.4 * s))
        d.ellipse(B(cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5), fill=A(mix(ring, WHITE, 0.5)))
    # face screen
    d.rounded_rectangle(B(30, y0 + 12, 82, y0 + 56), 7 * s, fill=A((5, 9, 15)),
                        outline=A(CYAN, 70), width=s)
    d.polygon([(34 * s, (y0 + 14) * s), (46 * s, (y0 + 14) * s),
               (36 * s, (y0 + 54) * s), (30 * s, (y0 + 54) * s)], fill=A(WHITE, 10))
    # eyes
    eh = 3 if blink else 12
    for ex in (43, 67):
        ey = 44 + dy
        glow(im, lambda dd, ex=ex, ey=ey: dd.rounded_rectangle(
             B(ex - 4, ey - eh / 2, ex + 4, ey + eh / 2), 2 * s, fill=255), CYAN, 2.4, 230)
        d.rounded_rectangle(B(ex - 4, ey - eh / 2, ex + 4, ey + eh / 2), 2 * s, fill=A(CYAN))
        if not blink:
            d.rounded_rectangle(B(ex - 2, ey - 4, ex + 2, ey - 1), 1.5 * s, fill=A(WHITE, 220))
    # mouth equalizer
    hs = MOUTHS[mi]
    for k, hh in enumerate(hs):
        xx = 38 + k * 8
        col = mix(CYAN, MAG, k / 4.0)
        glow(im, lambda dd, xx=xx, hh=hh: dd.rectangle(B(xx, 70 + dy - hh, xx + 5, 70 + dy),
             fill=255), col, 1.6, 140)
        d.rounded_rectangle(B(xx, 70 + dy - hh, xx + 5, 70 + dy), 1.5 * s, fill=A(col))
    # chin vents + cheek LEDs
    for yy in (76, 79, 82):
        d.line(B(40, yy + dy, 72, yy + dy), fill=A((0, 0, 0), 110), width=s)
    d.ellipse(B(33, 58 + dy, 36, 61 + dy), fill=A(MAG if mi % 2 else AMBER))
    d.ellipse(B(76, 58 + dy, 79, 61 + dy), fill=A(AMBER if mi % 2 else MAG))

def make_robot():
    sheet = new(448, 112)
    dys = [0, -2, -4, -2]
    for i in range(4):
        fr = new(112, 112)
        robot_frame(fr, dys[i], i == 2, i, [255, 190, 130, 190][i])
        flush(fr)
        sheet.alpha_composite(fr, (i * 112 * SS, 0))
    save(sheet, 448, 112, "robot_dj.png")
    idle = new(112, 112)
    robot_frame(idle, 0, False, 0, 255)
    save(idle, 112, 112, "robot_idle.png")

# -------------------------------------------------------------- gear
def gear_poly(cx, cy, r_out, r_root, teeth, rot):
    pts = []; pitch = 360.0 / teeth
    for i in range(teeth):
        a = rot + i * pitch
        for rr, off in [(r_root, 0), (r_root, .30), (r_out, .40), (r_out, .62), (r_root, .72)]:
            rad = math.radians(a + off * pitch)
            pts.append((cx + math.cos(rad) * rr, cy + math.sin(rad) * rr))
    return pts

def draw_gear(im, rot):
    cx = cy = 28 * SS
    pts = gear_poly(cx, cy, 26 * SS, 20.5 * SS, 12, rot)
    d = D(im)
    d.polygon([(x + SS * .8, y + SS * .8) for x, y in pts], fill=A((8, 11, 16)))
    d.polygon(pts, fill=A((66, 80, 98)))
    d.line(pts + [pts[0]], fill=A((150, 170, 190), 150), width=SS)
    d.ellipse(B(9, 9, 47, 47), fill=A((44, 56, 72)), outline=A((20, 26, 36)), width=SS)
    glow(im, lambda dd: dd.ellipse(B(11.5, 11.5, 44.5, 44.5), outline=255,
         width=int(1.2 * SS)), CYAN, 1.6, 120)
    d.ellipse(B(11.5, 11.5, 44.5, 44.5), outline=A(CYAN, 150), width=max(1, int(SS * .8)))
    for k in range(4):
        a = math.radians(rot + 45 + k * 90)
        hx, hy = cx + math.cos(a) * 12.5 * SS, cy + math.sin(a) * 12.5 * SS
        d.ellipse([hx - 3.4 * SS, hy - 3.4 * SS, hx + 3.4 * SS, hy + 3.4 * SS],
                  fill=A((16, 22, 30)), outline=A((90, 106, 124)), width=max(1, int(SS * .7)))
    d.ellipse(B(21, 21, 35, 35), fill=A((92, 108, 126)), outline=A((24, 30, 40)), width=SS)
    d.ellipse(B(24.8, 24.8, 31.2, 31.2), fill=A((30, 38, 50)))
    d.line(B(25.8, 28, 30.2, 28), fill=A((140, 158, 176)), width=max(1, int(SS * .7)))

def make_gears():
    sheet = new(448, 56)
    for i in range(8):
        fr = new(56, 56)
        draw_gear(fr, i * 15)          # 8 x 15deg = 120deg = 4 tooth pitches: seamless loop
        flush(fr)
        sheet.alpha_composite(fr, (i * 56 * SS, 0))
    save(sheet, 448, 56, "gear.png")
    idle = new(56, 56)
    draw_gear(idle, 0)
    save(idle, 56, 56, "gear_idle.png")

# ------------------------------------------------------------- vinyl
def make_vinyl():
    im = new(176, 176); d = D(im); c = 88 * SS
    d.ellipse(B(0, 0, 176, 176), fill=A((9, 11, 16)))
    flush(im)
    sheen = Image.new("RGBA", im.size, (0, 0, 0, 0)); sd = D(sheen)
    sd.pieslice(B(2, 2, 174, 174), 200, 250, fill=A((190, 210, 230), 26))
    sd.pieslice(B(2, 2, 174, 174), 20, 70, fill=A((190, 210, 230), 20))
    flush(sheen)
    sheen = sheen.filter(ImageFilter.GaussianBlur(5 * SS))
    dm = Image.new("L", im.size, 0)
    ImageDraw.Draw(dm).ellipse(B(1, 1, 175, 175), fill=255)
    sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), dm))
    im.alpha_composite(sheen)
    d = D(im)
    for r in range(66, 85):
        rr = r * SS
        col = A(WHITE, 12) if r % 2 else A((0, 0, 0), 50)
        d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=col, width=1)
    for r in (70, 76, 82):
        rr = r * SS
        d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=A((150, 170, 190), 40), width=SS)
    d.ellipse(B(1, 1, 175, 175), outline=A((70, 86, 104)), width=int(1.6 * SS))
    d.ellipse(B(3, 3, 173, 173), outline=A((16, 20, 28)), width=SS)
    for k in range(72):
        a = math.radians(k * 5)
        x, y = c + math.cos(a) * 84 * SS, c + math.sin(a) * 84 * SS
        d.ellipse([x - .8 * SS, y - .8 * SS, x + .8 * SS, y + .8 * SS], fill=A(CYAN, 120))
    d.ellipse(B(24, 24, 152, 152), outline=A((20, 26, 36)), width=int(3 * SS))
    glow(im, lambda dd: dd.ellipse(B(22.5, 22.5, 153.5, 153.5), outline=255,
         width=int(1.2 * SS)), CYAN, 2.0, 110)
    d.ellipse(B(22.5, 22.5, 153.5, 153.5), outline=A(CYAN, 140), width=max(1, int(.8 * SS)))
    save(im, 176, 176, "vinyl.png")

# ----------------------------------------------------------- tonearm
def make_tonearm():
    im = new(84, 140); d = D(im)
    px, py = 62 * SS, 20 * SS
    d.line([px, py, 76 * SS, 8 * SS], fill=A((26, 33, 44)), width=int(7 * SS))
    d.ellipse(B(72, 3, 81, 12), fill=A((52, 64, 80)), outline=A((18, 24, 32)), width=SS)
    d.ellipse(B(73.5, 4.5, 77, 8), fill=A((120, 138, 156), 160))
    hx, hy = 24 * SS, 102 * SS
    d.line([px, py, hx, hy], fill=A((30, 38, 50)), width=int(4.6 * SS))
    d.line([px - 1.2 * SS, py - 1.2 * SS, hx - 1.2 * SS, hy - 1.2 * SS],
           fill=A((150, 170, 190), 200), width=int(1.2 * SS))
    ux, uy = hx - px, hy - py
    L = math.hypot(ux, uy); ux /= L; uy /= L
    pxx, pyy = -uy, ux
    cxh, cyh = hx + ux * 8 * SS, hy + uy * 8 * SS
    q = [(cxh + ux * 10 * SS + pxx * 5 * SS, cyh + uy * 10 * SS + pyy * 5 * SS),
         (cxh + ux * 10 * SS - pxx * 5 * SS, cyh + uy * 10 * SS - pyy * 5 * SS),
         (cxh - ux * 6 * SS - pxx * 5 * SS, cyh - uy * 6 * SS - pyy * 5 * SS),
         (cxh - ux * 6 * SS + pxx * 5 * SS, cyh - uy * 6 * SS + pyy * 5 * SS)]
    d.polygon(q, fill=A((22, 28, 38)), outline=A((110, 128, 148)))
    tx, ty = cxh + ux * 8 * SS, cyh + uy * 8 * SS
    glow(im, lambda dd: dd.ellipse([tx - 2 * SS, ty - 2 * SS, tx + 2 * SS, ty + 2 * SS],
         fill=255), MAG, 2.2, 220)
    d.ellipse([tx - 1.4 * SS, ty - 1.4 * SS, tx + 1.4 * SS, ty + 1.4 * SS], fill=A(MAG))
    d.line([tx, ty, tx + ux * 5 * SS, ty + uy * 5 * SS], fill=A((200, 220, 240)),
           width=max(1, int(.8 * SS)))
    d.ellipse(B(49, 7, 75, 33), fill=A((16, 22, 30)), outline=A((70, 86, 104)), width=SS)
    d.ellipse(B(53, 11, 71, 29), fill=A((44, 56, 70)))
    glow(im, lambda dd: dd.ellipse(B(53, 11, 71, 29), outline=255, width=int(1.2 * SS)),
         CYAN, 1.8, 120)
    d.ellipse(B(53, 11, 71, 29), outline=A(CYAN, 130), width=max(1, int(.8 * SS)))
    screw(im, 62, 20, 3.4)
    save(im, 84, 140, "tonearm.png")

def make_spindle():
    im = new(12, 12); d = D(im)
    d.ellipse(B(.5, .5, 11.5, 11.5), fill=A((26, 33, 44)), outline=A((90, 106, 124)), width=SS)
    d.ellipse(B(2.5, 2.5, 9.5, 9.5), fill=A((120, 138, 156)))
    d.ellipse(B(3.2, 2.6, 6.4, 5.6), fill=A((215, 232, 246)))
    d.ellipse(B(5, 5, 7, 7), fill=A((30, 40, 52)))
    save(im, 12, 12, "spindle.png")

def make_no_cover():
    im = new(128, 128); d = D(im)
    d.ellipse(B(0, 0, 128, 128), fill=A((10, 13, 20)))
    d.ellipse(B(1, 1, 127, 127), outline=A((60, 74, 90)), width=int(1.4 * SS))
    glow(im, lambda dd: dd.ellipse(B(8, 8, 120, 120), outline=255, width=int(1.6 * SS)),
         CYAN, 2.5, 110)
    for k in range(18):
        a0 = k * 20 + 4
        d.arc(B(8, 8, 120, 120), a0, a0 + 12, fill=A(CYAN, 200), width=int(1.6 * SS))
    d.arc(B(3, 3, 125, 125), 300, 340, fill=A(MAG, 180), width=int(1.2 * SS))
    d.arc(B(3, 3, 125, 125), 120, 160, fill=A(MAG, 180), width=int(1.2 * SS))
    d.line(B(64, 36, 72, 27), fill=A((150, 170, 190)), width=int(1.4 * SS))
    glow(im, lambda dd: dd.ellipse(B(70.5, 23.5, 75.5, 28.5), fill=255), AMBER, 2.0, 220)
    d.ellipse(B(71.5, 24.5, 74.5, 27.5), fill=A(AMBER))
    d.rounded_rectangle(B(42, 36, 86, 72), 8 * SS, fill=A((30, 40, 54)),
                        outline=A((110, 128, 148)), width=SS)
    d.rounded_rectangle(B(47, 42, 81, 64), 5 * SS, fill=A((6, 10, 16)))
    for ex in (53, 69):
        glow(im, lambda dd, ex=ex: dd.rounded_rectangle(B(ex, 47, ex + 6, 57), 2 * SS,
             fill=255), CYAN, 2.0, 200)
        d.rounded_rectangle(B(ex, 47, ex + 6, 57), 2 * SS, fill=A(CYAN))
    for k in range(4):
        d.rectangle(B(52 + k * 7, 58, 56 + k * 7, 62), fill=A(MAG if k % 2 else CYAN))
    for k in range(3):
        d.rectangle(B(46 + k * 14, 84, 54 + k * 14, 86), fill=A(MAG, 160))
    save(im, 128, 128, "no_cover.png")

# -------------------------------------------------------- LED strips
def led_seg_box(i):
    y = 119 - (i * 10 + 8)
    return (2, y, 18, y + 8)

def make_leds():
    im = new(20, 120); d = D(im)
    for i in range(12):
        d.rounded_rectangle(B(*led_seg_box(i)), 2 * SS, fill=A((10, 15, 22)),
                            outline=A((36, 48, 62)), width=max(1, int(.8 * SS)))
    save(im, 20, 120, "led_track.png")
    for name, base in [("led_bass.png", CYAN), ("led_mid.png", MAG), ("led_high.png", AMBER)]:
        im = new(20, 120); d = D(im)
        for i in range(12):
            t = i / 11.0
            col = mix(base, (255, 255, 255), max(0.0, t - 0.55) / 0.45 * 0.8)
            box = led_seg_box(i)
            glow(im, lambda dd, box=box: dd.rounded_rectangle(B(*box), 2 * SS, fill=255),
                 col, 1.6, 150)
            d.rounded_rectangle(B(*box), 2 * SS, fill=A(col))
            flush(im)
            x0, y0, x1, y1 = B(*box)
            d.line([x0 + 2 * SS, y0 + SS, x1 - 2 * SS, y0 + SS],
                   fill=A(WHITE, 120), width=max(1, int(.7 * SS)))
        save(im, 20, 120, name)

# ------------------------------------------------------------- rails
def make_rails():
    im = new(448, 10)
    im.paste(vgrad(448 * SS, 10 * SS, (18, 26, 38), (7, 11, 18)), (0, 0),
             rmask(448 * SS, 10 * SS, 5 * SS))
    d = D(im)
    d.rounded_rectangle(B(0, 0, 447, 9), 5 * SS, outline=A((44, 58, 74)), width=SS)
    d.line(B(6, 1.2, 442, 1.2), fill=A((0, 0, 0), 140), width=SS)
    for x in range(28, 448, 28):
        d.line(B(x, 3, x, 7), fill=A((120, 150, 170), 50), width=max(1, int(.7 * SS)))
    save(im, 448, 10, "rail_track.png")
    im = new(448, 10)
    im.paste(hgrad(448 * SS, 10 * SS, CYAN, MAG), (0, 0), rmask(448 * SS, 10 * SS, 5 * SS))
    glow(im, lambda dd: dd.rectangle(B(0, 0, 224, 10), fill=255), CYAN, 2.0, 120)
    glow(im, lambda dd: dd.rectangle(B(224, 0, 448, 10), fill=255), MAG, 2.0, 120)
    d = D(im)
    d.line(B(6, 4.2, 442, 4.2), fill=A(WHITE, 170), width=int(1.4 * SS))
    d.rounded_rectangle(B(0, 0, 447, 9), 5 * SS, outline=A(WHITE, 60), width=max(1, int(.7 * SS)))
    save(im, 448, 10, "rail_fill.png")

def make_scanlines():
    im = Image.new("RGBA", (4, 360), (0, 0, 0, 0))   # hard pixel rows by design, no SS
    d = D(im)
    for y in range(0, 360, 3):
        d.line([(0, y), (3, y)], fill=(0, 0, 0, 42))
    flush(im)
    global AREA, COUNT
    im.save(os.path.join(OUT, "scanlines.png"))
    AREA += 4 * 360; COUNT += 1
    print("  %-16s %3d x %3d" % ("scanlines.png", 4, 360))

def main():
    print("NEON DECK // MECHA-DJ -- rendering PNGs into", OUT)
    make_bg()
    make_robot()
    make_gears()
    make_vinyl()
    make_tonearm()
    make_spindle()
    make_no_cover()
    make_leds()
    make_rails()
    make_scanlines()
    print("  %d pictures, %d px total (texture budget ~700000)" % (COUNT, AREA))

if __name__ == "__main__":
    main()