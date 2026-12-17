#!/usr/bin/env python3
"""WALKER // UNIT-07: a Now Playing skin built around a real animated 3D model.

The robot is "Walking robot" by komov (Sketchfab), CC-BY-4.0:
https://sketchfab.com/3d-models/walking-robot-bcc389f59ac747eeb7bf377c21b24d78

Reborn draws pictures, not meshes, so the model's whole 10.96 s animation is
rendered here (gltf_render.py: skinning, z-buffer, its textures and emissive
glow, studio lighting) into 105 frames of 66 x 110, five sprite sheets of 7 x 3
chained with the image element's "then", looping at 105 / 10.96 frames a
second. Also draws the stage pad, the still robot shown while paused and the
missing-cover picture, and writes skin.json.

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
from gltf_render import Model, Pose, look_at, render, skinned_meshes  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Desktop/walking_robot.glb")
SKIN = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "..", "skins", "walker")
IMAGES = os.path.join(SKIN, "images")
os.makedirs(IMAGES, exist_ok=True)

FW, FH = 66, 110          # one frame
COLS, ROWS = 7, 3         # frames in a sheet
SHEETS = 5
FRAMES = COLS * ROWS * SHEETS
SHOW_W, SHOW_H = 90, 150  # on screen, a little larger than the frame

ORANGE = (255, 138, 61)
CYAN = (61, 224, 255)
BG = (11, 14, 20)

LIGHTS = {
    "key": (0.55, 0.85, 0.75),
    "key_color": (1.05, 0.98, 0.9),
    "ambient": (0.30, 0.31, 0.38),
    "rims": [((-0.9, 0.35, -0.45), (0.25, 0.75, 1.0)), ((0.95, 0.2, -0.5), (1.0, 0.5, 0.2))],
}


def camera() -> np.ndarray:
    yaw = math.radians(30)
    return look_at((40 * math.sin(yaw), 9, 40 * math.cos(yaw)), (0.15, 1.2, 0))


def frames() -> list[Image.Image]:
    m = Model(MODEL)
    pose = Pose(m)
    view = camera()
    out = []
    for i in range(FRAMES):
        t = pose.duration * i / FRAMES
        out.append(render(m, skinned_meshes(m, pose, t), view, 33.5, (FW, FH), LIGHTS, ss=3))
        print(f"\rframe {i + 1}/{FRAMES}", end="", flush=True)
    print()
    return out, pose.duration


def save(img: Image.Image, name: str) -> str:
    img.save(os.path.join(IMAGES, name), optimize=True)
    return f"images/{name}"


def pad() -> Image.Image:
    """The round stage the robot walks on: lit rings, a contact shadow."""
    w, h, s = 176, 48, 4
    img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((6 * s, 8 * s, (w - 6) * s, (h - 4) * s), outline=CYAN + (200,), width=3 * s)
    glow = glow.filter(ImageFilter.GaussianBlur(4 * s))
    img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    d.ellipse((10 * s, 10 * s, (w - 10) * s, (h - 6) * s), fill=(24, 30, 42, 255), outline=(70, 90, 115, 255), width=s)
    d.ellipse((24 * s, 14 * s, (w - 24) * s, (h - 10) * s), outline=(46, 58, 76, 255), width=s)
    d.ellipse((10 * s, 10 * s, (w - 10) * s, (h - 6) * s), outline=CYAN + (230,), width=s)
    for k in range(12):  # tick marks around the rim
        a = 2 * math.pi * k / 12
        cx, cy, rx, ry = w / 2 * s, (h + 4) / 2 * s, (w / 2 - 14) * s, (h / 2 - 9) * s
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        d.ellipse((x - 1.5 * s, y - 1 * s, x + 1.5 * s, y + 1 * s), fill=ORANGE + (220,))
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((52 * s, 18 * s, (w - 52) * s, (h - 14) * s), fill=(0, 0, 0, 190))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(3 * s)))
    return img.resize((w, h), Image.LANCZOS)


def no_cover() -> Image.Image:
    n, s = 150, 4
    img = Image.new("RGBA", (n * s, n * s), BG + (255,))
    d = ImageDraw.Draw(img)
    for k in range(0, n * s, 12 * s):
        d.line((k, 0, k, n * s), fill=(22, 28, 40, 255), width=s)
        d.line((0, k, n * s, k), fill=(22, 28, 40, 255), width=s)
    c = n * s / 2
    d.ellipse((c - 34 * s, c - 34 * s, c + 34 * s, c + 34 * s), outline=ORANGE + (255,), width=3 * s)
    d.ellipse((c - 14 * s, c - 14 * s, c + 14 * s, c + 14 * s), fill=CYAN + (255,))
    d.ellipse((c - 6 * s, c - 6 * s, c + 6 * s, c + 6 * s), fill=BG + (255,))
    return img.resize((n, n), Image.LANCZOS)


def sheets(fr: list[Image.Image]) -> list[str]:
    names = []
    per = COLS * ROWS
    for k in range(SHEETS):
        sheet = Image.new("RGBA", (FW * COLS, FH * ROWS), (0, 0, 0, 0))
        for i, f in enumerate(fr[k * per:(k + 1) * per]):
            sheet.paste(f, ((i % COLS) * FW, (i // COLS) * FH))
        names.append(save(sheet, f"walk_{k + 1}.png"))
    return names


def skin_json(fps: float) -> dict:
    top = [
        {"type": "gradient", "x": 0, "y": 0, "w": 480, "h": 360, "top": "#141A26", "bottom": "bg"},
        {"type": "rect", "x": 0, "y": 30, "w": 480, "h": 1, "color": "accent/40"},
        {"type": "text", "x": 14, "y": 6, "w": 160, "h": 20, "text": "WALKER // UNIT-07", "font": "S13",
         "color": "accent", "tracking": 2},
        {"type": "text", "x": 180, "y": 6, "w": 120, "h": 20, "text": "{playback}", "font": "R13", "color": "muted",
         "align": "center", "case": "upper"},
        {"type": "text", "x": 274, "y": 6, "w": 56, "h": 20, "text": "{clock}", "font": "R13", "color": "muted",
         "align": "right", "if": "has_clock"},
        {"type": "icon", "x": 336, "y": 10, "size": 14, "icon": "shuffle", "color": "accent", "if": "shuffle"},
        {"type": "icon", "x": 356, "y": 10, "size": 14, "icon": "repeat_mode", "color": "accent", "if": "repeat"},
        {"type": "icon", "x": 376, "y": 10, "size": 14, "icon": "eq", "color": "cyan", "if": "eq"},
        {"type": "indicators", "x": 468, "y": 8, "size": 16, "gap": 6, "color": "muted"},
    ]
    stage = [
        {"type": "rect", "x": 12, "y": 40, "w": 196, "h": 206, "color": "panel", "radius": 12},
        {"type": "gradient", "x": 12, "y": 150, "w": 196, "h": 96, "top": "panel", "bottom": "#1A2233"},
        {"type": "rect", "x": 12, "y": 40, "w": 196, "h": 206, "color": "cyan/30", "radius": 12, "stroke": 1},
        {"type": "text", "x": 24, "y": 48, "w": 172, "h": 16, "text": "GAIT", "font": "R13",
         "color": "dim", "tracking": 1},
        {"type": "text", "x": 24, "y": 48, "w": 172, "h": 16, "text": "ACTIVE", "font": "R13", "color": "cyan",
         "align": "right", "tracking": 1, "if": "playing"},
        {"type": "text", "x": 24, "y": 48, "w": 172, "h": 16, "text": "STANDBY", "font": "R13", "color": "accent",
         "align": "right", "tracking": 1, "if": "paused"},
        {"type": "image", "x": 22, "y": 200, "w": 176, "h": 48, "image": "pad"},
        {"type": "image", "x": 65, "y": 90, "w": SHOW_W, "h": SHOW_H, "image": "walk_1", "frames": COLS * ROWS,
         "rows": ROWS, "fps": round(fps, 3), "then": [f"walk_{k}" for k in range(2, SHEETS + 1)], "if": "playing"},
        {"type": "image", "x": 65, "y": 90, "w": SHOW_W, "h": SHOW_H, "image": "robot_still", "if": "paused"},
    ]
    deck = [
        {"type": "rect", "x": 218, "y": 40, "w": 158, "h": 158, "color": "panel", "radius": 6},
        {"type": "art", "x": 222, "y": 44, "size": 150, "source": "current"},
        {"type": "rect", "x": 218, "y": 40, "w": 158, "h": 158, "color": "accent/60", "radius": 6, "stroke": 1},
        {"type": "text", "x": 218, "y": 204, "w": 158, "h": 18, "text": "{album}", "font": "R13", "color": "muted",
         "scroll": True},
        {"type": "text", "x": 218, "y": 222, "w": 158, "h": 18, "text": "{quality}", "font": "R13", "color": "dim"},
        {"type": "text", "x": 386, "y": 42, "w": 80, "h": 16, "text": "SERVOS", "font": "R13", "color": "dim",
         "align": "center", "tracking": 1},
    ]
    for i, (lvl, col, lab) in enumerate((("level_bass", "accent", "H"), ("level_mid", "cyan", "K"),
                                         ("level_high", "text", "F"))):
        x = 392 + i * 24
        deck += [
            {"type": "bar", "x": x, "y": 64, "w": 14, "h": 132, "value": lvl, "vertical": True, "track": "track",
             "fill": col, "radius": 3, "if": "playing"},
            {"type": "rect", "x": x, "y": 64, "w": 14, "h": 132, "color": "track", "radius": 3, "if": "paused"},
            {"type": "text", "x": x - 6, "y": 200, "w": 26, "h": 14, "text": lab, "font": "R13", "color": "dim",
             "align": "center"},
        ]
    bottom = [
        {"type": "text", "x": 16, "y": 254, "w": 340, "h": 30, "text": "{title}", "font": "S25", "color": "text",
         "scroll": True},
        {"type": "text", "x": 16, "y": 286, "w": 340, "h": 20, "text": "{artist}", "font": "R15", "color": "muted"},
        {"type": "icon", "x": 372, "y": 262, "size": 26, "icon": "prev_large", "color": "muted"},
        {"type": "icon", "x": 406, "y": 254, "size": 42, "icon": "play_pause_large", "color": "accent"},
        {"type": "icon", "x": 452, "y": 262, "size": 26, "icon": "next_large", "color": "muted"},
        {"type": "icon", "x": 360, "y": 290, "size": 16, "icon": "heart", "color": "accent", "if": "favorite"},
        {"type": "bar", "x": 16, "y": 314, "w": 448, "h": 8, "value": "progress", "track": "track", "fill": "accent",
         "radius": 4, "knob": "cyan", "knob_radius": 6},
        {"type": "text", "x": 16, "y": 330, "w": 100, "h": 18, "text": "{elapsed}", "font": "R13", "color": "muted"},
        {"type": "text", "x": 140, "y": 330, "w": 200, "h": 18, "text": "{bitrate}", "font": "R13", "color": "dim",
         "align": "center"},
        {"type": "text", "x": 364, "y": 330, "w": 100, "h": 18, "text": "{remaining}", "font": "R13",
         "color": "muted", "align": "right"},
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

    images = {f"walk_{k}": f"images/walk_{k}.png" for k in range(1, SHEETS + 1)}
    images.update(pad="images/pad.png", robot_still="images/robot_still.png", no_cover="images/no_cover.png")
    return {
        "format": 1,
        "name": "WALKER // UNIT-07",
        "author": "Claude; robot model \"Walking robot\" by komov (Sketchfab, CC-BY-4.0)",
        "version": "1.0",
        "description": "A real animated 3D robot walks its full gait on a stage while the music plays and "
                       "stands still when paused; its servo meters follow the music.",
        "cover_shape": "square",
        "palette": {"bg": "#0B0E14", "text": "#EEF3FA", "muted": "#A3B1C4", "dim": "#6B7A8F",
                    "accent": "#FF8A3D", "track": "#1B2230"},
        "colors": {"cyan": "#3DE0FF", "panel": "#111722"},
        "images": images,
        "parts": {},
        "screens": {
            "now_playing": top + stage + deck + bottom,
            "scrub": overlay("SEEK // GAIT TIMELINE", [
                {"type": "text", "x": 64, "y": 124, "w": 220, "h": 56, "text": "{elapsed}", "font": "L44",
                 "color": "text"},
                {"type": "text", "x": 284, "y": 124, "w": 132, "h": 56, "text": "{duration}", "font": "R17",
                 "color": "muted", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "progress", "track": "track",
                 "fill": "accent", "radius": 4, "knob": "cyan", "knob_radius": 6},
            ]),
            "keyboard": [{"type": "native", "part": "screen"}, {"type": "rect", "x": 0, "y": 0, "w": 480, "h": 32, "color": "bg"}, {"type": "rect", "x": 0, "y": 31, "w": 480, "h": 1, "color": "accent/40"}, {"type": "text", "x": 14, "y": 0, "w": 340, "h": 32, "text": "{sheet_title}", "font": "S13", "color": "accent", "case": "upper", "tracking": 2}, {"type": "text", "x": 366, "y": 0, "w": 100, "h": 32, "text": "{clock}", "font": "R13", "color": "muted", "align": "right", "if": "has_clock"}],
            "volume": overlay("OUTPUT LEVEL", [
                {"type": "icon", "x": 64, "y": 130, "size": 28, "icon": "speaker", "color": "accent"},
                {"type": "text", "x": 300, "y": 130, "w": 116, "h": 30, "text": "{volume}", "font": "S25",
                 "color": "text", "align": "right"},
                {"type": "bar", "x": 64, "y": 214, "w": 352, "h": 8, "value": "volume", "track": "track",
                 "fill": "cyan", "radius": 4, "knob": "accent", "knob_radius": 6},
            ]),
        },
    }


def main() -> None:
    fr, duration = frames()
    sheets(fr)
    save(fr[0], "robot_still.png")
    save(pad(), "pad.png")
    save(no_cover(), "no_cover.png")
    fps = FRAMES / duration
    with open(os.path.join(SKIN, "skin.json"), "w") as f:
        json.dump(skin_json(fps), f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(SKIN, "CREDITS.txt"), "w") as f:
        f.write('This work is based on "Walking robot" '
                "(https://sketchfab.com/3d-models/walking-robot-bcc389f59ac747eeb7bf377c21b24d78) by komov "
                "(https://sketchfab.com/komov) licensed under CC-BY-4.0 "
                "(http://creativecommons.org/licenses/by/4.0/).\n"
                "Rendered into sprite sheets by Y2Reborn/tools/assets/make_walker_images.py.\n")
    print(f"{FRAMES} frames, {fps:.3f} fps, loop {duration:.2f} s")


if __name__ == "__main__":
    main()
