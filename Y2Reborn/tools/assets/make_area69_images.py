#!/usr/bin/env python3
"""AREA 69 // CONTAINMENT: a dark, creepy Now Playing skin with a live 3D alien.

The alien is "Alien" by Willy Decarpentrie (Sketchfab), CC-BY-4.0:
https://sketchfab.com/3d-models/alien-c8da20ee647b4bda8b164d442b13ab4a

A pre-rendered containment lab, green-black haze and scanlines, a lit specimen
tank in the lower right. In the tank the alien's head and neck (gltf_render.py:
skinning, a z-buffer, its textures; its occlusion map darkens the creases and
the orange of its eyes glows) turn and breathe through the model's whole idle,
"Take 001": 3.333 s, which ends where it starts, so 30 frames at 9 fps loop
without a seam. The frame's bottom edge is the screen's, cutting the neck above
the shoulders, so the model's cut-off base never shows.

The sheets run on the play clock (`"clock": "playing"`): the alien moves only
while a song plays, stops on its frame when paused and goes on from it.

Title, artist, album, the time and the progress strip sit on the left.

  /usr/bin/python3 make_area69_images.py path/to/alien.glb [skin folder]

Needs NumPy and Pillow.
"""

from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gltf_render import Model, Pose, look_at, raster, skinned_meshes, to_image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Desktop/alien.glb")
SKIN = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "..", "skins", "area69")
IMAGES = os.path.join(SKIN, "images")
os.makedirs(IMAGES, exist_ok=True)

W, H = 480, 360
SS = 3                                   # supersampling

# ---------------------------------------------------------------- the loop
# The idle is 3.333 s and its last pose is its first. 30 frames at 9 fps play it at its own speed.
FRAMES = 30
COLS, ROWS = 3, 2                        # frames in a sheet: 480 x 320, so the room and five sheets
SHEETS = FRAMES // (COLS * ROWS)         # fill the 1024 x 1024 skin atlas in three shelves
FPS = 9                                  # 30 frames of the 3.333 s idle
FW = FH = 160                            # one frame
BUST = (W - FW, H - FH, FW, FH)          # lower right, its bottom edge the screen's

# ---------------------------------------------------------------- the camera
# Model units (the bust stands 217 high, its base at y = 0, facing +z). A camera a little below the
# eyes and to the alien's left: it looks down at the viewer and across at the text.
EYE = np.array([230.0, 120.0, 430.0])
TARGET = np.array([-10.0, 128.0, 10.0])
VIEW = look_at(EYE, TARGET)
NECK_CUT = 52.0                          # model height the frame's bottom edge crosses the neck at
TOP_ROOM = 20                            # pixels above the highest point of the head

# ---------------------------------------------------------------- colours
GREEN = np.array([0.30, 1.00, 0.42])
TOXIC = np.array([0.49, 1.00, 0.42])
BLOOD = np.array([1.00, 0.23, 0.18])
HAZE = np.array([0.05, 0.16, 0.08])

LIGHTS = {
    "key": (-0.55, -0.35, 0.75),         # the tank's floor light, from below and in front
    "key_color": (0.42, 0.78, 0.48),
    "ambient": (0.09, 0.14, 0.10),
    "rims": [((0.75, 0.35, -0.55), (0.35, 1.10, 0.50)),     # the tank's back glow
             ((-0.85, 0.20, -0.45), (0.55, 0.10, 0.08))],   # a red warning lamp, off to the left
    "points": [((40.0, 260.0, 160.0), (0.10, 0.22, 0.12), 160.0)],
}


def save(img: Image.Image, name: str) -> str:
    img.save(os.path.join(IMAGES, name), optimize=True)
    return f"images/{name}"


def blur(a: np.ndarray, r: float) -> np.ndarray:
    img = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
    return np.asarray(img.filter(ImageFilter.GaussianBlur(r)), np.float32) / 255


def scanlines(rgb: np.ndarray, y0: int) -> np.ndarray:
    """Darken every other screen row (`y0` is the picture's top row on the screen)."""
    rows = (np.arange(rgb.shape[0]) + y0) % 2 == 1
    out = rgb.copy()
    out[rows] *= 0.80
    return out


def grain(w: int, h: int, x0: int, y0: int) -> np.ndarray:
    """The same fixed grain under the room and the alien (by screen position), so frames don't
    flicker and the sprite's edge doesn't show."""
    rng = np.random.default_rng(69)
    full = rng.normal(0, 1, (H, W)).astype(np.float32)
    return full[y0:y0 + h, x0:x0 + w]


def font(size: int, bold: bool = True):
    for path in ("/System/Library/Fonts/Avenir Next Condensed.ttc",
                 "/System/Library/Fonts/HelveticaNeue.ttc",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, index=5 if "Condensed" in path and bold else 0)
            except OSError:
                try:
                    return ImageFont.truetype(path, size)
                except OSError:
                    pass
    return ImageFont.load_default()


# ---------------------------------------------------------------- the room
TANK_L, TANK_R = 330, 474                # the specimen tank's glass, screen x
TANK_TOP = 168                           # its lid's lower edge


def room() -> Image.Image:
    w, h = W * SS, H * SS
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32) / SS
    # The far wall: near black, a breath of green toward the floor.
    col = np.zeros((h, w, 3), np.float32)
    col += np.array([0.012, 0.022, 0.016])
    col += np.array([0.010, 0.030, 0.016]) * (ys / H)[..., None]
    # Wall panels: faint seams, the lower ones lit a little by the tank.
    seam = np.zeros((h, w), np.float32)
    seam = np.maximum(seam, (np.abs((ys - 20) % 54 - 27) > 26.2).astype(np.float32))
    seam = np.maximum(seam, (np.abs((xs + 30) % 96 - 48) > 47.2).astype(np.float32) * (ys > 20))
    col += seam[..., None] * np.array([0.020, 0.045, 0.028])
    # Rivets at the seams' corners.
    rv = ((np.abs((ys - 20) % 54 - 27) > 23) & (np.abs((xs + 30) % 96 - 48) > 44)
          & (np.abs((ys - 20) % 54 - 27) < 25.5)).astype(np.float32)
    col += rv[..., None] * np.array([0.015, 0.03, 0.02])
    # Low, slow haze.
    rng = np.random.default_rng(7)
    fog = rng.random((H // 6 + 1, W // 6 + 1)).astype(np.float32)
    fog = np.asarray(Image.fromarray((fog * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC),
                     np.float32) / 255
    fog = blur(fog, 14 * SS) * (0.4 + 0.6 * ys / H)
    col += fog[..., None] * HAZE * 0.9
    # The tank's glow, spilling onto the wall around it and the floor below.
    cx, cy = (TANK_L + TANK_R) / 2, 268
    d2 = ((xs - cx) / 120) ** 2 + ((ys - cy) / 150) ** 2
    col += np.exp(-d2 * 1.6)[..., None] * np.array([0.05, 0.22, 0.09])
    # The tank: a lit column of murky liquid behind the glass.
    inside = (xs > TANK_L) & (xs < TANK_R) & (ys > TANK_TOP)
    u = (xs - TANK_L) / (TANK_R - TANK_L)
    body = np.sin(np.clip(u, 0, 1) * math.pi) ** 0.7
    liquid = (np.array([0.04, 0.17, 0.07])[None, None] * (0.6 + 0.6 * body[..., None])
              + np.array([0.06, 0.20, 0.08]) * np.clip((ys - 250) / 110, 0, 1)[..., None])
    col = np.where(inside[..., None], liquid + fog[..., None] * np.array([0.03, 0.10, 0.05]), col)
    # Bubbles, still (the alien moves; the liquid only hangs).
    bub = Image.new("L", (w, h), 0)
    bd = ImageDraw.Draw(bub)
    brng = np.random.default_rng(69)
    for _ in range(46):
        bx = brng.uniform(TANK_L + 8, TANK_R - 8)
        by = brng.uniform(TANK_TOP + 10, H - 6)
        r = brng.uniform(0.8, 2.6)
        bd.ellipse(((bx - r) * SS, (by - r) * SS, (bx + r) * SS, (by + r) * SS), outline=255, width=SS)
    bub_a = np.asarray(bub, np.float32) / 255
    col += bub_a[..., None] * np.array([0.10, 0.32, 0.16])
    # The glass's edges and its highlights.
    for gx, k in ((TANK_L, 1.0), (TANK_R, 0.7)):
        edge = np.exp(-((xs - gx) / 1.6) ** 2) * (ys > TANK_TOP - 2)
        col += edge[..., None] * np.array([0.18, 0.55, 0.28]) * k
    hl = np.exp(-((xs - (TANK_L + 16)) / 3.0) ** 2) * (ys > TANK_TOP + 6) * 0.5
    hl += np.exp(-((xs - (TANK_R - 22)) / 1.5) ** 2) * (ys > TANK_TOP + 6) * 0.25
    col += hl[..., None] * np.array([0.30, 0.75, 0.45]) * (0.4 + 0.6 * (ys / H))[..., None]
    # The lid: a dark steel band with a slot of light below it.
    lid = (xs > TANK_L - 10) & (xs < TANK_R + 6) & (ys > TANK_TOP - 26) & (ys < TANK_TOP)
    steel = np.array([0.035, 0.05, 0.042]) + np.array([0.02, 0.03, 0.025]) * ((ys - (TANK_TOP - 26)) / 26)[..., None]
    col = np.where(lid[..., None], steel, col)
    slot = np.exp(-((ys - TANK_TOP - 1.5) / 1.2) ** 2) * (xs > TANK_L) * (xs < TANK_R)
    col += slot[..., None] * np.array([0.30, 0.95, 0.45])
    # Pipes from the lid up into the dark.
    for px, pw in ((TANK_L + 22, 7), (TANK_R - 34, 10)):
        pipe = (np.abs(xs - px) < pw / 2) & (ys < TANK_TOP - 26)
        shade = 1 - np.abs(xs - px) / (pw / 2)
        col = np.where(pipe[..., None], (np.array([0.03, 0.045, 0.038]) + np.array([0.04, 0.07, 0.05])
                                         * shade[..., None] ** 2), col)
    # The red warning lamp on the lid, and its glow.
    lx, ly = TANK_L + 4, TANK_TOP - 13
    lamp = np.exp(-(((xs - lx) ** 2 + (ys - ly) ** 2) / 4.0))
    lglow = np.exp(-(((xs - lx) ** 2 + (ys - ly) ** 2) / 900.0))
    col += lamp[..., None] * BLOOD * 1.4 + lglow[..., None] * BLOOD * 0.10
    # A strip of lit stencil on the lid.
    txt = Image.new("L", (w, h), 0)
    td = ImageDraw.Draw(txt)
    f = font(10 * SS)
    td.text(((TANK_L + 16) * SS, (TANK_TOP - 20) * SS), "SPECIMEN 069  //  LIVE",
            font=f, fill=255)
    ta = np.asarray(txt, np.float32) / 255
    col += ta[..., None] * np.array([0.16, 0.48, 0.24])
    # The big stencil on the wall behind the text, barely there.
    big = Image.new("L", (w, h), 0)
    bd = ImageDraw.Draw(big)
    bd.text((150 * SS, 18 * SS), "69", font=font(150 * SS), fill=255)
    ba = blur(np.asarray(big, np.float32) / 255, 1.2 * SS)
    col += ba[..., None] * np.array([0.012, 0.03, 0.018])
    # Darker on the left, where the text sits; a vignette.
    col *= (0.75 + 0.25 * np.clip((xs - 40) / 260, 0, 1))[..., None]
    v = 1 - 0.55 * (((xs / W - 0.62) ** 2) * 1.6 + ((ys / H - 0.55) ** 2) * 1.4)
    col *= np.clip(v, 0.35, 1)[..., None]
    img = Image.fromarray((np.clip(col, 0, 1) * 255 + 0.5).astype(np.uint8)).resize((W, H), Image.LANCZOS)
    arr = np.asarray(img, np.float32) / 255
    arr = arr + grain(W, H, 0, 0)[..., None] * 0.006
    arr = scanlines(arr, 0)
    return Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)).convert("RGBA")


# ---------------------------------------------------------------- the alien
def prepare(m: Model) -> None:
    """Fold the occlusion map into the diffuse, and make the orange of the eyes glow."""
    mat = m.j["materials"][0]
    ext = mat["extensions"]["KHR_materials_pbrSpecularGlossiness"]
    di = ext["diffuseTexture"]["index"]
    diff = m.texture(di)
    occ_i = (mat.get("occlusionTexture") or {}).get("index")
    if occ_i is not None:
        occ = m.texture(occ_i)
        if occ.shape[:2] != diff.shape[:2]:
            occ = np.asarray(Image.fromarray((occ * 255).astype(np.uint8)).resize(diff.shape[1::-1]),
                             np.float32) / 255
        diff = diff * (0.35 + 0.65 * occ[..., :1])
    # A little sicker: pull the skin toward grey-green.
    lum = diff.mean(2, keepdims=True)
    diff = diff * 0.75 + lum * np.array([0.85, 1.05, 0.85]) * 0.25
    m._images[di] = diff.astype(np.float32)
    r, g = diff[..., 0], diff[..., 1]
    eyes = np.clip((r - g * 1.25 - 0.08) * 3.0, 0, 1) * (r > 0.35)
    emis = np.dstack([eyes * 1.3, eyes * 0.30, eyes * 0.06]).astype(np.float32)
    m._images[9999] = emis
    mat["emissiveTexture"] = {"index": 9999}


def fit(m: Model, pose: Pose):
    """Focal length and principal point (frame pixels) that hold the head in the frame through the
    whole loop, the frame's bottom crossing the neck at NECK_CUT."""
    tops, xs0, xs1 = [], [], []
    for k in range(FRAMES):
        P = np.vstack([x["P"] for x in skinned_meshes(m, pose, pose.duration * k / FRAMES)])
        C = (VIEW[:3, :3] @ P.T).T + VIEW[:3, 3]
        u, v = C[:, 0] / -C[:, 2], C[:, 1] / -C[:, 2]
        keep = P[:, 1] > NECK_CUT - 20
        tops.append(v[keep].max())
        xs0.append(u[keep].min())
        xs1.append(u[keep].max())
    # The neck's front at the cut, as the camera sees it (the lowest point of the frame).
    P = np.vstack([x["P"] for x in skinned_meshes(m, pose, 0.0)])
    near = P[np.abs(P[:, 1] - NECK_CUT) < 6]
    C = (VIEW[:3, :3] @ near.T).T + VIEW[:3, 3]
    cut = float((C[:, 1] / -C[:, 2]).min())
    top = max(tops)
    f = (FH - TOP_ROOM) / (top - cut)
    cy = TOP_ROOM + f * top
    width = (max(xs1) - min(xs0)) * f
    # Centred a little right of the frame's middle; the frame's right edge is the screen's.
    cx = FW * 0.50 - f * (max(xs1) + min(xs0)) / 2
    print(f"focal {f:.1f}, head {width:.0f} px wide")
    return f, (cx, cy)


def frame(m: Model, pose: Pose, t: float, f: float, center) -> Image.Image:
    meshes = skinned_meshes(m, pose, t)
    color, alpha, depth = raster(m, meshes, VIEW, f, center, (FW, FH), LIGHTS, SS)
    # Haze in front of it, thicker toward the bottom of the tank; a green sheen.
    hh = color.shape[0]
    fogk = (0.10 + 0.18 * (np.arange(hh) / hh))[:, None, None]
    color = color * (1 - fogk) + HAZE * 1.6 * fogk
    img = to_image(np.clip(color, 0, 1), alpha, (FW, FH))
    arr = np.asarray(img, np.float32) / 255
    rgb, a = arr[..., :3], arr[..., 3:]
    rgb = rgb + grain(FW, FH, BUST[0], BUST[1])[..., None] * 0.006
    rgb = scanlines(rgb, BUST[1])
    # A faint glow round the silhouette, in the tank's green.
    glow = blur(a[..., 0], 3.0) * 0.35
    a2 = np.maximum(a[..., 0], glow)
    rgb = np.where(a > 0.01, rgb, np.array([0.20, 0.70, 0.32]))
    out = np.dstack([np.clip(rgb, 0, 1), a2])
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def no_cover() -> Image.Image:
    n, s = 48, 6
    img = Image.new("RGBA", (n * s, n * s), (6, 12, 8, 255))
    d = ImageDraw.Draw(img)
    for k in range(0, n * s, 6 * s):
        d.line((0, k, n * s, k), fill=(12, 26, 16, 255), width=s // 2)
    c = n * s / 2
    # An alien's head in outline: the skin's own sign for "no picture".
    d.ellipse((c - 14 * s, c - 17 * s, c + 14 * s, c + 9 * s), outline=(124, 255, 107, 255), width=2 * s)
    d.polygon([(c - 11 * s, c + 1 * s), (c, c + 17 * s), (c + 11 * s, c + 1 * s)], fill=(6, 12, 8, 255))
    d.line((c - 11 * s, c + 1 * s, c, c + 17 * s, c + 11 * s, c + 1 * s), fill=(124, 255, 107, 255),
           width=2 * s)
    for sx in (-1, 1):
        d.ellipse((c + sx * 7 * s - 5 * s, c - 6 * s, c + sx * 7 * s + 5 * s, c + 1 * s), fill=(255, 59, 47, 255))
    return img.resize((n, n), Image.LANCZOS)


# ---------------------------------------------------------------- skin.json
def skin_json() -> dict:
    bx, by, bw, bh = BUST
    top = [
        {"type": "image", "x": 0, "y": 0, "w": W, "h": H, "image": "bg"},
        {"type": "image", "x": bx, "y": by, "w": bw, "h": bh, "image": "alien_1", "frames": COLS * ROWS,
         "rows": ROWS, "fps": FPS, "clock": "playing",
         "then": [f"alien_{k}" for k in range(2, SHEETS + 1)]},
        {"type": "text", "x": 18, "y": 6, "w": 200, "h": 18, "text": "AREA 69", "font": "S13", "color": "accent",
         "tracking": 3},
        {"type": "text", "x": 92, "y": 6, "w": 200, "h": 18, "text": "// CONTAINMENT", "font": "R13",
         "color": "dim", "tracking": 1},
        {"type": "text", "x": 300, "y": 4, "w": 100, "h": 18, "text": "{clock}", "font": "R13", "color": "muted",
         "align": "right", "if": "has_clock"},
        {"type": "indicators", "x": 468, "y": 6, "size": 14, "gap": 6, "color": "muted"},
        {"type": "rect", "x": 18, "y": 28, "w": 290, "h": 1, "color": "accent/30"},
    ]
    left = [
        # The specimen's file photo: the cover in a thin green frame.
        {"type": "rect", "x": 17, "y": 41, "w": 94, "h": 94, "color": "accent/60", "stroke": 1},
        {"type": "art", "x": 18, "y": 42, "size": 92, "source": "current"},
        {"type": "text", "x": 124, "y": 44, "w": 184, "h": 16, "text": "SUBJECT AUDIO", "font": "R13",
         "color": "dim", "tracking": 2},
        {"type": "text", "x": 124, "y": 62, "w": 184, "h": 16, "text": "FILE {queue_index} OF {queue_length}",
         "font": "R13", "color": "muted", "tracking": 1},
        {"type": "rect", "x": 125, "y": 113, "w": 7, "h": 7, "color": "blood", "radius": 3.5, "if": "playing"},
        {"type": "text", "x": 138, "y": 108, "w": 170, "h": 16, "text": "SIGNAL LIVE", "font": "S13",
         "color": "blood", "tracking": 2, "if": "playing"},
        {"type": "rect", "x": 125, "y": 113, "w": 7, "h": 7, "color": "dim", "radius": 3.5, "if": "!playing"},
        {"type": "text", "x": 138, "y": 108, "w": 170, "h": 16, "text": "SIGNAL HELD", "font": "S13",
         "color": "dim", "tracking": 2, "if": "!playing"},
        {"type": "text", "x": 18, "y": 148, "w": 292, "h": 38, "text": "{title}", "font": "S28", "color": "text",
         "scroll": True},
        {"type": "text", "x": 18, "y": 188, "w": 292, "h": 22, "text": "{artist}", "font": "R17",
         "color": "accent", "scroll": True},
        {"type": "text", "x": 18, "y": 212, "w": 292, "h": 18, "text": "{album}", "font": "R15", "color": "muted"},
        {"type": "text", "x": 18, "y": 236, "w": 170, "h": 52, "text": "{elapsed}", "font": "L44",
         "color": "text"},
        {"type": "text", "x": 190, "y": 262, "w": 118, "h": 20, "text": "{remaining}", "font": "R15",
         "color": "dim", "align": "right"},
        {"type": "bar", "x": 18, "y": 298, "w": 290, "h": 4, "value": "progress", "track": "track",
         "fill": "accent", "radius": 2, "knob": "text", "knob_radius": 4},
        {"type": "icon", "x": 18, "y": 318, "size": 14, "icon": "shuffle", "color": "accent", "if": "shuffle"},
        {"type": "icon", "x": 40, "y": 318, "size": 14, "icon": "repeat_mode", "color": "accent", "if": "repeat"},
        {"type": "icon", "x": 62, "y": 318, "size": 14, "icon": "eq", "color": "accent", "if": "eq"},
        {"type": "icon", "x": 84, "y": 318, "size": 14, "icon": "heart", "color": "blood", "if": "favorite"},
        {"type": "text", "x": 110, "y": 316, "w": 198, "h": 18, "text": "{bitrate}", "font": "R13",
         "color": "dim", "align": "right"},
    ]

    def overlay(label: str, big: list[dict]) -> list[dict]:
        return [
            {"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "color": "bg/82"},
            {"type": "rect", "x": 40, "y": 110, "w": 400, "h": 140, "color": "panel/94", "radius": 4},
            {"type": "rect", "x": 40, "y": 110, "w": 400, "h": 140, "color": "accent/50", "radius": 4, "stroke": 1},
            {"type": "text", "x": 64, "y": 188, "w": 300, "h": 16, "text": label, "font": "R13", "color": "muted",
             "tracking": 2},
            *big,
        ]

    images = {"bg": "images/bg.png"}
    images.update({f"alien_{k}": f"images/alien_{k}.png" for k in range(1, SHEETS + 1)})
    images["no_cover"] = "images/no_cover.png"
    return {
        "format": 1,
        "name": "REBEL Area 69",
        "author": "Claude; alien model \"Alien\" by Willy Decarpentrie (Sketchfab, CC-BY-4.0)",
        "version": "1.0",
        "description": "A dark containment lab: a real 3D alien turns its head in a lit specimen tank while "
                       "the music plays, and freezes mid-move when paused.",
        "cover_shape": "square",
        "palette": {"bg": "#050906", "text": "#DDF7E1", "muted": "#93B89C", "dim": "#6A8C72",
                    "accent": "#7CFF6B", "track": "#14231A"},
        "colors": {"blood": "#FF3B2F", "panel": "#08110B"},
        "images": images,
        "parts": {},
        "screens": {
            "now_playing": top + left,
            "scrub": overlay("SEEK // SIGNAL TIMELINE", [
                {"type": "text", "x": 64, "y": 124, "w": 220, "h": 56, "text": "{elapsed}", "font": "L44",
                 "color": "text"},
                {"type": "text", "x": 284, "y": 124, "w": 132, "h": 56, "text": "{duration}", "font": "R17",
                 "color": "muted", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "progress", "track": "track",
                 "fill": "accent", "radius": 4, "knob": "text", "knob_radius": 6},
            ]),
            "keyboard": [{"type": "native", "part": "screen"},
                         {"type": "rect", "x": 0, "y": 0, "w": W, "h": 32, "color": "bg"},
                         {"type": "rect", "x": 0, "y": 31, "w": W, "h": 1, "color": "accent/40"},
                         {"type": "text", "x": 14, "y": 0, "w": 340, "h": 32, "text": "{sheet_title}", "font": "S13",
                          "color": "accent", "case": "upper", "tracking": 2},
                         {"type": "text", "x": 366, "y": 0, "w": 100, "h": 32, "text": "{clock}", "font": "R13",
                          "color": "muted", "align": "right", "if": "has_clock"}],
            "volume": overlay("TANK PRESSURE", [
                {"type": "icon", "x": 64, "y": 130, "size": 28, "icon": "speaker", "color": "accent"},
                {"type": "text", "x": 300, "y": 130, "w": 116, "h": 30, "text": "{volume}", "font": "S25",
                 "color": "text", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "volume", "track": "track",
                 "fill": "accent", "radius": 4, "knob": "blood", "knob_radius": 6},
            ]),
        },
    }


def main() -> None:
    m = Model(MODEL)
    pose = Pose(m)
    print(f"loop {pose.duration:.3f} s, {FRAMES} frames at {FRAMES / pose.duration:.2f} fps")
    prepare(m)
    save(room(), "bg.png")
    f, center = fit(m, pose)
    fr = []
    for k in range(FRAMES):
        fr.append(frame(m, pose, pose.duration * k / FRAMES, f, center))
        print(f"\rframe {k + 1}/{FRAMES}", end="", flush=True)
    print()
    per = COLS * ROWS
    for s in range(SHEETS):
        sheet = Image.new("RGBA", (FW * COLS, FH * ROWS), (0, 0, 0, 0))
        for i, im in enumerate(fr[s * per:(s + 1) * per]):
            sheet.paste(im, ((i % COLS) * FW, (i // COLS) * FH))
        save(sheet, f"alien_{s + 1}.png")
    save(no_cover(), "no_cover.png")
    for old in os.listdir(IMAGES):
        if old.startswith("alien_") and int(old[6:-4]) > SHEETS:
            os.remove(os.path.join(IMAGES, old))
    with open(os.path.join(SKIN, "skin.json"), "w") as fh:
        json.dump(skin_json(), fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(SKIN, "CREDITS.txt"), "w") as fh:
        fh.write('This work is based on "Alien" '
                 "(https://sketchfab.com/3d-models/alien-c8da20ee647b4bda8b164d442b13ab4a) by Willy Decarpentrie "
                 "(https://sketchfab.com/skudgee) licensed under CC-BY-4.0 "
                 "(http://creativecommons.org/licenses/by/4.0/).\n"
                 "Rendered into a room and sprite sheets by Y2Reborn/tools/assets/make_area69_images.py.\n")


if __name__ == "__main__":
    main()
