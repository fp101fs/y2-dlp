#!/usr/bin/env python3
# =====================================================================
#  NEO-TOKYO JUKEBOX  --  artwork generator for the Reborn skin
#  "neotokyo" (Y2Reborn/skins/neotokyo).
#
#  One small room in a rain-soaked Neo-Tokyo: a mechanical jukebox with
#  gears, cam and piston behind glass, a crate of records, a robotic arm
#  that carries a record to the turntable in the foreground, neon signs
#  and a wet floor.  Every picture is rendered from ONE pinhole camera
#  that matches Reborn's `"tilt"` on the album art exactly:
#
#      screen = (cx + f*X/d, cy + f*(Y*cos T - Z*sin T)/d)
#      d      = D - Y*sin T - Z*cos T,      f = D = 5 * art size
#
#  (X right, Y toward the viewer, Z up; the record's top surface is the
#  plane Z = 0 through the art's centre).  So the spinning cover, the
#  vinyl around it, the platter, the arm and the room line up.
#
#  Pillow + NumPy + the standard library.  Supersampled 3x, LANCZOS down.
#  Output: images/ of the skin (or the folder given as argument 1).
#  Kanji/katakana signs use a system CJK font when one is found (macOS
#  Hiragino, Noto CJK, Droid); without one the signs are drawn as bars.
# =====================================================================
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "..", "..", "skins", "neotokyo", "images")
os.makedirs(OUT, exist_ok=True)
random.seed(7)
RNG = np.random.default_rng(7)

SS = 3                       # supersampling
W, H = 480, 360

# ---------------------------------------------------------------- camera
ART_X, ART_Y, ART = 88, 200, 124          # the "art" element's box (skin.json)
CX, CY = ART_X + ART / 2, ART_Y + ART / 2  # 150, 262
TILT = math.radians(60)
ST, CT = math.sin(TILT), math.cos(TILT)
DIST = 5 * ART                             # Reborn: camera five widths away
REC_R = 92                                 # record radius (world px)
LABEL_R = ART / 2                          # the cover's radius: 62
CORNER_R = LABEL_R * math.sqrt(2) + 1.5    # Reborn's square corners reach here

BG = (9, 9, 13)                            # palette bg = vinyl black
CYAN = np.array([0.0, 0.90, 1.0])
MAG = np.array([1.0, 0.17, 0.84])
AMBER = np.array([1.0, 0.70, 0.0])
VIOLET = np.array([0.45, 0.25, 1.0])
WHITE = np.array([1.0, 1.0, 1.0])

CAM = np.array([0.0, DIST * ST, DIST * CT])     # camera position in the world


def proj(p):
    """World point -> screen point (final pixels)."""
    x, y, z = p
    d = DIST - y * ST - z * CT
    return (CX + DIST * x / d, CY + DIST * (y * CT - z * ST) / d)


def depth(p):
    x, y, z = p
    return DIST - y * ST - z * CT


# ---------------------------------------------------------------- canvas
class Canvas:
    """Premultiplied RGBA float canvas at SS resolution; (ox, oy) is the
    screen position of its top-left corner so sprites share the camera."""

    def __init__(self, w, h, ox=0.0, oy=0.0, opaque=None):
        self.w, self.h, self.ox, self.oy = w, h, ox, oy
        self.W, self.H = int(round(w * SS)), int(round(h * SS))
        self.c = np.zeros((self.H, self.W, 3), np.float32)
        self.a = np.zeros((self.H, self.W), np.float32)
        if opaque is not None:
            self.c[:] = np.array(opaque, np.float32)
            self.a[:] = 1.0

    # screen px -> canvas px
    def xy(self, p):
        return ((p[0] - self.ox) * SS, (p[1] - self.oy) * SS)

    def mask(self):
        return Image.new("L", (self.W, self.H), 0)

    def poly_mask(self, pts, m=None, value=255):
        m = m or self.mask()
        ImageDraw.Draw(m).polygon([self.xy(p) for p in pts], fill=value)
        return m

    def paint(self, m, color, alpha=1.0):
        """Normal blend: `m` an L image / float array, colour 0..1 rgb or
        an (H, W, 3) array."""
        a = (np.asarray(m, np.float32) / 255.0 if isinstance(m, Image.Image) else m) * alpha
        col = np.asarray(color, np.float32)
        a3 = a[..., None]
        self.c = self.c * (1 - a3) + col * a3
        self.a = self.a * (1 - a) + a

    def add(self, m, color, k=1.0):
        """Additive light (glow, bloom)."""
        a = (np.asarray(m, np.float32) / 255.0 if isinstance(m, Image.Image) else m) * k
        self.c = self.c + np.asarray(color, np.float32) * a[..., None]
        self.a = np.clip(self.a + a * 0.9, 0, 1)

    def multiply(self, m, k):
        a = (np.asarray(m, np.float32) / 255.0 if isinstance(m, Image.Image) else m)
        f = 1 - a * k
        self.c *= f[..., None]

    def image(self):
        a = np.clip(self.a, 0, 1)
        c = np.clip(self.c, 0, None)
        # soft highlight rolloff instead of a hard clip
        c = 1 - np.exp(-c * 1.15) if False else np.clip(c, 0, 1)
        rgba = np.dstack([c, a])
        big = Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")
        # premultiplied resize, then un-premultiply
        small = big.resize((self.w, self.h), Image.LANCZOS)
        arr = np.asarray(small).astype(np.float32)
        al = arr[..., 3:4] / 255.0
        rgb = np.where(al > 0.002, arr[..., :3] / np.maximum(al, 1e-3), 0)
        out = np.dstack([np.clip(rgb, 0, 255), arr[..., 3]]).astype(np.uint8)
        return Image.fromarray(out, "RGBA")


def blur(m, r):
    return m.filter(ImageFilter.GaussianBlur(float(r) * SS))


def lin_grad(cv, p0, p1, c0, c1):
    """(H, W, 3) linear gradient from screen point p0 (c0) to p1 (c1)."""
    ys, xs = np.mgrid[0:cv.H, 0:cv.W].astype(np.float32)
    x0, y0 = cv.xy(p0)
    x1, y1 = cv.xy(p1)
    dx, dy = x1 - x0, y1 - y0
    t = ((xs - x0) * dx + (ys - y0) * dy) / max(dx * dx + dy * dy, 1e-6)
    t = np.clip(t, 0, 1)[..., None]
    return np.asarray(c0, np.float32) * (1 - t) + np.asarray(c1, np.float32) * t


def noise(cv, scale=1.0, amount=0.04, blur_r=0.0):
    n = RNG.normal(0, 1, (cv.H, cv.W)).astype(np.float32)
    if blur_r:
        im = Image.fromarray(np.clip(n * 40 + 128, 0, 255).astype(np.uint8))
        n = (np.asarray(blur(im, blur_r), np.float32) - 128) / 40
    return n * amount * scale


def save(cv, name, sheet=None):
    im = cv.image() if isinstance(cv, Canvas) else cv
    im.save(os.path.join(OUT, name), optimize=True)
    w, h = im.size
    assert w <= 480 and h <= 360, name
    PICTURES.append((name, w, h, sheet))


PICTURES = []

# ---------------------------------------------------------------- 3d helpers
L_KEY = np.array([-0.35, 0.45, 0.82]); L_KEY /= np.linalg.norm(L_KEY)


def shade(n, base, rim=True):
    """Lambert from a cool key light plus magenta (right) / cyan (left)
    rim lights."""
    n = np.asarray(n, float); n = n / np.linalg.norm(n)
    k = max(0.0, n @ L_KEY)
    col = np.asarray(base) * (0.28 + 0.72 * k)
    if rim:
        col = col + MAG * 0.22 * max(0.0, n @ np.array([0.9, 0.1, 0.2]))
        col = col + CYAN * 0.16 * max(0.0, n @ np.array([-0.9, 0.2, 0.25]))
    return np.clip(col, 0, 1.4)


def visible(n, p):
    return np.dot(n, CAM - np.asarray(p)) > 0


def face(cv, pts3, base, alpha=1.0, rim=True, n=None):
    pts3 = [np.asarray(p, float) for p in pts3]
    if n is None:
        n = np.cross(pts3[1] - pts3[0], pts3[2] - pts3[0])
    if not visible(n, sum(pts3) / len(pts3)):
        return None
    m = cv.poly_mask([proj(p) for p in pts3])
    cv.paint(m, shade(n, base, rim), alpha)
    return m


def box(cv, x0, x1, y0, y1, z0, z1, base, top=None, front=None):
    v = lambda x, y, z: (x, y, z)
    faces = [
        ([v(x0, y0, z1), v(x1, y0, z1), v(x1, y1, z1), v(x0, y1, z1)], (0, 0, 1), top),
        ([v(x0, y1, z1), v(x1, y1, z1), v(x1, y1, z0), v(x0, y1, z0)], (0, 1, 0), front),
        ([v(x1, y1, z1), v(x1, y0, z1), v(x1, y0, z0), v(x1, y1, z0)], (1, 0, 0), None),
        ([v(x0, y0, z1), v(x0, y1, z1), v(x0, y1, z0), v(x0, y0, z0)], (-1, 0, 0), None),
    ]
    out = {}
    for pts, n, col in faces:
        out[n] = face(cv, pts, col if col is not None else base, n=np.array(n, float))
    return out


def ring3(c, u, v, r, n=128):
    c, u, v = (np.asarray(a, float) for a in (c, u, v))
    return [c + r * (math.cos(t) * u + math.sin(t) * v)
            for t in np.linspace(0, 2 * math.pi, n, endpoint=False)]


def disc_mask(cv, c, u, v, r, n=160, m=None):
    return cv.poly_mask([proj(p) for p in ring3(c, u, v, r, n)], m)


def flat_ring_mask(cv, r0, r1, z=0.0, c=(0, 0)):
    m = disc_mask(cv, (c[0], c[1], z), (1, 0, 0), (0, 1, 0), r1)
    if r0 > 0:
        ImageDraw.Draw(m).polygon(
            [cv.xy(proj(p)) for p in ring3((c[0], c[1], z), (1, 0, 0), (0, 1, 0), r0, 160)], fill=0)
    return m


def line3(cv, a, b, width, m=None):
    m = m or cv.mask()
    ImageDraw.Draw(m).line([cv.xy(proj(a)), cv.xy(proj(b))], fill=255, width=max(1, int(width * SS)))
    return m


def capsule(cv, a, b, r_world, base, glow=None):
    """A rounded metal limb from world a to b: dark body, specular ridge,
    coloured rim light; widths in perspective."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    pa, pb = proj(a), proj(b)
    ra = r_world * DIST / depth(a)
    rb = r_world * DIST / depth(b)
    dx, dy = pb[0] - pa[0], pb[1] - pa[1]
    L = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / L, dx / L
    body = [(pa[0] + nx * ra, pa[1] + ny * ra), (pb[0] + nx * rb, pb[1] + ny * rb),
            (pb[0] - nx * rb, pb[1] - ny * rb), (pa[0] - nx * ra, pa[1] - ny * ra)]
    m = cv.poly_mask(body)
    d = ImageDraw.Draw(m)
    for (p, r) in ((pa, ra), (pb, rb)):
        x, y = cv.xy(p)
        d.ellipse([x - r * SS, y - r * SS, x + r * SS, y + r * SS], fill=255)
    cv.paint(m, base)
    # shading across the limb: lighter toward the key light (upper left)
    for k, (off, col, w) in enumerate(((0.45, (0.62, 0.66, 0.74), 0.35),
                                       (-0.7, MAG * 0.9, 0.18),
                                       (0.78, CYAN * 0.9, 0.14))):
        s = [(pa[0] + nx * ra * off, pa[1] + ny * ra * off),
             (pb[0] + nx * rb * off, pb[1] + ny * rb * off)]
        lm = cv.mask()
        ImageDraw.Draw(lm).line([cv.xy(s[0]), cv.xy(s[1])], fill=255,
                                width=max(1, int(max(ra, rb) * w * SS)))
        lm = Image.fromarray(np.minimum(np.asarray(blur(lm, 0.5)), np.asarray(m)))
        cv.paint(lm, col, 0.85 if k == 0 else 0.9)
    if glow is not None:
        cv.add(blur(m, 3), glow, 0.08)
    return m


def joint(cv, p, r_world, base, ring=None):
    p = np.asarray(p, float)
    r = r_world * DIST / depth(p)
    x, y = proj(p)
    m = cv.mask()
    X, Y = cv.xy((x, y))
    ImageDraw.Draw(m).ellipse([X - r * SS, Y - r * SS, X + r * SS, Y + r * SS], fill=255)
    cv.paint(m, base)
    hm = cv.mask()
    ImageDraw.Draw(hm).ellipse([X - r * 0.75 * SS, Y - r * 0.85 * SS, X + r * 0.1 * SS, Y - r * 0.1 * SS], fill=255)
    cv.paint(blur(hm, r * 0.25), (0.75, 0.8, 0.9), 0.55)
    if ring is not None:
        rm = cv.mask()
        ImageDraw.Draw(rm).ellipse([X - r * 0.55 * SS, Y - r * 0.55 * SS, X + r * 0.55 * SS, Y + r * 0.55 * SS],
                                   outline=255, width=max(1, int(r * 0.18 * SS)))
        cv.paint(rm, ring, 0.95)
        cv.add(blur(rm, 1.5), ring, 0.6)
    return m


# ---------------------------------------------------------------- fonts
def cjk_font(size):
    for path in ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
                 "/System/Library/Fonts/ヒラギノ角ゴシック W5.ttc",
                 "/System/Library/Fonts/Hiragino Sans GB.ttc",
                 "/Library/Fonts/Arial Unicode.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
                 "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, int(size))
            except OSError:
                pass
    return None


def latin_font(size, bold=True):
    for path in ("/System/Library/Fonts/Avenir Next Condensed.ttc",
                 "/System/Library/Fonts/HelveticaNeue.ttc",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, int(size), index=5 if "Condensed" in path and bold else 0)
            except OSError:
                try:
                    return ImageFont.truetype(path, int(size))
                except OSError:
                    pass
    return ImageFont.load_default()


def text_mask(cv, text, xy, size, vertical=False, latin=False, spacing=1.0):
    """Mask of neon letters at screen xy (top-left), size in screen px."""
    m = cv.mask()
    d = ImageDraw.Draw(m)
    f = latin_font(size * SS) if latin else cjk_font(size * SS)
    x, y = cv.xy(xy)
    if f is None:          # no CJK font: neon bars standing in for the glyphs
        for i, _ in enumerate(text):
            if vertical:
                d.rectangle([x, y + i * size * SS * 1.1, x + size * SS * 0.9, y + (i * 1.1 + 0.8) * size * SS],
                            outline=255, width=int(SS * 1.5))
            else:
                d.rectangle([x + i * size * SS * 1.1, y, x + (i * 1.1 + 0.8) * size * SS, y + size * SS * 0.9],
                            outline=255, width=int(SS * 1.5))
        return m
    if vertical:
        for i, ch in enumerate(text):
            d.text((x, y + i * size * SS * spacing), ch, font=f, fill=255)
    else:
        if latin:
            for ch in text:
                d.text((x, y), ch, font=f, fill=255)
                x += f.getlength(ch) + size * SS * 0.12 * spacing
        else:
            d.text((x, y), text, font=f, fill=255)
    return m


def neon(cv, m, color, core=0.9, glow=1.0, tube=0.9):
    """A neon tube: hot white-ish core, saturated tube, wide bloom."""
    edge = m.filter(ImageFilter.MaxFilter(3))
    cv.add(blur(edge, 9), color, 0.55 * glow)
    cv.add(blur(edge, 3.2), color, 0.9 * glow)
    cv.paint(blur(m, 0.5), np.clip(color * 0.9 + 0.1, 0, 1), tube)
    thin = m.filter(ImageFilter.MinFilter(3))
    cv.add(blur(thin, 0.4), np.clip(color * 0.35 + 0.65, 0, 1), core)


# =====================================================================
#  WORLD
# =====================================================================
WALL_Y = -330.0
JB = dict(x0=168.0, x1=336.0, y0=-300.0, y1=-238.0, z1=236.0)  # jukebox
STACK = np.array([-128.0, -190.0])    # the record stack (centre X, Y)
STACK_TOP = 104.0
ARM_BASE = np.array([34.0, -168.0, 0.0])
PLINTH = dict(x0=-128.0, x1=132.0, y0=-118.0, y1=122.0, z0=-46.0, z1=-9.0)
PLATTER_R = 101.0


def jb_front(x, z, y=None):
    return (x, JB["y1"] if y is None else y, z)


# ---------------------------------------------------------------- room
def draw_room(cv):
    # back wall: deep violet concrete panels with a vertical light falloff
    wall_bottom = proj((0, WALL_Y, 0))[1]
    g = lin_grad(cv, (0, 0), (0, wall_bottom), (0.035, 0.03, 0.07), (0.07, 0.05, 0.10))
    m = cv.mask()
    ImageDraw.Draw(m).rectangle([0, 0, cv.W, cv.xy((0, wall_bottom))[1] + 2], fill=255)
    cv.paint(m, g)
    # concrete texture
    tex = noise(cv, amount=0.018, blur_r=1.2)
    cv.c += tex[..., None] * np.asarray(m, np.float32)[..., None] / 255
    # wall panels (seams), in perspective on the wall plane
    seams = cv.mask()
    d = ImageDraw.Draw(seams)
    for x in range(-600, 700, 95):
        d.line([cv.xy(proj((x, WALL_Y, 0))), cv.xy(proj((x, WALL_Y, 600)))], fill=110, width=SS)
    for z in (95, 190, 285, 380):
        d.line([cv.xy(proj((-700, WALL_Y, z))), cv.xy(proj((700, WALL_Y, z)))], fill=90, width=SS)
    cv.paint(blur(seams, 0.4), (0.01, 0.01, 0.02), 0.8)
    # vents: horizontal slats high on the left wall
    for i in range(7):
        z = 300 + i * 9
        vm = cv.poly_mask([proj((-260, WALL_Y, z)), proj((-110, WALL_Y, z)),
                           proj((-110, WALL_Y, z + 5)), proj((-260, WALL_Y, z + 5))])
        cv.paint(vm, (0.015, 0.012, 0.025), 0.9)
        hm = cv.poly_mask([proj((-260, WALL_Y, z + 5)), proj((-110, WALL_Y, z + 5)),
                           proj((-110, WALL_Y, z + 6.5)), proj((-260, WALL_Y, z + 6.5))])
        cv.paint(hm, (0.16, 0.13, 0.22), 0.7)
    # pipes and cables along the wall
    for (z, r, col) in ((262, 5.5, (0.16, 0.15, 0.2)), (250, 3.0, (0.12, 0.10, 0.14))):
        capsule(cv, (-420, WALL_Y + 8, z), (150, WALL_Y + 8, z), r, col)
    cab = cv.mask()
    d = ImageDraw.Draw(cab)
    for k, (x0, x1, sag, w) in enumerate(((-300, 60, 70, 2.2), (-200, 175, 55, 1.6),
                                          (340, 520, 60, 2.4), (-80, 175, 38, 1.2))):
        pts = []
        for t in np.linspace(0, 1, 40):
            x = x0 + (x1 - x0) * t
            z = 330 - sag * 4 * t * (1 - t) - k * 10
            pts.append(cv.xy(proj((x, WALL_Y + 12, z))))
        d.line(pts, fill=255, width=int(w * SS))
    cv.paint(cab, (0.02, 0.02, 0.03), 0.95)
    cv.add(blur(cab, 0.6), MAG * 0.25, 0.25)

    # floor: wet dark tiles in perspective with mirror-like streaks
    fm = cv.mask()
    ImageDraw.Draw(fm).rectangle([0, cv.xy((0, wall_bottom))[1], cv.W, cv.H], fill=255)
    g = lin_grad(cv, (0, wall_bottom), (0, 360), (0.05, 0.045, 0.075), (0.025, 0.025, 0.04))
    cv.paint(fm, g)
    tiles = cv.mask()
    d = ImageDraw.Draw(tiles)
    for x in range(-900, 900, 60):
        d.line([cv.xy(proj((x, WALL_Y, 0))), cv.xy(proj((x * 1.0, 300, 0)))], fill=255, width=SS)
    for y in range(int(WALL_Y), 300, 46):
        d.line([cv.xy(proj((-900, y, 0))), cv.xy(proj((900, y, 0)))], fill=255, width=SS)
    tiles = Image.fromarray(np.minimum(np.asarray(tiles), np.asarray(fm)))
    cv.paint(blur(tiles, 0.3), (0.0, 0.0, 0.01), 0.75)
    cv.add(blur(tiles, 1.5), VIOLET * 0.4, 0.05)
    # puddles: brighter specular patches
    for (x, y, r) in ((240, -150, 70), (-60, -210, 55), (330, -60, 80), (-250, -40, 60)):
        pm = disc_mask(cv, (x, y, 0), (1, 0, 0), (0, 1, 0), r, 64)
        pm = Image.fromarray(np.minimum(np.asarray(blur(pm, 6)), np.asarray(fm)))
        cv.add(pm, (0.06, 0.05, 0.12), 0.6)


def reflection(cv, x0, x1, top, bottom, color, k=0.35, blur_r=3.0):
    """A neon light's smeared reflection on the wet floor (screen rect)."""
    m = cv.mask()
    X0, T = cv.xy((x0, top))
    X1, B = cv.xy((x1, bottom))
    d = ImageDraw.Draw(m)
    for i in range(14):
        a = int(255 * (1 - i / 14) ** 1.6)
        y0 = T + (B - T) * i / 14
        y1 = T + (B - T) * (i + 1) / 14
        jitter = (random.random() - 0.5) * (X1 - X0) * 0.15
        d.rectangle([X0 + jitter, y0, X1 + jitter, y1], fill=a)
    m = m.filter(ImageFilter.GaussianBlur((blur_r * SS, )) if False else ImageFilter.BoxBlur(blur_r * SS))
    cv.add(m, color, k)


def draw_signs(cv):
    # vertical katakana sign right of the jukebox: ジュークボックス
    x = 452
    plate = cv.mask()
    ImageDraw.Draw(plate).rounded_rectangle([*cv.xy((x - 6, 24)), *cv.xy((x + 22, 250))], radius=4 * SS, fill=255)
    cv.paint(plate, (0.02, 0.015, 0.03), 0.92)
    rim = cv.mask()
    ImageDraw.Draw(rim).rounded_rectangle([*cv.xy((x - 6, 24)), *cv.xy((x + 22, 250))], radius=4 * SS,
                                          outline=255, width=SS)
    cv.paint(rim, (0.25, 0.2, 0.3), 0.8)
    neon(cv, text_mask(cv, "ジュークボックス", (x - 2, 30), 16, vertical=True, spacing=1.32), MAG, glow=1.1)
    reflection(cv, x - 8, x + 24, 252, 330, MAG, 0.25)
    # kanji sign 音楽 (music) high on the back wall, centre-left
    m = text_mask(cv, "音楽", (182, 96), 24, vertical=False)
    plate = cv.mask()
    ImageDraw.Draw(plate).rounded_rectangle([*cv.xy((176, 92)), *cv.xy((240, 126))], radius=3 * SS, fill=255)
    cv.paint(plate, (0.015, 0.015, 0.03), 0.85)
    neon(cv, m, CYAN, glow=1.0)
    # thin neon frame around it
    fr = cv.mask()
    ImageDraw.Draw(fr).rounded_rectangle([*cv.xy((173, 89)), *cv.xy((243, 129))], radius=5 * SS,
                                         outline=255, width=int(1.2 * SS))
    neon(cv, fr, AMBER, core=0.5, glow=0.6)
    # small horizontal katakana strip: ネオ東京 under the HUD, left wall
    neon(cv, text_mask(cv, "ネオ東京", (14, 96), 15), np.array([1.0, 0.35, 0.2]), glow=0.8)
    # neon tube along the top of the wall
    tube = line3(cv, (-700, WALL_Y + 2, 352), (700, WALL_Y + 2, 352), 2.0)
    neon(cv, tube, VIOLET * 0.9 + CYAN * 0.2, core=0.4, glow=0.6)


def draw_jukebox(cv):
    x0, x1, y0, y1, z1 = JB["x0"], JB["x1"], JB["y0"], JB["y1"], JB["z1"]
    body = (0.10, 0.09, 0.13)
    # plinth and cabinet
    box(cv, x0 - 6, x1 + 6, y0 - 4, y1 + 6, 0, 18, (0.07, 0.065, 0.09))
    box(cv, x0, x1, y0, y1, 18, z1 - 40, body, front=(0.12, 0.11, 0.16))
    # arched crown made of slices
    xm = (x0 + x1) / 2
    R = (x1 - x0) / 2
    crown = []
    for t in np.linspace(0, math.pi, 48):
        crown.append(jb_front(xm - R * math.cos(t), z1 - 40 + 40 * math.sin(t) ** 0.8 + 0))
    cm = cv.poly_mask([proj(p) for p in crown])
    cv.paint(cm, (0.13, 0.12, 0.18))
    top_m = cv.poly_mask([proj(p) for p in crown] + [proj(jb_front(x0, z1 - 40, y0)), proj(jb_front(x1, z1 - 40, y0))][:0])
    # chrome trim: arch outline, side pillars
    trim = cv.mask()
    d = ImageDraw.Draw(trim)
    d.line([cv.xy(proj(p)) for p in crown], fill=255, width=int(2.2 * SS))
    for x in (x0 + 3, x1 - 3):
        d.line([cv.xy(proj(jb_front(x, 18))), cv.xy(proj(jb_front(x, z1 - 40)))], fill=255, width=int(2.4 * SS))
    cv.paint(trim, (0.75, 0.78, 0.86), 0.9)
    cv.add(blur(trim, 1.2), (0.4, 0.45, 0.6), 0.25)
    # crown neon arch (static dim part; full glow comes from lights below)
    inner = [jb_front(xm - (R - 9) * math.cos(t), z1 - 40 + 30 * math.sin(t) ** 0.8) for t in np.linspace(0, math.pi, 48)]
    am = cv.mask()
    ImageDraw.Draw(am).line([cv.xy(proj(p)) for p in inner], fill=255, width=int(2.0 * SS))
    neon(cv, am, MAG, glow=0.9)
    # crown grille: radial chrome slats
    gm = cv.mask()
    d = ImageDraw.Draw(gm)
    for t in np.linspace(0.18, math.pi - 0.18, 11):
        a = jb_front(xm - 6 * math.cos(t), z1 - 38)
        b = jb_front(xm - (R - 14) * math.cos(t), z1 - 40 + 24 * math.sin(t) ** 0.8)
        d.line([cv.xy(proj(a)), cv.xy(proj(b))], fill=255, width=SS)
    cv.paint(gm, (0.45, 0.45, 0.55), 0.7)
    # gear window (the sprite sheet plays over it): dark recess with a
    # backlit amber glow and a bevelled chrome frame
    wx0, wx1, wz0, wz1 = WIN
    win = cv.poly_mask([proj(jb_front(wx0, wz1)), proj(jb_front(wx1, wz1)),
                        proj(jb_front(wx1, wz0)), proj(jb_front(wx0, wz0))])
    cv.paint(win, (0.03, 0.025, 0.035))
    glow_c = cv.mask()
    p = proj(jb_front((wx0 + wx1) / 2, (wz0 + wz1) / 2))
    X, Y = cv.xy(p)
    ImageDraw.Draw(glow_c).ellipse([X - 40 * SS, Y - 30 * SS, X + 40 * SS, Y + 30 * SS], fill=255)
    glow_c = Image.fromarray(np.minimum(np.asarray(blur(glow_c, 14)), np.asarray(win)))
    cv.add(glow_c, AMBER * 0.5, 0.16)
    fr = cv.mask()
    ImageDraw.Draw(fr).polygon([cv.xy(proj(jb_front(*q))) for q in ((wx0, wz1), (wx1, wz1), (wx1, wz0), (wx0, wz0))],
                               outline=255, width=int(2.5 * SS))
    cv.paint(fr, (0.7, 0.72, 0.8), 0.95)
    # side neon tube channels (the level bars light them)
    for x in (x0 + 12, x1 - 12):
        ch = line3(cv, jb_front(x, 40), jb_front(x, 172), 7)
        cv.paint(ch, (0.02, 0.02, 0.03), 0.95)
        rim = line3(cv, jb_front(x - 4, 40), jb_front(x - 4, 172), 1)
        cv.paint(rim, (0.45, 0.45, 0.55), 0.6)
    # speaker grilles below the window: two round speakers
    for sx in (218, 286):
        c = jb_front(sx, 58)
        sm = disc_mask(cv, c, (1, 0, 0), (0, 0, 1), 19, 64)
        cv.paint(sm, (0.05, 0.045, 0.06))
        holes = cv.mask()
        d = ImageDraw.Draw(holes)
        for i in range(-3, 4):
            for j in range(-3, 4):
                if i * i + j * j <= 10:
                    X, Y = cv.xy(proj(jb_front(sx + i * 5, 58 + j * 5)))
                    d.ellipse([X - 1.1 * SS, Y - 1.1 * SS, X + 1.1 * SS, Y + 1.1 * SS], fill=255)
        cv.paint(holes, (0.0, 0.0, 0.0), 0.9)
        rim = cv.mask()
        ImageDraw.Draw(rim).polygon([cv.xy(proj(p)) for p in ring3(c, (1, 0, 0), (0, 0, 1), 19, 64)],
                                    outline=255, width=int(1.6 * SS))
        cv.paint(rim, (0.6, 0.62, 0.7), 0.85)
    # selector buttons and a coin slot
    for i in range(6):
        bm = cv.poly_mask([proj(jb_front(200 + i * 18, 30)), proj(jb_front(212 + i * 18, 30)),
                           proj(jb_front(212 + i * 18, 24)), proj(jb_front(200 + i * 18, 24))])
        col = [AMBER, CYAN, MAG][i % 3]
        cv.paint(bm, col * 0.55)
        cv.add(blur(bm, 1.5), col, 0.35)
    # VU panel (the LED level bars play over it)
    vm = cv.poly_mask([proj(jb_front(240, 84)), proj(jb_front(264, 84)),
                       proj(jb_front(264, 40)), proj(jb_front(240, 40))])
    cv.paint(vm, (0.02, 0.02, 0.025))
    # floor glow from the machine
    p0 = proj((x0 - 10, y1 + 10, 0)); p1 = proj((x1 + 10, y1 + 60, 0))
    reflection(cv, p0[0], p1[0], p0[1] - 2, p1[1] + 40, MAG, 0.18, 5)
    reflection(cv, p0[0] + 20, p1[0] - 20, p0[1], p1[1] + 25, AMBER, 0.12, 4)
    # rivets
    rv = cv.mask()
    d = ImageDraw.Draw(rv)
    for x in (x0 + 6, x1 - 6):
        for z in range(30, int(z1 - 40), 22):
            X, Y = cv.xy(proj(jb_front(x, z)))
            d.ellipse([X - 0.9 * SS, Y - 0.9 * SS, X + 0.9 * SS, Y + 0.9 * SS], fill=255)
    cv.paint(rv, (0.8, 0.8, 0.9), 0.7)
    # pistons beside the window (static housings; rods animate in the sheet)


def draw_stack(cv):
    """The record box: a jukebox magazine of records lying flat in a rack
    of four neon-trimmed posts, the arm takes the top one."""
    cx, cy = STACK
    posts = [(cx - 100, cy - 30), (cx + 100, cy - 30), (cx - 100, cy + 70), (cx + 100, cy + 70)]
    # back posts, then the records bottom-up, then the front posts
    for (x, y) in posts[:2]:
        capsule(cv, (x, y, 0), (x, y, STACK_TOP + 22), 4, (0.2, 0.2, 0.25))
    base = ring3((cx, cy, 8), (1, 0, 0), (0, 1, 0), REC_R + 10, 96)
    cv.paint(cv.poly_mask([proj(p) for p in base]), (0.08, 0.08, 0.1))
    tints = [MAG, CYAN, AMBER, VIOLET, MAG, CYAN, AMBER]
    for i, z in enumerate(np.linspace(18, STACK_TOP, 7)):
        # the edge (thickness) of each record, then its top face
        top = ring3((cx, cy, z), (1, 0, 0), (0, 1, 0), REC_R, 120)
        bot = ring3((cx, cy, z - 3), (1, 0, 0), (0, 1, 0), REC_R, 120)
        cv.paint(cv.poly_mask([proj(p) for p in bot[:61]] + [proj(p) for p in top[:61]][::-1]), (0.02, 0.02, 0.03))
        cv.paint(cv.poly_mask([proj(p) for p in top]), (0.035, 0.035, 0.045))
        rim = cv.mask()
        ImageDraw.Draw(rim).line([cv.xy(proj(p)) for p in top[:61]], fill=255, width=int(1.1 * SS))
        cv.paint(rim, np.clip(tints[i] * 0.6 + 0.2, 0, 1), 0.75)
        cv.add(blur(rim, 1.4), tints[i], 0.18)
        # label
        cv.paint(disc_mask(cv, (cx, cy, z + 0.2), (1, 0, 0), (0, 1, 0), LABEL_R * 0.55, 48),
                 tints[(i + 2) % 7] * 0.45)
    # grooves catching the light on the top record
    for r in np.arange(LABEL_R * 0.6, REC_R - 3, 4):
        cv.paint(flat_ring_mask(cv, r, r + 0.6, STACK_TOP + 0.3, c=(cx, cy)), (0.2, 0.2, 0.25), 0.35)
    # (no spindle: the top record shows the next song's cover, drawn live over it)
    for (x, y) in posts[2:]:
        capsule(cv, (x, y, 0), (x, y, STACK_TOP + 22), 4, (0.22, 0.22, 0.27))
        tube = line3(cv, (x, y + 4.5, 6), (x, y + 4.5, STACK_TOP + 18), 1.4)
        neon(cv, tube, AMBER, core=0.5, glow=0.5)
    # a placard
    m = text_mask(cv, "RECORD BOX", proj((cx + 20, cy + 75, 14)), 7, latin=True, spacing=0.5)
    cv.paint(m, (0.9, 0.85, 0.7), 0.6)


def draw_arm_base(cv):
    b = ARM_BASE
    # pedestal: stacked cylinders with hazard ring
    for (z0, z1, r, col) in ((0, 10, 26, (0.12, 0.12, 0.15)), (10, 34, 17, (0.2, 0.2, 0.24))):
        top = ring3(b + (0, 0, z1), (1, 0, 0), (0, 1, 0), r, 64)
        bot = ring3(b + (0, 0, z0), (1, 0, 0), (0, 1, 0), r, 64)
        side = [proj(p) for p in bot[:33]] + [proj(p) for p in top[:33]][::-1]
        sm = cv.poly_mask(side)
        g = lin_grad(cv, proj(b + (-r, 0, z1)), proj(b + (r, 0, z1)), np.array(col) * 1.6, np.array(col) * 0.6)
        cv.paint(sm, g)
        tm = cv.poly_mask([proj(p) for p in top])
        cv.paint(tm, np.array(col) * 1.5)
    hz = cv.mask()
    d = ImageDraw.Draw(hz)
    ring = ring3(b + (0, 0, 6), (1, 0, 0), (0, 1, 0), 26.5, 64)
    for i in range(0, 32, 2):
        p0, p1 = proj(ring[i]), proj(ring[i + 1])
        d.line([cv.xy(p0), cv.xy(p1)], fill=255, width=int(3 * SS))
    cv.paint(hz, AMBER * 0.9, 0.8)
    # status light
    sl = joint(cv, b + (14, 6, 30), 2.2, (0.2, 0.05, 0.05))
    cv.add(blur(sl, 3), (1.0, 0.15, 0.1), 0.7)


def draw_turntable(cv):
    p = PLINTH
    # shadow on the floor
    sh = cv.poly_mask([proj((p["x0"] - 10, p["y0"] - 6, 0)), proj((p["x1"] + 20, p["y0"] - 6, 0)),
                       proj((p["x1"] + 25, p["y1"] + 30, 0)), proj((p["x0"] - 15, p["y1"] + 30, 0))])
    cv.multiply(blur(sh, 8), 0.6)
    # body: brushed gunmetal box with a bevelled top
    faces = box(cv, p["x0"], p["x1"], p["y0"], p["y1"], p["z0"], p["z1"], (0.16, 0.16, 0.19),
                top=(0.2, 0.2, 0.24), front=(0.1, 0.1, 0.13))
    top = faces[(0, 0, 1)]
    if top is not None:
        # brushed metal: fine horizontal streaks
        streak = RNG.normal(0, 1, (cv.H, 1)).astype(np.float32)
        streak = np.repeat(streak, cv.W, 1)
        streak = (np.asarray(blur(Image.fromarray(np.clip(streak * 30 + 128, 0, 255).astype(np.uint8)), 0.3),
                             np.float32) - 128) / 30
        tm = np.asarray(top, np.float32) / 255
        cv.c += (streak * 0.018 * tm)[..., None]
        # light falloff across the top
        g = lin_grad(cv, proj((p["x0"], p["y0"], p["z1"])), proj((p["x1"], p["y1"], p["z1"])),
                     (0.06, 0.06, 0.09), (0.0, 0.0, 0.0))
        cv.c += g * tm[..., None]
    # bevel highlight lines on the top edges
    ed = cv.mask()
    d = ImageDraw.Draw(ed)
    d.line([cv.xy(proj((p["x0"], p["y1"], p["z1"]))), cv.xy(proj((p["x1"], p["y1"], p["z1"])))],
           fill=255, width=int(1.4 * SS))
    d.line([cv.xy(proj((p["x0"], p["y0"], p["z1"]))), cv.xy(proj((p["x0"], p["y1"], p["z1"])))],
           fill=170, width=SS)
    cv.paint(ed, (0.7, 0.75, 0.85), 0.8)
    cv.add(blur(ed, 1.2), CYAN, 0.12)
    # LED strip along the front edge (dim; a level bar lights it)
    # platter: a thick chrome ring with strobe dots, then the mat
    side_top = ring3((0, 0, -3), (1, 0, 0), (0, 1, 0), PLATTER_R, 160)
    side_bot = ring3((0, 0, -9), (1, 0, 0), (0, 1, 0), PLATTER_R, 160)
    half = [proj(q) for q in side_bot[:81]] + [proj(q) for q in side_top[:81]][::-1]
    sm = cv.poly_mask(half)
    g = lin_grad(cv, proj((-PLATTER_R, 0, -6)), proj((PLATTER_R, 0, -6)), (0.55, 0.58, 0.66), (0.25, 0.26, 0.32))
    cv.paint(sm, g)
    dots = cv.mask()
    d = ImageDraw.Draw(dots)
    for i in range(0, 81, 3):
        q = proj(((PLATTER_R + 0.2) * math.cos(i * math.pi / 80), (PLATTER_R + 0.2) * math.sin(i * math.pi / 80), -6))
        X, Y = cv.xy(q)
        d.rectangle([X - 0.7 * SS, Y - 1.3 * SS, X + 0.7 * SS, Y + 1.3 * SS], fill=255)
    cv.paint(dots, (0.08, 0.08, 0.1), 0.9)
    tm = disc_mask(cv, (0, 0, -3), (1, 0, 0), (0, 1, 0), PLATTER_R, 180)
    cv.paint(tm, (0.42, 0.44, 0.5))
    # chrome rim reflections
    rimg = flat_ring_mask(cv, PLATTER_R - 7, PLATTER_R, -3)
    g = lin_grad(cv, proj((-80, -80, 0)), proj((80, 80, 0)), (0.85, 0.9, 1.0), (0.2, 0.22, 0.3))
    cv.paint(rimg, g, 0.9)
    cv.add(blur(flat_ring_mask(cv, PLATTER_R - 2, PLATTER_R, -3), 1), CYAN, 0.25)
    # rubber mat (seen while the arm changes records)
    mat = disc_mask(cv, (0, 0, -2), (1, 0, 0), (0, 1, 0), PLATTER_R - 7, 180)
    cv.paint(mat, (0.045, 0.045, 0.055))
    for r in range(20, int(PLATTER_R - 8), 9):
        cv.paint(flat_ring_mask(cv, r, r + 1.2, -2), (0.08, 0.08, 0.1), 0.6)
    # spindle on the bare mat
    spindle(cv, z0=-2)
    # controls: start/stop button, speed buttons, pitch slider
    for i, (x, y, col, label) in enumerate(((-110, 96, (0.85, 0.85, 0.9), None),
                                           (-88, 102, AMBER, "33"), (-70, 104, (0.3, 0.3, 0.35), "45"))):
        bm = disc_mask(cv, (x, y, p["z1"] + 1.5), (1, 0, 0), (0, 1, 0), 7 if i == 0 else 5, 40)
        cv.paint(bm, np.array(col) * (0.55 if i else 0.4))
        if i == 1:
            cv.add(blur(bm, 2), AMBER, 0.6)
    slot = cv.poly_mask([proj((112, -60, p["z1"])), proj((118, -60, p["z1"])),
                         proj((118, 70, p["z1"])), proj((112, 70, p["z1"]))])
    cv.paint(slot, (0.02, 0.02, 0.03))
    knob = cv.poly_mask([proj((108, 8, p["z1"] + 2)), proj((122, 8, p["z1"] + 2)),
                         proj((122, 18, p["z1"] + 2)), proj((108, 18, p["z1"] + 2))])
    cv.paint(knob, (0.75, 0.78, 0.85))
    # tonearm base (the arm itself is its own picture over the record)
    tb = (104, -84, p["z1"])
    cv.paint(disc_mask(cv, tb, (1, 0, 0), (0, 1, 0), 15, 48), (0.12, 0.12, 0.15))
    cv.paint(disc_mask(cv, (tb[0], tb[1], tb[2] + 3), (1, 0, 0), (0, 1, 0), 11, 48), (0.55, 0.57, 0.65))
    cv.paint(disc_mask(cv, (tb[0], tb[1], tb[2] + 3), (1, 0, 0), (0, 1, 0), 4, 32), (0.15, 0.15, 0.18))
    # arm rest post
    rest = (100, 40, p["z1"])
    capsule(cv, rest, (100, 40, p["z1"] + 16), 2.5, (0.4, 0.4, 0.46))
    # VU meter window on the front-left of the top (the level bar draws in it)
    vu = cv.poly_mask([proj((-118, 62, p["z1"] + 0.2)), proj((-62, 62, p["z1"] + 0.2)),
                       proj((-62, 74, p["z1"] + 0.2)), proj((-118, 74, p["z1"] + 0.2))])
    cv.paint(vu, (0.015, 0.015, 0.02))
    lab = text_mask(cv, "LEVEL", proj((-118, 80, p["z1"])), 6, latin=True, spacing=0.4)
    cv.paint(lab, (0.6, 0.62, 0.7), 0.7)


def spindle(cv, z0=0.0, hole=False):
    if hole:
        cv.paint(disc_mask(cv, (0, 0, z0), (1, 0, 0), (0, 1, 0), 4.2, 40), (0.01, 0.01, 0.012))
    # a short chrome post: side, then top
    side = [proj(q) for q in ring3((0, 0, z0), (1, 0, 0), (0, 1, 0), 2.4, 32)[:17]] + \
           [proj(q) for q in ring3((0, 0, z0 + 9), (1, 0, 0), (0, 1, 0), 2.4, 32)[:17]][::-1]
    sm = cv.poly_mask(side)
    g = lin_grad(cv, proj((-2.4, 0, z0)), proj((2.4, 0, z0)), (0.95, 0.97, 1.0), (0.3, 0.32, 0.38))
    cv.paint(sm, g)
    cv.paint(disc_mask(cv, (0, 0, z0 + 9), (1, 0, 0), (0, 1, 0), 2.4, 32), (0.85, 0.88, 0.95))


def draw_haze(cv):
    # volumetric beams from a ceiling lamp over the turntable and the jukebox
    for (top, bot, col, k) in (((120, -10), (150, 300), CYAN, 0.05), ((300, -10), (330, 200), MAG, 0.06),
                               ((40, -10), (60, 220), VIOLET, 0.04)):
        m = cv.mask()
        X0, Y0 = cv.xy(top)
        X1, Y1 = cv.xy(bot)
        ImageDraw.Draw(m).polygon([(X0 - 12 * SS, Y0), (X0 + 12 * SS, Y0), (X1 + 70 * SS, Y1), (X1 - 70 * SS, Y1)],
                                  fill=255)
        cv.add(blur(m, 18), col, k)
    # dust motes in the beams
    dm = cv.mask()
    d = ImageDraw.Draw(dm)
    for _ in range(140):
        x, y = random.uniform(60, 360), random.uniform(0, 260)
        r = random.uniform(0.3, 0.9) * SS
        X, Y = cv.xy((x, y))
        d.ellipse([X - r, Y - r, X + r, Y + r], fill=int(random.uniform(60, 200)))
    cv.add(dm, (0.7, 0.8, 1.0), 0.25)
    # vignette
    ys, xs = np.mgrid[0:cv.H, 0:cv.W].astype(np.float32)
    v = ((xs / cv.W - 0.5) ** 2 * 1.2 + (ys / cv.H - 0.45) ** 2 * 1.5)
    cv.c *= np.clip(1 - v * 0.9, 0.35, 1)[..., None]
    # film grain
    cv.c += noise(cv, amount=0.012)[..., None]


def render_bg():
    cv = Canvas(W, H, opaque=(0.04, 0.035, 0.06))
    draw_room(cv)
    draw_signs(cv)
    draw_jukebox(cv)
    draw_stack(cv)
    draw_arm_base(cv)
    draw_turntable(cv)
    draw_haze(cv)
    return cv


# =====================================================================
#  SPRITES
# =====================================================================
def vinyl_base():
    """Under the cover: a disc in the palette's bg colour (Reborn rounds
    the square cover off with that colour, so its corners vanish here),
    with a lit rim."""
    x0, y0 = proj((-REC_R - 2, 0, 0))[0], proj((0, -REC_R - 2, 0))[1]
    x1, y1 = proj((REC_R + 2, 0, 0))[0], proj((0, REC_R + 2, 0))[1]
    # widest at the near edge
    x0 = min(x0, proj((-REC_R - 2, REC_R * 0.6, 0))[0])
    x1 = max(x1, proj((REC_R + 2, REC_R * 0.6, 0))[0])
    box_ = (math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1) + 3)
    cv = Canvas(box_[2] - box_[0], box_[3] - box_[1], box_[0], box_[1])
    # the record's edge (thickness) toward the viewer
    side = [proj(q) for q in ring3((0, 0, -2), (1, 0, 0), (0, 1, 0), REC_R, 160)[:81]] + \
           [proj(q) for q in ring3((0, 0, 0), (1, 0, 0), (0, 1, 0), REC_R, 160)[:81]][::-1]
    cv.paint(cv.poly_mask(side), (0.02, 0.02, 0.025))
    m = disc_mask(cv, (0, 0, 0), (1, 0, 0), (0, 1, 0), REC_R, 200)
    cv.paint(m, np.array(BG) / 255)
    return cv, box_


def vinyl_top(box_):
    """Over the cover: grooves and the light on the vinyl ring, a gloss
    over the label, the centre hole and the spindle."""
    cv = Canvas(box_[2] - box_[0], box_[3] - box_[1], box_[0], box_[1])
    # grooves: many faint rings, with a few darker gaps between tracks
    for r in np.arange(LABEL_R + 1.5, REC_R - 2.5, 1.05):
        cv.paint(flat_ring_mask(cv, r, r + 0.45), (0.16, 0.16, 0.19), 0.35)
    for r in (LABEL_R + 9, LABEL_R + 15, LABEL_R + 22):
        cv.paint(flat_ring_mask(cv, r, r + 1.0), (0.0, 0.0, 0.0), 0.7)
    # lead-out band next to the label
    cv.paint(flat_ring_mask(cv, LABEL_R, LABEL_R + 1.5), (0.02, 0.02, 0.02), 0.9)
    # light: two anisotropic sheen wedges (fixed to the room, not the record)
    ring = np.asarray(flat_ring_mask(cv, LABEL_R + 1, REC_R - 1), np.float32) / 255
    ys, xs = np.mgrid[0:cv.H, 0:cv.W].astype(np.float32)
    cx, cy = cv.xy((CX, CY))
    ang = np.arctan2((ys - cy) / CT, xs - cx)
    for a0, col, k in ((-2.3, (0.75, 0.85, 1.0), 0.5), (0.85, (1.0, 0.45, 0.9), 0.4),
                       (2.6, (0.6, 0.9, 1.0), 0.18)):
        w = np.exp(-((np.angle(np.exp(1j * (ang - a0)))) / 0.22) ** 2)
        cv.add(ring * w, col, k)
    # outer rim highlight
    cv.paint(flat_ring_mask(cv, REC_R - 1.2, REC_R), (0.45, 0.47, 0.55), 0.8)
    # label gloss: a soft clear-coat reflection
    lab = np.asarray(disc_mask(cv, (0, 0, 0), (1, 0, 0), (0, 1, 0), LABEL_R - 1), np.float32) / 255
    w = np.exp(-((np.angle(np.exp(1j * (ang + 2.2)))) / 0.5) ** 2)
    rr = np.hypot(xs - cx, (ys - cy) / CT) / SS
    cv.add(lab * w * np.clip((rr - 10) / 40, 0, 1), (0.9, 0.95, 1.0), 0.13)
    # centre: dark hole, chrome spindle
    spindle(cv, hole=True)
    return cv


TONEARM_PIVOT = np.array([104.0, -84.0, PLINTH["z1"] + 8])
TONEARM_HEAD = np.array([64.0, 50.0, 3.0])
TONEARM_ELBOW = np.array([108.0, 2.0, 8.0])
TONEARM_OUT = -15.0     # degrees about the pivot: off the record, its headshell clear of the rim


def draw_tonearm(cv, swing=0.0, lift=0.0):
    """The tonearm from its pivot: on the outer grooves (swing 0), or swung `swing` (0..1) of the
    way out to its rest beside the platter while the arm changes the record, cued up `lift`
    (0..1) on the way."""
    pivot = TONEARM_PIVOT
    t = math.radians(TONEARM_OUT * swing)
    c, s = math.cos(t), math.sin(t)

    def turn(p):
        v = np.asarray(p, float) - pivot
        return pivot + np.array([v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2]])

    up = np.array([0.0, 0.0, 6.0 * lift])
    head = turn(TONEARM_HEAD) + up
    elbow = turn(TONEARM_ELBOW) + up * 0.6
    back = turn(pivot + (0, -14, 0)), turn(pivot + (0, -30, 0))
    # shadow on the record (or the plinth, swung out)
    sh = line3(cv, (pivot[0] + 6, pivot[1] + 6, 0), (head[0] + 6, head[1] + 4, 0), 5)
    cv.paint(blur(sh, 3), (0, 0, 0), 0.5 * (1 - 0.5 * lift))
    # counterweight behind the pivot
    capsule(cv, back[0], back[1], 7, (0.22, 0.22, 0.26))
    capsule(cv, pivot, elbow, 2.2, (0.7, 0.72, 0.8))
    capsule(cv, elbow, head, 2.2, (0.7, 0.72, 0.8))
    # headshell and cartridge
    hs = [turn(TONEARM_HEAD + q) + up for q in ((-6, -2, 2), (6, -6, 2), (9, 8, 2), (-3, 12, 2))]
    m = cv.poly_mask([proj(p) for p in hs])
    cv.paint(m, (0.12, 0.12, 0.15))
    cv.add(blur(m, 1.2), MAG, 0.15)
    ct = [turn(TONEARM_HEAD + q) + up for q in ((-3, 0, 0), (4, -2, 0), (5, 6, 0), (-2, 8, 0))]
    cv.paint(cv.poly_mask([proj(p) for p in ct]), (0.85, 0.15, 0.2))
    joint(cv, pivot, 6, (0.3, 0.3, 0.35), ring=CYAN)


def tonearm():
    """The tonearm resting on the outer grooves, from its pivot."""
    pivot, head, elbow = TONEARM_PIVOT, TONEARM_HEAD, TONEARM_ELBOW
    pts = [proj(pivot), proj(head), proj(elbow), proj(pivot + (0, -30, 0))]
    x0 = min(p[0] for p in pts) - 14; x1 = max(p[0] for p in pts) + 14
    y0 = min(p[1] for p in pts) - 14; y1 = max(p[1] for p in pts) + 12
    box_ = (math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1))
    cv = Canvas(box_[2] - box_[0], box_[3] - box_[1], box_[0], box_[1])
    draw_tonearm(cv)
    return cv, box_


# ---------------------------------------------------------------- robot arm
ARM_BOX = (0, 72, 303, 336)        # screen box of the arm's sprite sheet (the tonearm's swing too)
ARM_FW, ARM_FH = 120, 105          # each frame (sheets 480 x 315: three fit the atlas)
SHOULDER_H = 40.0
UPPER, FORE = 96.0, 92.0


def ik(target):
    """Base yaw, shoulder pitch and elbow of a two-link arm reaching
    `target` from the shoulder (world)."""
    s = ARM_BASE + (0, 0, SHOULDER_H)
    v = np.asarray(target, float) - s
    yaw = math.atan2(v[1], v[0])
    r = math.hypot(v[0], v[1])
    dist = min(math.hypot(r, v[2]), UPPER + FORE - 1)
    a = math.acos(max(-1, min(1, (UPPER ** 2 + dist ** 2 - FORE ** 2) / (2 * UPPER * dist))))
    pitch = math.atan2(v[2], r) + a           # elbow up
    elbow = s + UPPER * np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
    wrist = s + v / max(np.linalg.norm(v), 1e-6) * dist
    return s, elbow, wrist


def arm_pose(cv, target, grip_open, record=None, tone=None):
    """One frame of the change, bottom up: the tonearm (`tone` = (swing, lift), swung off the
    record), then the arm. The records are not in the frame: Reborn draws them live, each with
    its cover, under the frame (skin.json's paths). So the frame is clear where the carried
    record (its centre, held by the rim nearest the arm) lies over the tonearm."""
    if tone is not None:
        draw_tonearm(cv, *tone)
    if record is not None:
        keep = 1 - np.asarray(disc_mask(cv, record, (1, 0, 0), (0, 1, 0), REC_R + 0.5, 160),
                              np.float32) / 255
        cv.c *= keep[..., None]
        cv.a *= keep
    s, e, w = ik(target)
    base = (0.2, 0.2, 0.24)
    # turret on the pedestal
    joint(cv, ARM_BASE + (0, 0, 36), 15, (0.18, 0.18, 0.22))
    capsule(cv, ARM_BASE + (0, 0, 30), s, 10, base)
    joint(cv, s, 12, (0.24, 0.24, 0.28), ring=AMBER)
    capsule(cv, s, e, 8.5, base, glow=MAG)
    # hydraulic piston along the upper arm
    capsule(cv, s + (0, 0, -6) + (e - s) * 0.1, s + (e - s) * 0.7 + (0, 0, 5), 3.0, (0.75, 0.77, 0.85))
    joint(cv, e, 9.5, (0.24, 0.24, 0.28), ring=CYAN)
    capsule(cv, e, w, 7.0, base, glow=CYAN)
    joint(cv, w, 7.5, (0.26, 0.26, 0.3), ring=MAG)
    # gripper: two fingers
    d = (w - e) / np.linalg.norm(w - e)
    side = np.cross(d, (0, 0, 1)); side = side / (np.linalg.norm(side) or 1)
    # open 13, closed 8; a number in between while the fingers move
    spread = 8 + 5 * float(grip_open)
    for sgn in (-1, 1):
        a = w + side * sgn * 4
        b = w + d * 18 + side * sgn * spread
        capsule(cv, a, b, 2.4, (0.65, 0.67, 0.75))


def rim_grip(centre):
    """Where the wrist holds a record lying at `centre`: just outside its rim on the arm's side,
    a little above it, the fingers reaching down over the edge."""
    c = np.asarray(centre, float)
    u = ARM_BASE[:2] - c[:2]
    u = u / np.linalg.norm(u)
    return c + np.array([u[0], u[1], 0.0]) * (REC_R + 4) + (0, 0, 14)


def arm_frames():
    """The change of record, frame by frame at CHANGE_FPS: every move eased (slow in, slow out),
    the record on a smooth curve. Returns (wrist target, grip 0..1 open, carried record's centre
    or None, record on the platter, tonearm (swing, lift) or None) for each of ARM_FRAMES frames.
    The last is the rest pose it holds between songs: no record and no tonearm in it, so the
    real record (with its cover) and the tonearm picture show there."""
    REST = np.array([22.0, -112.0, 76.0])
    ON_STACK = np.array([STACK[0], STACK[1], STACK_TOP])
    PATH = [ON_STACK, ON_STACK + (0, 0, 26), np.array([-100.0, -120.0, 128.0]),
            np.array([-50.0, -55.0, 110.0]), np.array([0.0, 0.0, 80.0])]
    ON_PLATTER = np.array([0.0, 0.0, 0.0])

    def ease(t):
        t = min(1.0, max(0.0, t))
        return 0.5 - 0.5 * math.cos(math.pi * t)

    def spline(points, t):
        """Catmull-Rom through `points` at 0..1 (ends held)."""
        n = len(points) - 1
        f = min(n - 1e-9, max(0.0, t * n))
        i = int(f)
        u = f - i
        p0 = points[max(i - 1, 0)]
        p1, p2 = points[i], points[i + 1]
        p3 = points[min(i + 2, n)]
        return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                      + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u)

    def tone_out(t):
        """The tonearm cues up and swings off the record (back is the same, reversed)."""
        e = ease(t)
        return (e, math.sin(math.pi * e))

    above = rim_grip(ON_STACK) + (0, 0, 18)
    put = rim_grip(ON_PLATTER)
    OUT = (1.0, 0.0)
    # (first frame, last frame, pose at 0..1): the timeline in frames
    stages = [
        (0, 7, lambda t: (REST + (above - REST) * ease(t), 1.0, None, False, tone_out(t * 7 / 6))),  # reach
        (7, 10, lambda t: (above + (rim_grip(ON_STACK) - above) * ease(t), 1.0, None, False, OUT)),  # down
        (10, 12, lambda t: (rim_grip(ON_STACK), 1.0 - ease(t), ON_STACK if t >= 0.5 else None, False, OUT)),
        (12, 24, lambda t: (rim_grip(spline(PATH, ease(t))), 0.0, spline(PATH, ease(t)), False, OUT)),  # carry
        (24, 29, lambda t: (rim_grip(PATH[-1] + (ON_PLATTER - PATH[-1]) * ease(t)), 0.0,
                            PATH[-1] + (ON_PLATTER - PATH[-1]) * ease(t), False, OUT)),               # set down
        (29, 30, lambda t: (put, ease(t), ON_PLATTER if t < 0.5 else None, t >= 0.5, OUT)),            # let go
        (30, 34, lambda t: (spline([put, put + (0, 0, 34), REST], ease(t)), 1.0, None, True,
                            tone_out(1 - t))),                                                         # back
        (34, 35, lambda t: (REST, 1.0, None, t < 0.5, (0.0, 0.0) if t < 0.5 else None)),               # rest
    ]
    last = ARM_FRAMES - 1
    k = last / 35.0                            # laid out for 36 frames; scales with ARM_FRAMES
    out = []
    for f in range(ARM_FRAMES):
        x = f / k
        for a, b, pose in stages:
            if x <= b + 1e-9:
                out.append(pose((x - a) / (b - a)))
                break
    return out


def render_arm_sheets():
    """The arm's frames in sheets of 4 x 3 (the first sheet, then the ones `then` names)."""
    bw, bh = ARM_BOX[2] - ARM_BOX[0], ARM_BOX[3] - ARM_BOX[1]
    per = 12
    sheets = []
    for i, (target, grip, record, _on, tone) in enumerate(arm_frames()):
        if i % per == 0:
            sheets.append(Image.new("RGBA", (ARM_FW * 4, ARM_FH * 3), (0, 0, 0, 0)))
        cv = Canvas(bw, bh, ARM_BOX[0], ARM_BOX[1])
        arm_pose(cv, target, grip, record, tone)
        im = cv.image().resize((ARM_FW, ARM_FH), Image.LANCZOS)
        j = i % per
        sheets[-1].paste(im, ((j % 4) * ARM_FW, (j // 4) * ARM_FH))
    return sheets


# ---------------------------------------------------------------- machinery
# the gear window on the jukebox front (world X, Z) and its screen box: the sheet plays there
WIN = (196.0, 308.0, 88.0, 174.0)


def _gear_box():
    a = proj(jb_front(WIN[0], WIN[3]))
    b = proj(jb_front(WIN[1], WIN[2]))
    x0, y0 = math.floor(min(a[0], b[0])) + 3, math.floor(min(a[1], b[1])) + 3
    x1, y1 = math.ceil(max(a[0], b[0])) - 3, math.ceil(max(a[1], b[1])) - 3
    w = min(x1 - x0, 120)
    h = min(y1 - y0, 120)
    return (x0, y0, x0 + w, y0 + h)


GEAR_BOX = _gear_box()


def gear_mask(cv, c, r_out, teeth, angle, r_root=None, spokes=5, hub=0.22):
    r_root = r_root or r_out * 0.86
    pts = []
    for i in range(teeth * 4):
        a = angle + i * math.pi * 2 / (teeth * 4)
        rr = r_out if (i % 4) in (1, 2) else r_root
        pts.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a) * 0.87))
    m = cv.poly_mask(pts)
    d = ImageDraw.Draw(m)
    # spokes: cut windows between them
    for k in range(spokes):
        a0 = angle + k * 2 * math.pi / spokes + 0.25
        a1 = a0 + 2 * math.pi / spokes - 0.5
        poly = []
        for t in np.linspace(a0, a1, 10):
            poly.append(cv.xy((c[0] + r_root * 0.78 * math.cos(t), c[1] + r_root * 0.78 * math.sin(t) * 0.87)))
        for t in np.linspace(a1, a0, 10):
            poly.append(cv.xy((c[0] + r_out * hub * 1.6 * math.cos(t), c[1] + r_out * hub * 1.6 * math.sin(t) * 0.87)))
        d.polygon(poly, fill=0)
    return m


def metal(cv, m, c, r, tone=(0.6, 0.6, 0.66), warm=False):
    g = lin_grad(cv, (c[0] - r, c[1] - r), (c[0] + r, c[1] + r),
                 np.array(tone) * 1.3, np.array(tone) * 0.45)
    cv.paint(m, g)
    edge = m.filter(ImageFilter.FIND_EDGES)
    cv.paint(edge, (0.95, 0.85, 0.6) if warm else (0.85, 0.9, 1.0), 0.35)


def render_gears(idle=False):
    x0, y0, x1, y1 = GEAR_BOX
    fw, fh = x1 - x0, y1 - y0
    k = min(fw / 96, fh / 80)
    ox, oy = x0 + (fw - 96 * k) / 2, y0 + (fh - 80 * k) / 2
    sheet = Image.new("RGBA", (fw * 4, fh * 3), (0, 0, 0, 0))
    N = 12
    for f in range(1 if idle else N):
        t = f / N
        cv = Canvas(fw, fh, x0, y0)
        # gear train: A (12 teeth) drives B (18) and C (8); 6 teeth pass per loop
        pitch = 2 * math.pi / 12 * 6 * t        # A turns 180 deg per loop
        P = lambda x, y: (ox + x * k, oy + y * k)
        A = (P(34, 44), 15.0 * k, 12)
        B = (P(34 + 39 * 0.93, 46), 24.0 * k, 18)
        C = (P(34 - 24 * 0.93 * 0.42, 44 - 24 * 0.93 * 0.9), 9.0 * k, 8)
        a_ang = pitch
        b_ang = -pitch * 12 / 18 + math.pi / 18
        c_ang = -pitch * 12 / 8 + math.pi / 8
        # back: cam + follower + piston (cam turns once per loop)
        cam_c = P(13, 64)
        cam_a = 2 * math.pi * t
        cam_pts = []
        for i in range(48):
            a = i * 2 * math.pi / 48
            rr = (6 + 4 * max(0, math.cos(a)) ** 2) * k
            cam_pts.append((cam_c[0] + rr * math.cos(a + cam_a), cam_c[1] + rr * math.sin(a + cam_a) * 0.87))
        lift = 6 + 4 * max(0, math.cos(-math.pi / 2 - cam_a)) ** 2   # cam radius under the follower (top)
        rod_y = cam_c[1] - lift * 0.87 * k
        # piston cylinder
        cyl = cv.mask()
        X0, Y0 = cv.xy((cam_c[0] - 5 * k, oy + 4 * k)); X1, Y1 = cv.xy((cam_c[0] + 5 * k, oy + 26 * k))
        ImageDraw.Draw(cyl).rounded_rectangle([X0, Y0, X1, Y1], radius=2 * SS, fill=255)
        metal(cv, cyl, (cam_c[0], y0 + 14), 8, (0.45, 0.45, 0.5))
        rod = cv.mask()
        X0, Y0 = cv.xy((cam_c[0] - 1.6 * k, oy + 20 * k)); X1, Y1 = cv.xy((cam_c[0] + 1.6 * k, rod_y))
        ImageDraw.Draw(rod).rectangle([X0, Y0, X1, Y1], fill=255)
        cv.paint(rod, (0.9, 0.92, 0.98))
        fol = cv.mask()
        X, Y = cv.xy((cam_c[0], rod_y))
        ImageDraw.Draw(fol).ellipse([X - 2.4 * SS, Y - 2.4 * SS, X + 2.4 * SS, Y + 2.4 * SS], fill=255)
        metal(cv, fol, (cam_c[0], rod_y), 2.4, (0.7, 0.7, 0.75))
        cm = cv.poly_mask(cam_pts)
        metal(cv, cm, cam_c, 10, (0.55, 0.42, 0.25), warm=True)
        # rocker arm from the piston top to a pivot
        rk = cv.mask()
        ImageDraw.Draw(rk).line([cv.xy((cam_c[0], rod_y - 14 * k)), cv.xy(P(60, 10))],
                                fill=255, width=int(2.2 * SS))
        cv.paint(rk, (0.55, 0.56, 0.62))
        # belt from gear A's axle to the cam
        belt = cv.mask()
        ImageDraw.Draw(belt).line([cv.xy((A[0][0], A[0][1] - 4)), cv.xy((cam_c[0], cam_c[1] - 4)),
                                   cv.xy((cam_c[0], cam_c[1] + 4)), cv.xy((A[0][0], A[0][1] + 4))],
                                  fill=255, width=int(1.2 * SS))
        cv.paint(belt, (0.08, 0.07, 0.07), 0.9)
        # belt teeth marks moving
        bt = cv.mask()
        d = ImageDraw.Draw(bt)
        for j in range(8):
            u = (j / 8 + t * 2) % 1
            x = A[0][0] + (cam_c[0] - A[0][0]) * u
            y = A[0][1] - 4 + (cam_c[1] - A[0][1]) * u
            X, Y = cv.xy((x, y))
            d.rectangle([X - SS * 0.6, Y - SS * 0.6, X + SS * 0.6, Y + SS * 0.6], fill=255)
        cv.paint(bt, (0.4, 0.38, 0.35), 0.7)
        for (c, r, n), ang, tone, warm, sp in ((B, b_ang, (0.62, 0.5, 0.3), True, 6),
                                               (A, a_ang, (0.7, 0.72, 0.8), False, 6),
                                               (C, c_ang, (0.6, 0.62, 0.7), False, 4)):
            m = gear_mask(cv, c, r, n, ang, spokes=sp)
            # drop shadow
            cv.paint(blur(m, 1.2), (0, 0, 0), 0.5)
            metal(cv, m, c, r, tone, warm)
            hub = cv.mask()
            X, Y = cv.xy(c)
            ImageDraw.Draw(hub).ellipse([X - r * 0.22 * SS, Y - r * 0.2 * SS, X + r * 0.22 * SS, Y + r * 0.2 * SS],
                                        fill=255)
            cv.paint(hub, (0.15, 0.15, 0.18))
        # backlight bloom through the machine
        bl = cv.mask()
        X, Y = cv.xy((x0 + fw / 2, y0 + fh / 2))
        ImageDraw.Draw(bl).ellipse([X - 30 * SS, Y - 22 * SS, X + 30 * SS, Y + 22 * SS], fill=255)
        cv.add(blur(bl, 10), AMBER, 0.08 + 0.03 * math.sin(2 * math.pi * t))
        im = cv.image()
        if idle:
            return im
        sheet.paste(im, ((f % 4) * fw, (f // 4) * fh))
    return sheet


def render_flicker():
    """The 音楽 sign's amber frame buzzing: 8 frames of a neon frame
    and the sign's hot core, mostly on, twice dropping out."""
    x0, y0, x1, y1 = 168, 84, 248, 134
    fw, fh = x1 - x0, y1 - y0
    levels = [1.0, 1.0, 0.25, 1.0, 0.9, 1.0, 0.0, 0.85]
    sheet = Image.new("RGBA", (fw * 4, fh * 2), (0, 0, 0, 0))
    for f, lv in enumerate(levels):
        cv = Canvas(fw, fh, x0, y0)
        if lv > 0:
            fr = cv.mask()
            ImageDraw.Draw(fr).rounded_rectangle([*cv.xy((173, 89)), *cv.xy((243, 129))], radius=5 * SS,
                                                 outline=255, width=int(1.2 * SS))
            cv.add(blur(fr, 3), AMBER, 0.5 * lv)
            cv.add(blur(fr, 0.6), np.clip(AMBER * 0.5 + 0.5, 0, 1), 0.6 * lv)
            m = text_mask(cv, "音楽", (182, 96), 24)
            cv.add(blur(m, 4), CYAN, 0.35 * lv)
        sheet.paste(cv.image(), ((f % 4) * fw, (f // 4) * fh))
    return sheet, (x0, y0, fw, fh)


# ---------------------------------------------------------------- small parts
TUBE_Z = (40.0, 172.0)     # the side tubes' ends on the jukebox face (world Z)
TUBE_PX = 4.0              # the glass's width on screen at mid height (as the flat tubes had)


def tube_box(x):
    """Screen box of the side tube at world X on the jukebox face (with room for its glow)."""
    pts = [proj(jb_front(x + dx, z)) for dx in (-6, 6) for z in TUBE_Z]
    x0 = math.floor(min(p[0] for p in pts)) - 3
    x1 = math.ceil(max(p[0] for p in pts)) + 3
    y0 = math.floor(min(p[1] for p in pts)) - 1
    y1 = math.ceil(max(p[1] for p in pts)) + 1
    return (x0, y0, x1, y1)


def face_tube(x, color, lit):
    """The side tube at world X drawn ON the jukebox face, in the scene's perspective: its glass
    a quad between the face's projected corners, slanting and narrowing as the face does. Drawn in
    its screen box so a level bar can reveal it from the bottom."""
    x0, y0, x1, y1 = tube_box(x)
    cv = Canvas(x1 - x0, y1 - y0, x0, y0)
    mid = jb_front(x, sum(TUBE_Z) / 2)
    hw = TUBE_PX / 2 * depth(mid) / DIST       # world half-width giving TUBE_PX on screen
    z0, z1 = TUBE_Z[0] + 2, TUBE_Z[1] - 2
    quad = [proj(jb_front(x - hw, z1)), proj(jb_front(x + hw, z1)),
            proj(jb_front(x + hw, z0)), proj(jb_front(x - hw, z0))]
    m = cv.poly_mask(quad)
    # rounded ends: a small disc at each end in the face's plane
    for z in (z0, z1):
        ImageDraw.Draw(m).polygon([cv.xy(proj(p)) for p in ring3(jb_front(x, z), (1, 0, 0), (0, 0, 1), hw, 24)],
                                  fill=255)
    if lit:
        cv.add(blur(m, TUBE_PX * 0.6), color, 0.9)
        cv.paint(m, np.clip(color * 0.8 + 0.2, 0, 1), 0.95)
        core = m.filter(ImageFilter.MinFilter(5))
        cv.add(core, np.clip(color * 0.3 + 0.7, 0, 1), 0.9)
    else:
        cv.paint(m, color * 0.18 + 0.03, 0.9)
        hl = cv.poly_mask([proj(jb_front(x - hw * 0.25, z1 - 2)), proj(jb_front(x - hw * 0.05, z1 - 2)),
                           proj(jb_front(x - hw * 0.05, z0 + 2)), proj(jb_front(x - hw * 0.25, z0 + 2))])
        cv.paint(hl, (0.5, 0.5, 0.6), 0.35)
    return cv


def led_seg(w, h, color):
    """One LED segment of a VU stack, tiled along the bar."""
    cv = Canvas(w, h)
    m = cv.mask()
    ImageDraw.Draw(m).rounded_rectangle([SS, SS * 0.6, w * SS - SS, h * SS - SS * 1.2], radius=SS, fill=255)
    cv.add(blur(m, 1.0), color, 0.5)
    cv.paint(m, np.clip(color * 0.85 + 0.15, 0, 1))
    return cv


def vu_strip(w, h):
    """The turntable's VU meter: green to amber to red segments in
    perspective, revealed from the left."""
    cv = Canvas(w, h)
    n = 14
    for i in range(n):
        t = i / (n - 1)
        col = np.array([0.2, 1.0, 0.5]) * (1 - t) + AMBER * t if t < 0.75 else np.array([1.0, 0.2, 0.25])
        m = cv.mask()
        x = i * w / n
        ImageDraw.Draw(m).rectangle([x * SS + SS * 0.6, SS * 1.2, (x + w / n) * SS - SS * 0.6, h * SS - SS * 1.2],
                                    fill=255)
        cv.add(blur(m, 1), col, 0.5)
        cv.paint(m, np.clip(col * 0.8 + 0.2, 0, 1))
    return cv


def rail(w, h, lit):
    cv = Canvas(w, h)
    m = cv.mask()
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=h * SS / 2, fill=255)
    if lit:
        g = lin_grad(cv, (0, 0), (w, 0), MAG, CYAN)
        cv.paint(m, g)
        core = cv.mask()
        ImageDraw.Draw(core).rounded_rectangle([0, h * SS * 0.35, w * SS - 1, h * SS * 0.6], radius=h * SS / 4,
                                               fill=255)
        cv.add(core, WHITE, 0.45)
    else:
        cv.paint(m, (0.07, 0.08, 0.11))
        e = cv.mask()
        ImageDraw.Draw(e).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=h * SS / 2, outline=255, width=SS)
        cv.paint(e, (0.25, 0.27, 0.35), 0.7)
    return cv


def no_cover():
    """A label for songs without a cover: a deep red record label with
    a gold ring and the katakana for 'record'."""
    cv = Canvas(128, 128)
    m = cv.mask()
    ImageDraw.Draw(m).rectangle([0, 0, cv.W, cv.H], fill=255)
    g = lin_grad(cv, (0, 0), (128, 128), (0.55, 0.05, 0.25), (0.18, 0.02, 0.12))
    cv.paint(m, g)
    for r, col, wdt in ((58, AMBER, 2), (50, AMBER * 0.6, 1), (16, (0.9, 0.85, 0.7), 1)):
        rm = cv.mask()
        ImageDraw.Draw(rm).ellipse([(64 - r) * SS, (64 - r) * SS, (64 + r) * SS, (64 + r) * SS], outline=255,
                                   width=wdt * SS)
        cv.paint(rm, col, 0.9)
    t = text_mask(cv, "レコード", (34, 30), 15)
    cv.paint(t, (1.0, 0.85, 0.5), 0.95)
    t2 = text_mask(cv, "NEO-TOKYO", (36, 86), 9, latin=True, spacing=0.5)
    cv.paint(t2, (0.95, 0.9, 0.8), 0.8)
    return cv


def speaker_glow(size):
    """A speaker ring's glow, revealed from below by the bass level."""
    cv = Canvas(size, size)
    m = cv.mask()
    c = size * SS / 2
    ImageDraw.Draw(m).ellipse([c - size * SS * 0.42, c - size * SS * 0.37, c + size * SS * 0.42, c + size * SS * 0.37],
                              outline=255, width=int(1.6 * SS))
    cv.add(blur(m, 2.5), MAG, 0.8)
    cv.add(m, np.clip(MAG * 0.5 + 0.5, 0, 1), 0.8)
    return cv


# ---------------------------------------------------------------- live records
FACE_R = REC_R + 3          # the record_face picture's square reaches this far from the centre
FACE_PX = 168               # ... drawn this many pixels wide


def record_face():
    """The vinyl ring around a cover, seen straight down: Reborn lays it onto the stack's top
    record and the record the arm carries (`corners`, `path`), over their covers. Opaque from
    the cover's edge to the rim, so the rounded cover's square corners vanish under it."""
    n = FACE_PX * SS
    k = 2 * FACE_R / n                       # world units a supersampled pixel
    ys, xs = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) * k - FACE_R
    r = np.hypot(xs, ys)

    def band(r0, r1, soft=0.6):
        return np.clip((r - r0) / soft + 0.5, 0, 1) * np.clip((r1 - r) / soft + 0.5, 0, 1)

    vinyl = band(LABEL_R - 0.6, REC_R)
    c = np.zeros((n, n, 3), np.float32) + np.array(BG, np.float32) / 255
    a = vinyl.copy()

    def paint(m, col, al):
        nonlocal c
        m = m * al
        c = c * (1 - m[..., None]) + np.asarray(col, np.float32) * m[..., None]

    for g in np.arange(LABEL_R + 1.5, REC_R - 2.5, 1.05):
        paint(band(g, g + 0.45, 0.35), (0.16, 0.16, 0.19), 0.35)
    for g in (LABEL_R + 9, LABEL_R + 15, LABEL_R + 22):
        paint(band(g, g + 1.0, 0.4), (0.0, 0.0, 0.0), 0.7)
    paint(band(LABEL_R, LABEL_R + 1.5, 0.4), (0.02, 0.02, 0.02), 0.9)
    # the light on the ring, from the room's side (as vinyl_top's sheen, softer)
    ang = np.arctan2(ys, xs)
    ring = band(LABEL_R + 1, REC_R - 1)
    for a0, col, kk in ((-2.3, (0.75, 0.85, 1.0), 0.4), (0.85, (1.0, 0.45, 0.9), 0.3)):
        w = np.exp(-((np.angle(np.exp(1j * (ang - a0)))) / 0.25) ** 2)
        c = c + np.asarray(col, np.float32) * (ring * w * kk)[..., None]
    paint(band(REC_R - 1.2, REC_R, 0.4), (0.45, 0.47, 0.55), 0.8)
    # a faint cyan glow just outside the rim
    glow = np.exp(-np.maximum(r - REC_R, 0) / 1.2) * (r > REC_R)
    c = c * a[..., None] + CYAN * (glow * 0.35)[..., None]     # premultiplied
    a = np.clip(a + glow * 0.3, 0, 1)
    rgb = np.where(a[..., None] > 1e-3, c / np.maximum(a[..., None], 1e-3), 0)
    big = Image.fromarray((np.dstack([np.clip(rgb, 0, 1) * a[..., None], a]) * 255 + 0.5).astype(np.uint8), "RGBA")
    small = np.asarray(big.resize((FACE_PX, FACE_PX), Image.LANCZOS)).astype(np.float32)
    al = small[..., 3:4] / 255
    out = np.dstack([np.where(al > 0.002, small[..., :3] / np.maximum(al, 1e-3), 0), small[..., 3]])
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def flat_corners(centre, half):
    """The screen corners (top-left, top-right, bottom-right, bottom-left) of a square `half`
    from `centre` lying flat (world): what Reborn's `corners` and `path` take. A flat square in
    a pinhole camera is exactly the projective map Reborn draws it with."""
    cx, cy, z = centre
    pts = [(cx - half, cy - half, z), (cx + half, cy - half, z),
           (cx + half, cy + half, z), (cx - half, cy + half, z)]
    return [[round(v, 1) for v in proj(p)] for p in pts]


ON_STACK = (float(STACK[0]), float(STACK[1]), STACK_TOP)


def record_paths():
    """Frame by frame (as the arm's sheets): where the new song's record lies, on the stack until
    the arm lifts it, then in the gripper until it lets go on the platter (None after: the
    turntable's own record shows), and whether the record under it shows on the stack (from the
    lift on: the next song's)."""
    carried, under = [], []
    lifted = False
    for _target, _grip, record, on, _tone in arm_frames():
        lifted = lifted or record is not None
        if record is not None:
            carried.append(tuple(float(v) for v in record))
        elif on or lifted:
            carried.append(None)
        else:
            carried.append(ON_STACK)
        under.append(lifted)
    return carried, under


# =====================================================================
#  skin.json: every position comes from the same camera as the pictures
# =====================================================================
CHANGE_FPS = 15           # the arm: 36 frames at 15 fps in three sheets; the turntable's
ARM_FRAMES = 36           # record shows from the arm's letting go, its tonearm from the last frame


def layout(vbox, abox, fbox):
    import json
    E = []
    img = lambda name, b, **k: dict(type="image", x=b[0], y=b[1], w=b[2] - b[0], h=b[3] - b[1], image=name, **k)
    E.append(img("bg", (0, 0, 480, 360)))
    E.append(img("sign_flicker", (fbox[0], fbox[1], fbox[0] + fbox[2], fbox[1] + fbox[3]),
                 frames=8, rows=2, fps=6, **{"if": "playing"}))
    E.append(img("gears", GEAR_BOX, frames=12, rows=3, fps=12, **{"if": "playing"}))
    E.append(img("gears_idle", GEAR_BOX, **{"if": "!playing"}))
    # the jukebox's side tubes: bass on the left, highs on the right
    # (on the face, in its perspective: each tube's pictures are drawn slanted in its box)
    for x, value, track, fill in ((JB["x0"] + 12, "level_bass", "tube_track", "tube_mag"),
                                  (JB["x1"] - 12, "level_high", "tube_track_r", "tube_cyan")):
        bx0, by0, bx1, by1 = tube_box(x)
        E.append(img(track, (bx0, by0, bx1, by1)))
        E.append(dict(type="bar", x=bx0, y=by0, w=bx1 - bx0, h=by1 - by0, value=value, vertical=True,
                      track_image=track, fill_image=fill, fill_mode="reveal", **{"if": "playing"}))
    # speaker rings pulse with the bass and the mids
    for sx, value in ((218, "level_bass"), (286, "level_mid")):
        c = proj(jb_front(sx, 58))
        r = 19 * DIST / depth(jb_front(sx, 58)) / 0.84
        E.append(dict(type="bar", x=round(c[0] - r), y=round(c[1] - r), w=round(2 * r), h=round(2 * r),
                      value=value, vertical=True, fill_image="speaker_glow", fill_mode="reveal",
                      **{"if": "playing"}))
    # the jukebox VU stacks
    for (x, value, led) in ((244, "level_mid", "led_green"), (256, "level_high", "led_amber")):
        top, bot = proj(jb_front(x, 82)), proj(jb_front(x, 42))
        E.append(dict(type="bar", x=round(top[0] - 3), y=round(top[1]), w=6, h=round(bot[1] - top[1]),
                      value=value, vertical=True, fill_image=led, fill_mode="tile", **{"if": "playing"}))
    # The records, live, each with its song's cover. The stack's top record is the next song's
    # (from when the arm lifts the one on it); the arm carries the new song's record from the
    # stack to the turntable, where it lies and spins from the frame it is let go.
    carried, under = record_paths()
    art = lambda **k: dict(type="art", x=ART_X, y=ART_Y, size=ART, radius=ART // 2, **k)
    face = lambda **k: dict(type="image", x=0, y=0, w=FACE_PX, h=FACE_PX, image="record_face", **k)
    stack_art, stack_face = flat_corners(ON_STACK, LABEL_R), flat_corners(ON_STACK, FACE_R)
    E.append(art(source="next", path=[stack_art if u else None for u in under], fps=CHANGE_FPS))
    E.append(face(corners=stack_face))
    # the turntable: vinyl under the cover, the cover laid flat and spinning, grooves and spindle over it
    let_go = next(i for i, p in enumerate(carried) if p is None and i > 0)
    E.append(img("vinyl_base", vbox, **{"if": "!changing"}))
    E.append(art(source="current", spin=33.333, spin_from=round(let_go / CHANGE_FPS * 1000), tilt=60,
                 **{"if": "!changing"}))
    E.append(img("vinyl_top", vbox, **{"if": "!changing"}))
    # the tonearm (while the record changes, the arm's frames swing it off the platter and back)
    tone = [[abox[0], abox[1]], [abox[2], abox[1]], [abox[2], abox[3]], [abox[0], abox[3]]]
    E.append(img("tonearm", abox, path=[None] * (ARM_FRAMES - 1) + [tone], fps=CHANGE_FPS))
    # the new song's record, on the stack and in the gripper
    E.append(art(source="current", path=[flat_corners(p, LABEL_R) if p else None for p in carried],
                 fps=CHANGE_FPS))
    E.append(face(path=[flat_corners(p, FACE_R) if p else None for p in carried], fps=CHANGE_FPS))
    # the turntable's VU meter
    a, b = proj((-118, 62, PLINTH["z1"])), proj((-62, 74, PLINTH["z1"]))
    E.append(dict(type="bar", x=round(a[0]), y=round(a[1]), w=round(b[0] - a[0]), h=max(4, round(b[1] - a[1])),
                  value="level", fill_image="vu_fill", fill_mode="reveal", **{"if": "playing"}))
    # the robotic arm: once per new song, resting on its last frame
    E.append(img("robot_arm", ARM_BOX, frames=12, rows=3, fps=CHANGE_FPS, once="track_change",
                 then=[f"robot_arm_{k}" for k in range(2, ARM_FRAMES // 12 + 1)]))
    # paused: the lights dim
    E.append(dict(type="rect", x=0, y=0, w=480, h=360, color="#000000/38", **{"if": "!playing"}))
    # HUD: glass panel, song, state
    E += [
        dict(type="rect", x=8, y=22, w=262, h=66, color="hud", radius=8),
        dict(type="rect", x=8, y=22, w=262, h=66, color="accent/45", radius=8, stroke=1),
        dict(type="rect", x=8, y=30, w=3, h=50, color="magenta"),
        dict(type="text", x=18, y=26, w=150, h=14, text="NOW SPINNING", font="S10", color="accent", tracking=2),
        dict(type="icon", x=176, y=27, size=12, icon="shuffle", color="accent", **{"if": "shuffle"}),
        dict(type="icon", x=192, y=27, size=12, icon="repeat_mode", color="accent", **{"if": "repeat"}),
        dict(type="icon", x=208, y=27, size=12, icon="heart", color="magenta", **{"if": "favorite"}),
        dict(type="text", x=18, y=40, w=210, h=26, text="{title}", font="S20", color="text", scroll=True),
        dict(type="text", x=18, y=64, w=210, h=20, text="{artist}", font="R15", color="muted", scroll=True),
        dict(type="icon", x=234, y=42, size=28, icon="play_pause_large", color="accent"),
        dict(type="text", x=10, y=3, w=140, h=16, text="{clock}", font="R13", color="muted",
             **{"if": "has_clock"}),
        dict(type="indicators", x=470, y=4, size=14, gap=5, color="text"),
        # bottom glass: progress and times
        dict(type="rect", x=0, y=326, w=480, h=34, color="hud"),
        dict(type="rect", x=0, y=326, w=480, h=1, color="accent/40"),
        dict(type="bar", x=16, y=332, w=448, h=6, value="progress", track_image="rail_track",
             fill_image="rail_fill", radius=3, knob="accent", knob_radius=4),
        dict(type="text", x=16, y=341, w=90, h=17, text="{elapsed}", font="R13", color="text"),
        dict(type="text", x=110, y=341, w=260, h=17, text="{quality} · {bitrate}", font="R11", color="muted",
             align="center"),
        dict(type="text", x=374, y=341, w=90, h=17, text="{remaining}", font="R13", color="text", align="right"),
    ]
    scrub = [
        dict(type="rect", x=0, y=0, w=480, h=360, color="bg/80"),
        dict(type="rect", x=40, y=110, w=400, h=140, color="hud", radius=12),
        dict(type="rect", x=40, y=110, w=400, h=140, color="magenta/60", radius=12, stroke=2),
        dict(type="text", x=64, y=122, w=220, h=56, text="{elapsed}", font="L44", color="text"),
        dict(type="text", x=284, y=122, w=132, h=56, text="{duration}", font="R17", color="muted", align="right"),
        dict(type="text", x=64, y=186, w=300, h=16, text="スクラッチ // SCRUB", font="R13", color="accent",
             tracking=1),
        dict(type="bar", x=64, y=214, w=352, h=6, value="progress", track_image="rail_track",
             fill_image="rail_fill", radius=3, knob="accent", knob_radius=5),
    ]
    volume = [
        dict(type="rect", x=0, y=0, w=480, h=360, color="bg/70"),
        dict(type="rect", x=60, y=140, w=360, h=84, color="hud", radius=12),
        dict(type="rect", x=60, y=140, w=360, h=84, color="accent/60", radius=12, stroke=2),
        dict(type="icon", x=78, y=168, size=28, icon="speaker", color="accent"),
        dict(type="text", x=120, y=148, w=200, h=20, text="音量 // VOLUME", font="R13", color="muted", tracking=1),
        dict(type="text", x=344, y=148, w=60, h=20, text="{volume}", font="R15", color="text", align="right"),
        dict(type="bar", x=120, y=180, w=284, h=6, value="volume", track_image="rail_track",
             fill_image="rail_fill", radius=3, knob="accent", knob_radius=5),
    ]
    images = {n[:-4]: "images/" + n for n, *_ in PICTURES}
    # The keyboard: Reborn's keys under the skin's own title bar and clock.
    keyboard = [{"type": "native", "part": "screen"}, {"type": "rect", "x": 0, "y": 0, "w": 480, "h": 32, "color": "bg"}, {"type": "rect", "x": 0, "y": 31, "w": 480, "h": 1, "color": "accent/40"}, {"type": "text", "x": 14, "y": 0, "w": 340, "h": 32, "text": "{sheet_title}", "font": "S13", "color": "accent", "case": "upper", "tracking": 2}, {"type": "text", "x": 366, "y": 0, "w": 100, "h": 32, "text": "{clock}", "font": "R13", "color": "muted", "align": "right", "if": "has_clock"}]

    skin = {
        "format": 1,
        "name": "Neo-Tokyo Jukebox",
        "author": "y2-dlp",
        "version": "1.0",
        "description": "A robotic jukebox room in neon Neo-Tokyo: the arm sets each new record on the turntable.",
        "cover_shape": "rounded",
        "change_ms": round(let_go / CHANGE_FPS * 1000),
        "palette": {"bg": "#%02X%02X%02X" % BG, "text": "#EAF6FF", "muted": "#A9B8CC", "dim": "#6F7E92",
                    "accent": "#00E5FF", "track": "#1A2230"},
        "colors": {"magenta": "#FF2BD6", "amber": "#FFB300", "hud": "#06070CDB"},
        "images": images,
        "screens": {"now_playing": E, "scrub": scrub, "volume": volume, "keyboard": keyboard},
    }
    path = os.path.join(OUT, "..", "skin.json")
    import re
    text = json.dumps(skin, indent=2, ensure_ascii=False)
    # points on one line, a path's steps one a line
    text = re.sub(r"\[\s+(-?[\d.]+),\s+(-?[\d.]+)\s+\]", r"[\1, \2]", text)
    text = re.sub(r"\[\s+(\[[^\[\]]*\]),\s+(\[[^\[\]]*\]),\s+(\[[^\[\]]*\]),\s+(\[[^\[\]]*\])\s+\]",
                  r"[\1, \2, \3, \4]", text)
    with open(path, "w") as f:
        f.write(text + "\n")
    print("  wrote", os.path.abspath(path), len(E), "elements")


def main():
    print("NEO-TOKYO JUKEBOX -- rendering PNGs into", os.path.abspath(OUT))
    save(render_bg(), "bg.png")
    base, vbox = vinyl_base()
    save(base, "vinyl_base.png")
    save(vinyl_top(vbox), "vinyl_top.png")
    arm, abox = tonearm()
    save(arm, "tonearm.png")
    for k, sheet in enumerate(render_arm_sheets()):
        save(sheet, "robot_arm.png" if k == 0 else f"robot_arm_{k + 1}.png", "12 frames, 4 x 3")
    save(render_gears(), "gears.png", "12 frames, 4 x 3")
    save(render_gears(idle=True), "gears_idle.png")
    fl, fbox = render_flicker()
    save(fl, "sign_flicker.png", "8 frames, 4 x 2")
    left, right = JB["x0"] + 12, JB["x1"] - 12
    save(face_tube(left, MAG, False), "tube_track.png")
    save(face_tube(right, MAG, False), "tube_track_r.png")
    save(face_tube(left, MAG, True), "tube_mag.png")
    save(face_tube(right, CYAN, True), "tube_cyan.png")
    save(led_seg(8, 6, np.array([0.2, 1.0, 0.6])), "led_green.png")
    save(led_seg(8, 6, AMBER), "led_amber.png")
    save(vu_strip(56, 9), "vu_fill.png")
    save(rail(448, 6, False), "rail_track.png")
    save(rail(448, 6, True), "rail_fill.png")
    save(speaker_glow(40), "speaker_glow.png")
    save(no_cover(), "no_cover.png")
    save(record_face(), "record_face.png")
    total = sum(w * h for _, w, h, _ in PICTURES)
    for name, w, h, sheet in PICTURES:
        print("  %-18s %3d x %3d  %s" % (name, w, h, sheet or ""))
    print("  %d pictures, %d px total" % (len(PICTURES), total))
    layout(vbox, abox, fbox)


if __name__ == "__main__":
    main()
