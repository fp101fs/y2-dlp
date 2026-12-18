#!/usr/bin/env python3
"""WALKER // UNIT-07: a Now Playing skin set in one pre-rendered 3D room.

The robot is "Walking robot" by komov (Sketchfab), CC-BY-4.0:
https://sketchfab.com/3d-models/walking-robot-bcc389f59ac747eeb7bf377c21b24d78

Like Neo-Tokyo Jukebox, everything is seen through ONE camera: a test bay where
the robot walks on a slat treadmill, the album cover shows on a monitor hung
from the right wall (Reborn maps the cover onto the monitor's projected corners,
`"corners"`), and a console in the foreground carries the song's title, the
time and the progress strip. The camera does not pitch (a shifted lens, as in
architectural photography), so the back wall and the console's face are
parallel to the screen and Reborn's flat text sits on them in true perspective.

The robot (gltf_render.py: skinning, z-buffer, its textures and emissive glow)
is lit by the room's own lights, casts a soft contact shadow on the belt and is
mirrored in its polished slats. One stride of the model's walk (4.817 s to
6.183 s of its animation) is a seamless loop; it plays as 20 frames at 15 fps
(four panel refreshes each), the belt's slats moving exactly as fast as a
planted foot, so the robot walks rather than slides.

  python3 make_walker_images.py path/to/walking_robot.glb [skin folder]

Needs NumPy and Pillow.
"""

from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gltf_render import Model, Pose, raster, skinned_meshes, to_image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Desktop/walking_robot.glb")
SKIN = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "..", "skins", "walker")
IMAGES = os.path.join(SKIN, "images")
os.makedirs(IMAGES, exist_ok=True)

W, H = 480, 360
SS = 3                                   # supersampling of the room and the sprites

# ---------------------------------------------------------------- the walk
T0, STRIDE = 4.817, 1.3667               # one stride of the animation that loops seamlessly
FRAMES = 20                              # 20 frames at 15 fps: 1.333 s a loop, 4 refreshes a frame
FPS = 15
COLS, ROWS = 2, 1                        # frames in a sheet (a sheet keeps to 480 x 360); FRAMES / (COLS * ROWS) sheets
SHEETS = FRAMES // (COLS * ROWS)
SLATS_PER_LOOP = 4                       # the belt moves this many slats a loop
BELT_FRAMES = FRAMES // SLATS_PER_LOOP   # so its own sheet loops every 5 frames

# ---------------------------------------------------------------- the camera
# World: model units, x right, y up, z toward the camera. The belt's top is y = 0.
EYE = np.array([4.0, 13.0, 50.0])
FOCAL = 470.0                            # pixels
CX, CY = 236.0, 128.0                    # principal point (the lens is shifted down)


def proj(p) -> tuple[float, float]:
    x, y, z = p
    d = EYE[2] - z
    return (CX + FOCAL * (x - EYE[0]) / d, CY - FOCAL * (y - EYE[1]) / d)


def ray(sx, sy):
    """Directions (unnormalised, z = -1) through screen points."""
    return (sx - CX) / FOCAL, -(sy - CY) / FOCAL


VIEW = np.eye(4)
VIEW[:3, 3] = -EYE                       # looks down -z, no rotation

# ---------------------------------------------------------------- the room
FLOOR = -1.6                             # the treadmill's deck stands this high
CEIL = 34.0
BACK = -34.0                             # back wall z
LEFT, RIGHT = -40.0, 34.0                # side walls x

ROBOT_AT = np.array([-5.5, 0.0, -5.0])
YAW = math.radians(-50)                  # the robot faces left and a little toward the camera
FWD = np.array([math.sin(YAW), 0.0, math.cos(YAW)])
SIDE = np.array([math.cos(YAW), 0.0, -math.sin(YAW)])
BELT_HALF_L, BELT_HALF_W = 11.5, 6.0

# Lights: a ceiling panel above the treadmill, the monitor's cyan glow, an amber
# work lamp at the back left.
CEILING_LIGHT = np.array([-3.5, CEIL - 0.5, 1.0])
MONITOR_C = np.array([17.5, 15.0, -9.0])
MON_YAW = math.radians(-38)              # the monitor turns toward the robot and the camera
MON_HALF = 8.4                           # half the side of its picture
AMBER_LAMP = np.array([-30.0, 20.0, -30.0])

ORANGE = np.array([1.0, 0.54, 0.24])
CYAN = np.array([0.24, 0.88, 1.0])
WHITE = np.array([1.0, 1.0, 1.0])

LAMPS = (  # position, colour, strength, a downlight
    (CEILING_LIGHT, np.array([1.0, 0.97, 0.92]), 1400.0, True),
    (MONITOR_C + np.array([-3.0, 0, 3.0]), np.array([0.24, 0.88, 1.0]), 160.0, False),
    (AMBER_LAMP, np.array([1.0, 0.54, 0.24]), 260.0, False),
)

LIGHTS = {
    "key": (0.1, 0.95, 0.3),
    "key_color": (0.80, 0.82, 0.86),
    "ambient": (0.16, 0.17, 0.21),
    "rims": [((0.85, 0.25, -0.45), (0.25, 0.75, 1.0)), ((-0.8, 0.3, -0.5), (1.0, 0.55, 0.22))],
    "points": [(tuple(MONITOR_C), (0.18, 0.55, 0.7), 18.0)],
}


def mirror_lights(lights: dict) -> dict:
    """The lights as seen in the belt's mirror (y flipped)."""
    flip = lambda v: (v[0], -v[1], v[2])  # noqa: E731
    out = dict(lights)
    out["key"] = flip(lights["key"])
    out["rims"] = [(flip(d), c) for d, c in lights["rims"]]
    out["points"] = [(flip(p), c, r) for p, c, r in lights["points"]]
    return out


# ---------------------------------------------------------------- helpers
def save(img: Image.Image, name: str) -> str:
    img.save(os.path.join(IMAGES, name), optimize=True)
    return f"images/{name}"


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def poly_mask(pts, w, h, ox=0.0, oy=0.0, ss=SS) -> np.ndarray:
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).polygon([((x - ox) * ss, (y - oy) * ss) for x, y in pts], fill=255)
    return np.asarray(m, np.float32) / 255


def blur(a: np.ndarray, r: float) -> np.ndarray:
    if a.ndim == 3:
        return np.dstack([blur(a[..., k], r) for k in range(a.shape[2])])
    # three box blurs (running sums) come close to a Gaussian of radius r
    out = a.astype(np.float32)
    k = max(1, int(round(math.sqrt(12 * r * r / 3 + 1))))
    for axis in (0, 1):
        for _ in range(3):
            out = box1d(out, k, axis)
    return out


def box1d(a: np.ndarray, k: int, axis: int) -> np.ndarray:
    lo, hi = k // 2, k - 1 - k // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (lo + 1, hi)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
    n = a.shape[axis]
    upper = np.take(c, np.arange(k, k + n), axis=axis)
    lower = np.take(c, np.arange(0, n), axis=axis)
    return ((upper - lower) / k).astype(np.float32)


def belt_corners(lift=0.0):
    c = ROBOT_AT + np.array([0, lift, 0])
    return [c + FWD * a * BELT_HALF_L + SIDE * b * BELT_HALF_W for a, b in ((1, -1), (1, 1), (-1, 1), (-1, -1))]


def monitor_corners():
    """The monitor's picture: top-left, top-right, bottom-right, bottom-left in the world."""
    right = np.array([math.cos(MON_YAW), 0.0, -math.sin(MON_YAW)])
    up = np.array([0.0, 1.0, 0.0])
    c = MONITOR_C
    return [c - right * MON_HALF + up * MON_HALF, c + right * MON_HALF + up * MON_HALF,
            c + right * MON_HALF - up * MON_HALF, c - right * MON_HALF - up * MON_HALF]


# ---------------------------------------------------------------- the room picture
def room() -> Image.Image:
    """The whole lit room, opaque, 480 x 360: ray-cast walls, floor and ceiling, then the
    fixtures painted in depth order."""
    w, h = W * SS, H * SS
    gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)
    sx, sy = (gx + 0.5) / SS, (gy + 0.5) / SS
    dx, dy = ray(sx, sy)
    dz = -np.ones_like(dx)
    big = np.float32(1e9)
    hits = []
    # planes: (t, which)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_floor = np.where(dy < 0, (FLOOR - EYE[1]) / dy, big)
        t_ceil = np.where(dy > 0, (CEIL - EYE[1]) / dy, big)
        t_back = (EYE[2] - BACK) * np.ones_like(dx)
        t_left = np.where(dx < 0, (LEFT - EYE[0]) / dx, big)
        t_right = np.where(dx > 0, (RIGHT - EYE[0]) / dx, big)
    ts = np.stack([t_floor, t_ceil, t_back, t_left, t_right])
    which = ts.argmin(0)
    t = ts.min(0)
    px, py, pz = EYE[0] + dx * t, EYE[1] + dy * t, EYE[2] + dz * t
    col = np.zeros((h, w, 3), np.float32)
    emit = np.zeros((h, w, 3), np.float32)

    def lit(px, py, pz, n):
        """Diffuse light at points with normal n (3-tuple of arrays or constants)."""
        out = np.zeros(px.shape + (3,), np.float32) + np.array([0.03, 0.033, 0.045], np.float32)
        for L, c, k, spot in LAMPS:
            lx, ly, lz = L[0] - px, L[1] - py, L[2] - pz
            d2 = lx * lx + ly * ly + lz * lz
            d = np.sqrt(d2)
            cos = np.clip((lx * n[0] + ly * n[1] + lz * n[2]) / d, 0, 1)
            if spot:
                cone = smooth(0.62, 0.9, ly / d)       # a downlight: a pool, dark beyond
                cos = cos * (0.08 + 0.92 * cone)
            out += (c * (k * cos / (d2 + 60.0))[..., None]).astype(np.float32)
        return out

    # floor: dark polished concrete in large tiles
    m = which == 0
    fx, fz = px[m], pz[m]
    tile = 9.0
    gxl = np.abs(((fx / tile) % 1) - 0.5) * 2
    gzl = np.abs(((fz / tile) % 1) - 0.5) * 2
    seam = np.maximum(smooth(0.965, 0.99, gxl), smooth(0.965, 0.99, gzl))
    rng = np.random.default_rng(3)
    base = np.array([0.085, 0.09, 0.105]) * (1 - 0.45 * seam)[:, None]
    col[m] = base * lit(fx, np.full_like(fx, FLOOR), fz, (0, 1, 0)) * 2.2
    # ceiling: dark with the light panel
    m = which == 1
    cx_, cz_ = px[m], pz[m]
    panel = (np.abs(cx_ - CEILING_LIGHT[0]) < 7) & (np.abs(cz_ - CEILING_LIGHT[2]) < 4)
    col[m] = np.array([0.06, 0.065, 0.08]) * lit(cx_, np.full_like(cx_, CEIL), cz_, (0, -1, 0)) * 1.5
    e = np.zeros((m.sum(), 3), np.float32)
    e[panel] = np.array([1.0, 1.0, 1.05])
    emit[m] = e
    # beams across the ceiling
    beam = (np.abs(((cz_ + 2) / 14) % 1 - 0.5) > 0.45)
    col[m] = np.where(beam[:, None], col[m] * 0.5, col[m])
    # back wall: panels, a cyan strip at its foot, the bay's lettering
    m = which == 2
    bx, by = px[m], py[m]
    pan_x = np.abs(((bx + 3) / 12) % 1 - 0.5) * 2
    pan_y = np.abs(((by - FLOOR) / 11) % 1 - 0.5) * 2
    pseam = np.maximum(smooth(0.96, 0.985, pan_x), smooth(0.95, 0.98, pan_y))
    wall = np.array([0.15, 0.16, 0.19]) * (1 - 0.5 * pseam)[:, None]
    col[m] = wall * lit(bx, by, np.full_like(bx, BACK), (0, 0, 1)) * 1.3
    strip = (by > FLOOR + 1.0) & (by < FLOOR + 1.6)
    e = np.zeros((m.sum(), 3), np.float32)
    e[strip] = CYAN * 0.9
    emit[m] = e
    # side walls
    for k, xw, nx in ((3, LEFT, 1), (4, RIGHT, -1)):
        m = which == k
        sz, sy_ = pz[m], py[m]
        pan_z = np.abs(((sz + 1) / 12) % 1 - 0.5) * 2
        pan_y = np.abs(((sy_ - FLOOR) / 11) % 1 - 0.5) * 2
        pseam = np.maximum(smooth(0.96, 0.985, pan_z), smooth(0.95, 0.98, pan_y))
        wall = np.array([0.14, 0.15, 0.18]) * (1 - 0.5 * pseam)[:, None]
        col[m] = wall * lit(np.full_like(sz, xw), sy_, sz, (nx, 0, 0)) * 1.3
        strip = (sy_ > FLOOR + 1.0) & (sy_ < FLOOR + 1.6)
        e = np.zeros((m.sum(), 3), np.float32)
        e[strip] = (ORANGE if k == 3 else CYAN) * 0.8
        emit[m] = e
    img = Canvas(col + emit, emit)
    fixtures(img)
    floor_reflection(img, which == 0, px, pz, dx, dy)
    return img.image()


class Canvas:
    """A float picture of the room at SS (colour + the light it gives off, for the floor's
    reflection) that fixtures are painted onto."""

    def __init__(self, col, emit):
        self.c = col
        self.e = emit

    def paint(self, mask, color, alpha=1.0, glow=0.0):
        a = (mask * alpha)[..., None]
        color = np.asarray(color, np.float32)
        self.c = self.c * (1 - a) + color * a
        self.e = self.e * (1 - a) + color * glow * a

    def add(self, mask, color, k=1.0, to_emit=True):
        v = np.asarray(color, np.float32) * (mask * k)[..., None]
        self.c = self.c + v
        if to_emit:
            self.e = self.e + v

    def image(self) -> Image.Image:
        c = np.clip(self.c, 0, None)
        c = 1 - np.exp(-c * 1.6)                 # a soft film shoulder for the lights
        c = c / (1 - math.exp(-1.6))
        rgb = (np.clip(c, 0, 1) * 255 + 0.5).astype(np.uint8)
        return Image.fromarray(rgb, "RGB").resize((W, H), Image.LANCZOS).convert("RGBA")


def quad(pts3):
    return [proj(p) for p in pts3]


def box_faces(c, ex, ey, ez, yaw=0.0):
    """The faces of a box centred at c with half-extents, turned by yaw; each face with its
    outward normal, far faces first."""
    r = np.array([math.cos(yaw), 0, -math.sin(yaw)])
    f = np.array([math.sin(yaw), 0, math.cos(yaw)])
    u = np.array([0, 1.0, 0])
    v = lambda a, b, cc: c + r * a * ex + u * b * ey + f * cc * ez  # noqa: E731
    faces = [
        ([v(-1, 1, -1), v(1, 1, -1), v(1, 1, 1), v(-1, 1, 1)], u),           # top
        ([v(-1, -1, 1), v(1, -1, 1), v(1, 1, 1), v(-1, 1, 1)], f),           # front
        ([v(-1, -1, -1), v(1, -1, -1), v(1, 1, -1), v(-1, 1, -1)], -f),      # back
        ([v(1, -1, -1), v(1, -1, 1), v(1, 1, 1), v(1, 1, -1)], r),           # right
        ([v(-1, -1, -1), v(-1, -1, 1), v(-1, 1, 1), v(-1, 1, -1)], -r),      # left
    ]
    out = []
    for pts, n in faces:
        mid = sum(pts) / 4
        if np.dot(n, EYE - mid) > 0:
            out.append((pts, n))
    return out


def shade(n, p, base):
    """Flat light on a face: the room's lights by direction, distance and colour."""
    n = np.asarray(n, float) / np.linalg.norm(n)
    out = np.array([0.03, 0.033, 0.045]) * 1.0
    for L, c, k, spot in LAMPS:
        d = L - p
        d2 = float(d @ d)
        cos = max(0.0, float(n @ d) / math.sqrt(d2))
        if spot:
            cos *= 0.08 + 0.92 * float(smooth(0.62, 0.9, d[1] / math.sqrt(d2)))
        out = out + c * k * cos / (d2 + 60.0)
    return np.asarray(base) * out * 2.2


def draw_box(cv, c, ex, ey, ez, base, yaw=0.0, edge=None):
    for pts, n in box_faces(np.asarray(c, float), ex, ey, ez, yaw):
        q = quad(pts)
        cv.paint(poly_mask(q, W, H), shade(n, sum(pts) / 4, base))
        if edge is not None:
            m = Image.new("L", (W * SS, H * SS), 0)
            ImageDraw.Draw(m).line([(x * SS, y * SS) for x, y in q + [q[0]]], fill=255, width=SS)
            cv.add(np.asarray(m, np.float32) / 255, edge, 0.35, to_emit=False)


def fixtures(cv: Canvas) -> None:
    """Everything standing in the room, far to near."""
    # a tool rack against the back wall, left
    draw_box(cv, (-27, 6, BACK + 2.2), 6.5, 7.6, 2.0, (0.22, 0.20, 0.18))
    for k in range(3):
        y = 1.0 + k * 5.0
        draw_box(cv, (-27, y, BACK + 3.6), 6.0, 0.25, 0.6, (0.5, 0.45, 0.35))
    # the amber work lamp's glow
    lx, ly = proj(AMBER_LAMP)
    glow = np.zeros((H * SS, W * SS), np.float32)
    g = Image.new("L", (W * SS, H * SS), 0)
    ImageDraw.Draw(g).ellipse(((lx - 6) * SS, (ly - 6) * SS, (lx + 6) * SS, (ly + 6) * SS), fill=255)
    glow = np.asarray(g, np.float32) / 255
    cv.add(blur(glow, 10 * SS), ORANGE, 1.6)
    cv.add(glow, ORANGE * 1.2 + 0.3, 1.0)
    # the bay's lettering on the back wall: a lit sign
    sign = [np.array([-8.0, 25.0, BACK + 0.2]), np.array([10.0, 25.0, BACK + 0.2]),
            np.array([10.0, 21.0, BACK + 0.2]), np.array([-8.0, 21.0, BACK + 0.2])]
    q = quad(sign)
    cv.paint(poly_mask(q, W, H), (0.035, 0.04, 0.05))
    m = Image.new("L", (W * SS, H * SS), 0)
    ImageDraw.Draw(m).line([(x * SS, y * SS) for x, y in q + [q[0]]], fill=255, width=SS)
    cv.add(blur(np.asarray(m, np.float32) / 255, 1.2 * SS), ORANGE, 2.2)
    # cable tray along the right wall
    draw_box(cv, (RIGHT - 1.0, 27.0, -6.0), 1.0, 0.6, 26.0, (0.25, 0.26, 0.3))
    # the monitor: an arm from the right wall, a housing, a lit bezel (the picture itself is
    # Reborn's: the cover, mapped onto these corners)
    arm_a = np.array([RIGHT - 0.4, 15.0, -14.0])
    draw_box(cv, (RIGHT - 0.6, 15.0, -14.0), 0.6, 2.4, 2.4, (0.3, 0.31, 0.34))
    mid = (arm_a + MONITOR_C) / 2
    draw_box(cv, mid, float(np.linalg.norm(arm_a - MONITOR_C)) / 2, 0.55, 0.55, (0.36, 0.37, 0.4),
             yaw=math.atan2(-(arm_a - MONITOR_C)[2], (arm_a - MONITOR_C)[0]))
    back = MONITOR_C - np.array([math.sin(MON_YAW), 0, math.cos(MON_YAW)]) * 0.9
    draw_box(cv, back, MON_HALF + 1.1, MON_HALF + 1.1, 0.8, (0.05, 0.05, 0.06), yaw=MON_YAW,
             edge=CYAN * 0.6)
    corners = monitor_corners()
    q = quad(corners)
    scr = poly_mask(q, W, H)
    # light the picture spills on the wall behind and around
    cv.add(blur(scr, 16 * SS), CYAN * 0.45 + 0.08, 0.7)
    cv.paint(scr, (0.0, 0.0, 0.0))
    cv.e = cv.e + (blur(scr, 3 * SS) * 1.4)[..., None] * (CYAN * 0.5 + 0.35)
    # the treadmill: deck, side rails with LED strips, end rollers, the control post
    deck_c = ROBOT_AT + np.array([0, (FLOOR - 0.0) / 2 - 0.05, 0])
    deck_half_y = (0.0 - FLOOR) / 2 + 0.05
    draw_box(cv, deck_c, BELT_HALF_W + 1.3, deck_half_y, BELT_HALF_L + 1.6, (0.12, 0.125, 0.14), yaw=YAW)
    # the post at the treadmill's front end with its little screen
    post = ROBOT_AT + FWD * (BELT_HALF_L + 0.8) + SIDE * (BELT_HALF_W + 0.2) + np.array([0, 4.0, 0])
    draw_box(cv, post, 0.55, 5.6, 0.55, (0.3, 0.3, 0.33), yaw=YAW)
    head = post + np.array([0, 5.8, 0])
    draw_box(cv, head, 1.9, 1.2, 0.5, (0.12, 0.12, 0.14), yaw=YAW, edge=ORANGE)
    # rails along both sides of the belt (the near one is drawn over the robot: rail.png)
    for s in (-1,):
        a = ROBOT_AT + SIDE * s * (BELT_HALF_W + 0.6) + FWD * 0
        draw_box(cv, a + np.array([0, 0.35, 0]), 0.55, 0.45, BELT_HALF_L + 1.2, (0.16, 0.165, 0.18),
                 yaw=YAW)
        led = [a + SIDE * s * 0.56 + FWD * k * (BELT_HALF_L + 1.0) + np.array([0, 0.15, 0]) for k in (-1, 1)]
        pa, pb = proj(led[0]), proj(led[1])
        m = Image.new("L", (W * SS, H * SS), 0)
        ImageDraw.Draw(m).line([(pa[0] * SS, pa[1] * SS), (pb[0] * SS, pb[1] * SS)], fill=255, width=SS)
        lm = np.asarray(m, np.float32) / 255
        cv.add(blur(lm, 2.5 * SS), CYAN, 1.2)
        cv.add(lm, CYAN * 0.8 + 0.3, 1.0)
    # the belt's bed (the slats themselves are belt.png); a dark recess
    cv.paint(poly_mask(quad(belt_corners(0.0)), W, H), (0.02, 0.02, 0.025))
    # the console in the foreground: its top edge and its face (Reborn writes on the face)
    top = [np.array([-60.0, 4.6, 33.0]), np.array([60.0, 4.6, 33.0]),
           np.array([60.0, 4.6, 36.0]), np.array([-60.0, 4.6, 36.0])]
    cv.paint(poly_mask(quad(top), W, H), shade((0, 1, 0), np.array([0, 4.6, 34.0]), (0.5, 0.52, 0.56)))
    face = [np.array([-60.0, 4.6, 36.0]), np.array([60.0, 4.6, 36.0]),
            np.array([60.0, -10.0, 36.0]), np.array([-60.0, -10.0, 36.0])]
    fq = quad(face)
    cv.paint(poly_mask(fq, W, H), (0.055, 0.06, 0.07))
    # brushed lines on the face
    yy = np.arange(H * SS)[:, None] / SS
    fm = poly_mask(fq, W, H)
    brush = (np.random.default_rng(5).random((H * SS, 1)) * 0.02).astype(np.float32)
    cv.c = cv.c + (fm * (brush[:, 0:1] + 0 * yy))[..., None] * 1.0
    # the glass display inset in the face
    disp = (8.0, 296.0, 472.0, 356.0)
    dm = np.zeros((H * SS, W * SS), np.float32)
    g = Image.new("L", (W * SS, H * SS), 0)
    ImageDraw.Draw(g).rounded_rectangle([v * SS for v in disp], radius=6 * SS, fill=255)
    dm = np.asarray(g, np.float32) / 255
    cv.paint(dm, (0.015, 0.02, 0.028))
    ed = Image.new("L", (W * SS, H * SS), 0)
    ImageDraw.Draw(ed).rounded_rectangle([v * SS for v in disp], radius=6 * SS, outline=255, width=SS)
    cv.add(np.asarray(ed, np.float32) / 255, CYAN * 0.5, 0.5, to_emit=False)
    # the glass's sheen
    sheen = dm * smooth(296, 330, yy) * (1 - smooth(300, 356, yy)) * 0.04
    cv.c = cv.c + sheen[..., None]


def floor_reflection(cv: Canvas, floor_mask, px, pz, dx, dy) -> None:
    """The lights mirrored in the polished floor: what gives off light, flipped about the floor's
    line and blurred by its roughness, faded with the angle."""
    e = cv.e
    h, w = floor_mask.shape
    out = np.zeros_like(e)
    # For a floor point, the reflected ray rises at the same angle; find where it meets the room
    # by mirroring the eye below the floor and projecting.
    ys, xs = np.nonzero(floor_mask)
    fx, fz = px[floor_mask], pz[floor_mask]
    mirror_eye = np.array([EYE[0], 2 * FLOOR - EYE[1], EYE[2]])
    # sample the emissive picture along the mirrored ray at its far hit: approximate by the
    # screen position of the point mirrored across the floor plane at the same direction.
    d = np.stack([fx - mirror_eye[0], np.full_like(fx, FLOOR) - mirror_eye[1], fz - mirror_eye[2]], 1)
    # march to the walls
    best = np.full(len(fx), 1e9)
    for t_plane, axis, val in ((None, 2, BACK), (None, 0, LEFT), (None, 0, RIGHT), (None, 1, CEIL)):
        with np.errstate(divide="ignore", invalid="ignore"):
            tt = (val - mirror_eye[axis]) / d[:, axis]
        tt = np.where(tt > 1, tt, 1e9)
        best = np.minimum(best, tt)
    hit = mirror_eye + d * best[:, None]
    hit[:, 1] = 2 * FLOOR - hit[:, 1]           # back to the real room
    hx = CX + FOCAL * (hit[:, 0] - EYE[0]) / (EYE[2] - hit[:, 2])
    hy = CY - FOCAL * (hit[:, 1] - EYE[1]) / (EYE[2] - hit[:, 2])
    eb = blur(e, 2.0 * SS)
    ix = np.clip((hx * SS).astype(int), 0, w - 1)
    iy = np.clip((hy * SS).astype(int), 0, h - 1)
    inside = (hx >= 0) & (hx < W) & (hy >= 0) & (hy < H)
    vals = eb[iy, ix] * inside[:, None]
    out[ys, xs] = vals
    # closer reflections are sharper; overall soft
    out = blur(out, 2.5 * SS)
    fres = 0.22
    cv.c = cv.c + out * fres * floor_mask[..., None]


# ---------------------------------------------------------------- the robot
def robot_meshes(m: Model, pose: Pose, t: float) -> list[dict]:
    rot = np.array([[math.cos(YAW), 0, math.sin(YAW)], [0, 1, 0], [-math.sin(YAW), 0, math.cos(YAW)]])
    out = []
    for mesh in skinned_meshes(m, pose, t):
        P = (mesh["P"] + np.array([0.0, 7.86, 0.0])) @ rot.T + ROBOT_AT
        N = mesh["N"] @ rot.T
        out.append(dict(mesh, P=P, N=N))
    return out


def mirrored(meshes):
    return [dict(x, P=x["P"] * np.array([1, -1, 1]), N=x["N"] * np.array([1, -1, 1])) for x in meshes]


def shadow_meshes(meshes, light):
    out = []
    for x in meshes:
        P = x["P"]
        k = (light[1] - 0.02) / np.maximum(light[1] - P[:, 1], 1e-3)
        S = light + (P - light) * k[:, None]
        out.append(dict(x, P=S))
    return out


def sprite_box(m: Model, pose: Pose):
    """The screen box every frame of the robot (and its shadow and mirror image on the belt) fits."""
    xs, ys = [], []
    for k in range(FRAMES):
        P = np.vstack([x["P"] for x in robot_meshes(m, pose, T0 + STRIDE * k / FRAMES)])
        for p in P[::7]:
            sx, sy = proj(p)
            xs.append(sx)
            ys.append(sy)
    x0, x1 = min(xs) - 6, max(xs) + 6
    y0, y1 = min(ys) - 4, max(ys) + 22
    return int(math.floor(x0)), int(math.floor(y0)), int(math.ceil(x1 - x0)), int(math.ceil(y1 - y0))


def frame(m: Model, pose: Pose, t: float, box) -> Image.Image:
    bx, by, bw, bh = box
    center = (CX - bx, CY - by)
    meshes = robot_meshes(m, pose, t)
    col, alp, _ = raster(m, meshes, VIEW, FOCAL, center, (bw, bh), LIGHTS, SS)
    rcol, ralp, _ = raster(m, mirrored(meshes), VIEW, FOCAL, center, (bw, bh), mirror_lights(LIGHTS), SS)
    sh_light = CEILING_LIGHT + np.array([0, 0, 6.0])
    _, salp, _ = raster(m, shadow_meshes(meshes, sh_light), VIEW, FOCAL, center, (bw, bh), LIGHTS, SS)
    # feet: a tight occlusion where they meet the slats
    near = [dict(x, F=x["F"][(x["P"][x["F"]][:, :, 1] < 1.2).all(1)]) for x in meshes]
    _, aalp, _ = raster(m, shadow_meshes(near, np.array([ROBOT_AT[0], 60.0, ROBOT_AT[2]])), VIEW, FOCAL,
                        center, (bw, bh), LIGHTS, SS)
    belt = poly_mask([proj(p) for p in belt_corners()], bw, bh, bx, by)
    # the mirror image, darker and softer, only on the belt; fades with its distance below the feet
    yy = np.arange(bh * SS)[:, None] / SS + by
    feet_y = max(proj(p)[1] for p in belt_corners()) - 12
    fade = 1 - smooth(feet_y - 40, feet_y + 26, yy)
    refl_a = blur(ralp, 0.8 * SS) * belt * 0.30 * fade
    refl_c = blur(rcol * ralp[..., None], 0.8 * SS) / np.maximum(blur(ralp, 0.8 * SS), 1e-3)[..., None]
    shadow = np.clip(blur(salp, 3.5 * SS) * 0.55 + blur(aalp, 1.2 * SS) * 0.5, 0, 0.8) * belt
    # compose: shadow (black), the mirror image over it, the robot over all
    c = np.zeros((bh * SS, bw * SS, 3), np.float32)
    a = shadow.copy()
    c = c * (1 - refl_a[..., None]) + refl_c * 0.8 * refl_a[..., None]
    a = a * (1 - refl_a) + refl_a
    c = c * (1 - alp[..., None]) + col * alp[..., None]
    a = a * (1 - alp) + alp
    straight = np.where(a[..., None] > 1e-4, c / np.maximum(a[..., None], 1e-4), 0)
    return to_image(straight, a, (bw, bh))


def belt_frames(box) -> list[Image.Image]:
    """The slats, moving backward under the robot: one slat's travel in BELT_FRAMES frames."""
    bx, by, bw, bh = box
    gy, gx = np.mgrid[0:bh * SS, 0:bw * SS].astype(np.float32)
    sx, sy = (gx + 0.5) / SS + bx, (gy + 0.5) / SS + by
    dx, dy = ray(sx, sy)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(dy < 0, (0.0 - EYE[1]) / dy, 0)
    px, pz = EYE[0] + dx * t, EYE[2] - t
    rel = np.stack([px - ROBOT_AT[0], pz - ROBOT_AT[2]], -1)
    along = rel[..., 0] * FWD[0] + rel[..., 1] * FWD[2]
    across = rel[..., 0] * SIDE[0] + rel[..., 1] * SIDE[2]
    mask = poly_mask([proj(p) for p in belt_corners()], bw, bh, bx, by)
    out = []
    # light on the belt: the ceiling panel's soft highlight and the monitor's cyan from the right
    d = np.sqrt((px - CEILING_LIGHT[0]) ** 2 + (pz - CEILING_LIGHT[2]) ** 2)
    key = 0.55 + 0.6 * np.exp(-(d / 12) ** 2)
    side_c = np.clip((across + BELT_HALF_W) / (2 * BELT_HALF_W), 0, 1)
    for k in range(BELT_FRAMES):
        shift = STRIPE * k / BELT_FRAMES
        u = ((along + shift) / STRIPE) % 1.0          # the belt runs backward (-FWD)
        seam = smooth(0.0, 0.06, u) * (1 - smooth(0.9, 1.0, u))
        edge_hi = np.exp(-((u - 0.08) / 0.035) ** 2)   # the slat's rounded front edge catches light
        base = np.array([0.075, 0.08, 0.09])[None, None] * (0.35 + 0.65 * seam)[..., None]
        c = base * key[..., None] * 1.6 + edge_hi[..., None] * np.array([0.22, 0.24, 0.27]) * key[..., None]
        c = c + (CYAN * 0.05)[None, None] * side_c[..., None]
        # the outermost bands of the belt in shadow under the rails
        rim = smooth(BELT_HALF_W - 0.9, BELT_HALF_W, np.abs(across))
        c = c * (1 - 0.6 * rim)[..., None]
        out.append(to_image(c, mask, (bw, bh)))
    return out


def rail_front(box) -> Image.Image:
    """The near rail, drawn over the robot's feet and the belt."""
    bx, by, bw, bh = box
    cv = Canvas(np.zeros((bh * SS, bw * SS, 3), np.float32), np.zeros((bh * SS, bw * SS, 3), np.float32))
    a = np.zeros((bh * SS, bw * SS), np.float32)
    s = 1
    c = ROBOT_AT + SIDE * s * (BELT_HALF_W + 0.6) + np.array([0, 0.35, 0])
    for pts, n in box_faces(c, 0.55, 0.45, BELT_HALF_L + 1.2, YAW):
        mk = poly_mask(quad(pts), bw, bh, bx, by)
        cv.paint(mk, shade(n, sum(pts) / 4, (0.16, 0.165, 0.18)))
        a = np.maximum(a, mk)
    led = [c + SIDE * 0.56 + FWD * k * (BELT_HALF_L + 1.0) - np.array([0, 0.2, 0]) for k in (-1, 1)]
    pa, pb = proj(led[0]), proj(led[1])
    lm = Image.new("L", (bw * SS, bh * SS), 0)
    ImageDraw.Draw(lm).line([((pa[0] - bx) * SS, (pa[1] - by) * SS), ((pb[0] - bx) * SS, (pb[1] - by) * SS)],
                            fill=255, width=SS)
    lm = np.asarray(lm, np.float32) / 255
    g = blur(lm, 2.0 * SS)
    cv.c = cv.c + (CYAN * 1.1)[None, None] * g[..., None] + (CYAN * 0.8 + 0.3)[None, None] * lm[..., None]
    a = np.clip(np.maximum(a, g * 0.9), 0, 1)
    straight = cv.c / np.maximum(a[..., None], 1e-3) * (a[..., None] > 0)
    return to_image(np.clip(straight, 0, 1), a, (bw, bh))


def no_cover() -> Image.Image:
    n, s = 150, 4
    img = Image.new("RGBA", (n * s, n * s), (11, 14, 20, 255))
    d = ImageDraw.Draw(img)
    for k in range(0, n * s, 12 * s):
        d.line((k, 0, k, n * s), fill=(22, 28, 40, 255), width=s)
        d.line((0, k, n * s, k), fill=(22, 28, 40, 255), width=s)
    c = n * s / 2
    d.ellipse((c - 34 * s, c - 34 * s, c + 34 * s, c + 34 * s), outline=(255, 138, 61, 255), width=3 * s)
    d.ellipse((c - 14 * s, c - 14 * s, c + 14 * s, c + 14 * s), fill=(61, 224, 255, 255))
    d.ellipse((c - 6 * s, c - 6 * s, c + 6 * s, c + 6 * s), fill=(11, 14, 20, 255))
    return img.resize((n, n), Image.LANCZOS)


# ---------------------------------------------------------------- skin.json
def skin_json(robot_box, belt_box, rail_box) -> dict:
    rx, ry, rw, rh = robot_box
    bx, by, bw, bh = belt_box
    lx, ly, lw, lh = rail_box
    mon = [[round(x, 1), round(y, 1)] for x, y in quad(monitor_corners())]
    # the lit sign on the back wall (fronto-parallel: flat text is in perspective there)
    sg = quad([np.array([-8.0, 25.0, BACK + 0.2]), np.array([10.0, 21.0, BACK + 0.2])])
    (sx0, sy0), (sx1, sy1) = sg
    top = [
        {"type": "image", "x": 0, "y": 0, "w": 480, "h": 360, "image": "bg"},
        {"type": "text", "x": round(sx0), "y": round(sy0) - 1, "w": round(sx1 - sx0), "h": round(sy1 - sy0) + 2,
         "text": "UNIT-07", "font": "S13", "color": "accent", "align": "center", "tracking": 2, "if": "!playing"},
        {"type": "text", "x": round(sx0), "y": round(sy0) - 1, "w": round(sx1 - sx0), "h": round(sy1 - sy0) + 2,
         "text": "GAIT TEST", "font": "S13", "color": "cyan", "align": "center", "tracking": 2, "if": "playing"},
        {"type": "text", "x": 300, "y": 4, "w": 100, "h": 18, "text": "{clock}", "font": "R13", "color": "muted",
         "align": "right", "if": "has_clock"},
        {"type": "indicators", "x": 468, "y": 6, "size": 14, "gap": 6, "color": "muted"},
    ]
    # the cover on the monitor, in perspective
    xs = [p[0] for p in mon]
    ys = [p[1] for p in mon]
    size = round(max(max(xs) - min(xs), max(ys) - min(ys)))
    scene = [
        {"type": "art", "x": round(min(xs)), "y": round(min(ys)), "size": min(size, 360), "source": "current",
         "corners": mon},
        {"type": "image", "x": bx, "y": by, "w": bw, "h": bh, "image": "belt_1", "frames": BELT_FRAMES,
         "rows": BELT_FRAMES, "fps": FPS, "if": "playing"},
        {"type": "image", "x": bx, "y": by, "w": bw, "h": bh, "image": "belt_still", "if": "!playing"},
        {"type": "image", "x": rx, "y": ry, "w": rw, "h": rh, "image": "walk_1", "frames": COLS * ROWS,
         "rows": ROWS, "fps": FPS, "then": [f"walk_{k}" for k in range(2, SHEETS + 1)], "if": "playing"},
        {"type": "image", "x": rx, "y": ry, "w": rw, "h": rh, "image": "robot_still", "if": "!playing"},
        {"type": "image", "x": lx, "y": ly, "w": lw, "h": lh, "image": "rail"},
    ]
    console = [
        {"type": "bar", "x": 0, "y": 288, "w": 480, "h": 3, "value": "progress", "track": "track",
         "fill": "accent", "knob": "cyan", "knob_radius": 3},
        {"type": "text", "x": 18, "y": 298, "w": 330, "h": 30, "text": "{title}", "font": "S25", "color": "text",
         "scroll": True},
        {"type": "text", "x": 18, "y": 328, "w": 300, "h": 20, "text": "{artist}", "font": "R15",
         "color": "muted"},
        {"type": "icon", "x": 324, "y": 332, "size": 14, "icon": "heart", "color": "accent", "if": "favorite"},
        {"type": "text", "x": 350, "y": 302, "w": 76, "h": 18, "text": "{elapsed}", "font": "R13", "color": "text",
         "align": "right"},
        {"type": "text", "x": 350, "y": 320, "w": 76, "h": 18, "text": "{remaining}", "font": "R13",
         "color": "dim", "align": "right"},
        {"type": "icon", "x": 352, "y": 340, "size": 12, "icon": "shuffle", "color": "accent", "if": "shuffle"},
        {"type": "icon", "x": 370, "y": 340, "size": 12, "icon": "repeat_mode", "color": "accent", "if": "repeat"},
        {"type": "icon", "x": 388, "y": 340, "size": 12, "icon": "eq", "color": "cyan", "if": "eq"},
        {"type": "text", "x": 300, "y": 338, "w": 126, "h": 16, "text": "{bitrate}", "font": "R13",
         "color": "dim", "align": "right", "if": "!shuffle&!repeat&!eq"},
    ]
    for i, (lvl, col) in enumerate((("level_bass", "accent"), ("level_mid", "cyan"), ("level_high", "text"))):
        x = 436 + i * 11
        console += [
            {"type": "bar", "x": x, "y": 303, "w": 7, "h": 46, "value": lvl, "vertical": True, "track": "track",
             "fill": col, "radius": 2, "if": "playing"},
            {"type": "rect", "x": x, "y": 303, "w": 7, "h": 46, "color": "track", "radius": 2, "if": "!playing"},
        ]

    def overlay(label: str, big: list[dict]) -> list[dict]:
        return [
            {"type": "rect", "x": 0, "y": 0, "w": 480, "h": 360, "color": "bg/80"},
            {"type": "rect", "x": 40, "y": 110, "w": 400, "h": 140, "color": "panel/94", "radius": 16},
            {"type": "rect", "x": 40, "y": 110, "w": 400, "h": 140, "color": "accent/50", "radius": 16, "stroke": 2},
            {"type": "text", "x": 64, "y": 188, "w": 240, "h": 16, "text": label, "font": "R13", "color": "muted",
             "tracking": 1},
            *big,
        ]

    images = {"bg": "images/bg.png"}
    images.update({f"walk_{k}": f"images/walk_{k}.png" for k in range(1, SHEETS + 1)})
    images.update(robot_still="images/robot_still.png", belt_1="images/belt_1.png",
                  belt_still="images/belt_still.png", rail="images/rail.png", no_cover="images/no_cover.png")
    return {
        "format": 1,
        "name": "WALKER // UNIT-07",
        "author": "Claude; robot model \"Walking robot\" by komov (Sketchfab, CC-BY-4.0)",
        "version": "2.0",
        "description": "A real 3D robot walks a treadmill in a lit test bay while the music plays and stands "
                       "still when paused; the cover shows on the bay's monitor.",
        "cover_shape": "square",
        "palette": {"bg": "#0B0E14", "text": "#EEF3FA", "muted": "#A3B1C4", "dim": "#6B7A8F",
                    "accent": "#FF8A3D", "track": "#1B2230"},
        "colors": {"cyan": "#3DE0FF", "panel": "#111722"},
        "images": images,
        "parts": {},
        "screens": {
            "now_playing": top + scene + console,
            "scrub": overlay("SEEK // GAIT TIMELINE", [
                {"type": "text", "x": 64, "y": 124, "w": 220, "h": 56, "text": "{elapsed}", "font": "L44",
                 "color": "text"},
                {"type": "text", "x": 284, "y": 124, "w": 132, "h": 56, "text": "{duration}", "font": "R17",
                 "color": "muted", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "progress", "track": "track",
                 "fill": "accent", "radius": 4, "knob": "cyan", "knob_radius": 6},
            ]),
            "keyboard": [{"type": "native", "part": "screen"},
                         {"type": "rect", "x": 0, "y": 0, "w": 480, "h": 32, "color": "bg"},
                         {"type": "rect", "x": 0, "y": 31, "w": 480, "h": 1, "color": "accent/40"},
                         {"type": "text", "x": 14, "y": 0, "w": 340, "h": 32, "text": "{sheet_title}", "font": "S13",
                          "color": "accent", "case": "upper", "tracking": 2},
                         {"type": "text", "x": 366, "y": 0, "w": 100, "h": 32, "text": "{clock}", "font": "R13",
                          "color": "muted", "align": "right", "if": "has_clock"}],
            "volume": overlay("OUTPUT LEVEL", [
                {"type": "icon", "x": 64, "y": 130, "size": 28, "icon": "speaker", "color": "accent"},
                {"type": "text", "x": 300, "y": 130, "w": 116, "h": 30, "text": "{volume}", "font": "S25",
                 "color": "text", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "volume", "track": "track",
                 "fill": "cyan", "radius": 4, "knob": "accent", "knob_radius": 6},
            ]),
        },
    }


def foot_speed(m: Model, pose: Pose) -> float:
    """World units a planted foot travels backward in one loop (the model walks in place)."""
    P0 = np.vstack([x["P"] for x in skinned_meshes(m, pose, T0)])
    low = P0[:, 1] < -6.5
    sel = np.where(low & (P0[:, 0] < 0))[0]
    zs = []
    for k in range(FRAMES + 1):
        P = np.vstack([x["P"] for x in skinned_meshes(m, pose, T0 + STRIDE * k / FRAMES)])
        zs.append((P[sel, 2].mean(), P[sel, 1].min()))
    # the steps while the foot is down (its lowest point within a hair of the floor)
    travel = [zs[k][0] - zs[k + 1][0] for k in range(FRAMES) if zs[k][1] < -7.7 and zs[k + 1][1] < -7.7]
    per_frame = float(np.median([d for d in travel if d > 0]))
    return per_frame * FRAMES


def on_screen(box):
    """A sprite's box clipped to the screen."""
    x, y, w, h = box
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    return x0, y0, x1 - x0, y1 - y0


def main() -> None:
    global STRIPE
    m = Model(MODEL)
    pose = Pose(m)
    STRIPE = foot_speed(m, pose) / SLATS_PER_LOOP
    print(f"belt {STRIPE * SLATS_PER_LOOP:.2f} units a loop, slats {STRIPE:.2f} apart")
    save(room(), "bg.png")
    rbox = sprite_box(m, pose)
    bel = [proj(p) for p in belt_corners()]
    bbox = (int(min(x for x, _ in bel)) - 1, int(min(y for _, y in bel)) - 1,
            int(math.ceil(max(x for x, _ in bel) - min(x for x, _ in bel))) + 3,
            int(math.ceil(max(y for _, y in bel) - min(y for _, y in bel))) + 3)
    rail_pts = []
    c = ROBOT_AT + SIDE * (BELT_HALF_W + 0.6) + np.array([0, 0.35, 0])
    for pts, _ in box_faces(c, 0.55, 0.45, BELT_HALF_L + 1.2, YAW):
        rail_pts += quad(pts)
    lbox = (int(min(x for x, _ in rail_pts)) - 8, int(min(y for _, y in rail_pts)) - 8,
            int(math.ceil(max(x for x, _ in rail_pts) - min(x for x, _ in rail_pts))) + 17,
            int(math.ceil(max(y for _, y in rail_pts) - min(y for _, y in rail_pts))) + 17)
    rbox, bbox, lbox = on_screen(rbox), on_screen(bbox), on_screen(lbox)
    print("robot", rbox, "belt", bbox, "rail", lbox)
    fr = []
    for k in range(FRAMES):
        fr.append(frame(m, pose, T0 + STRIDE * k / FRAMES, rbox))
        print(f"\rframe {k + 1}/{FRAMES}", end="", flush=True)
    print()
    per = COLS * ROWS
    _, _, fw, fh = rbox
    for s in range(SHEETS):
        sheet = Image.new("RGBA", (fw * COLS, fh * ROWS), (0, 0, 0, 0))
        for i, f in enumerate(fr[s * per:(s + 1) * per]):
            sheet.paste(f, ((i % COLS) * fw, (i // COLS) * fh))
        save(sheet, f"walk_{s + 1}.png")
    save(fr[0], "robot_still.png")
    bf = belt_frames(bbox)
    _, _, bw, bh = bbox
    sheet = Image.new("RGBA", (bw, bh * BELT_FRAMES), (0, 0, 0, 0))   # one column: 480 wide at most
    for i, f in enumerate(bf):
        sheet.paste(f, (0, i * bh))
    save(sheet, "belt_1.png")
    save(bf[0], "belt_still.png")
    save(rail_front(lbox), "rail.png")
    save(no_cover(), "no_cover.png")
    for old in os.listdir(IMAGES):
        if old in ("pad.png",) or (old.startswith("walk_") and int(old[5:-4]) > SHEETS):
            os.remove(os.path.join(IMAGES, old))
    with open(os.path.join(SKIN, "skin.json"), "w") as f:
        json.dump(skin_json(rbox, bbox, lbox), f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(SKIN, "CREDITS.txt"), "w") as f:
        f.write('This work is based on "Walking robot" '
                "(https://sketchfab.com/3d-models/walking-robot-bcc389f59ac747eeb7bf377c21b24d78) by komov "
                "(https://sketchfab.com/komov) licensed under CC-BY-4.0 "
                "(http://creativecommons.org/licenses/by/4.0/).\n"
                "Rendered into a room and sprite sheets by Y2Reborn/tools/assets/make_walker_images.py.\n")
    print(f"{FRAMES} frames at {FPS} fps, loop {FRAMES / FPS:.3f} s (stride {STRIDE:.3f} s)")


STRIPE = 1.9

if __name__ == "__main__":
    main()
