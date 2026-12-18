#!/usr/bin/env python3
"""A small software renderer for skinned, animated glTF 2.0 models (NumPy +
Pillow): enough to pre-render a 3D character into a Reborn skin's sprite
sheet, since the player itself draws only pictures.

Supports: node hierarchy (matrix or TRS), LINEAR/STEP animation of
translation/rotation/scale, one skin (JOINTS_0/WEIGHTS_0), triangle lists,
base colour (or KHR_materials_pbrSpecularGlossiness diffuse) and emissive
textures, a z-buffer, Lambert + Blinn-Phong lighting with two rim lights.
"""

from __future__ import annotations

import base64
import json
import math
import os
import struct
from typing import Any

import numpy as np
from PIL import Image

COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Model:
    def __init__(self, path: str) -> None:
        self.dir = os.path.dirname(os.path.abspath(path))
        data = open(path, "rb").read()
        self.bin = b""
        if data[:4] == b"glTF":
            n = struct.unpack("<I", data[12:16])[0]
            self.j = json.loads(data[20:20 + n])
            rest = data[20 + n:]
            if len(rest) >= 8:
                bl = struct.unpack("<I", rest[:4])[0]
                self.bin = rest[8:8 + bl]
        else:
            self.j = json.loads(data)
        self.buffers = []
        for b in self.j.get("buffers", []):
            uri = b.get("uri")
            if uri is None:
                self.buffers.append(self.bin)
            elif uri.startswith("data:"):
                self.buffers.append(base64.b64decode(uri.split(",", 1)[1]))
            else:
                self.buffers.append(open(os.path.join(self.dir, uri), "rb").read())
        self._images: dict[int, np.ndarray] = {}

    def acc(self, i: int) -> np.ndarray:
        a = self.j["accessors"][i]
        bv = self.j["bufferViews"][a["bufferView"]]
        buf = self.buffers[bv["buffer"]]
        dt = np.dtype(COMP[a["componentType"]])
        nc = NCOMP[a["type"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0) or dt.itemsize * nc
        count = a["count"]
        raw = np.frombuffer(buf, np.uint8, count=stride * (count - 1) + dt.itemsize * nc, offset=off)
        out = np.lib.stride_tricks.as_strided(raw, (count, dt.itemsize * nc), (stride, 1)).copy()
        arr = out.view(dt).reshape(count, nc).astype(np.float64)
        if a.get("normalized"):
            arr /= float(np.iinfo(dt).max)
        return arr

    def texture(self, index: int) -> np.ndarray:
        if index in self._images:
            return self._images[index]
        tex = self.j["textures"][index]
        img = self.j["images"][tex["source"]]
        if "uri" in img:
            im = Image.open(os.path.join(self.dir, img["uri"]))
        else:
            import io

            bv = self.j["bufferViews"][img["bufferView"]]
            b = self.buffers[bv["buffer"]][bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
            im = Image.open(io.BytesIO(b))
        arr = np.asarray(im.convert("RGB"), np.float32) / 255.0
        self._images[index] = arr
        return arr


# ---------------------------------------------------------------- math
def quat_mat(q: np.ndarray) -> np.ndarray:
    x, y, z, w = q / (np.linalg.norm(q) or 1)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def slerp(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    d = float(np.dot(a, b))
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        r = a + (b - a) * t
        return r / np.linalg.norm(r)
    th = math.acos(d)
    return (math.sin((1 - t) * th) * a + math.sin(t * th) * b) / math.sin(th)


class Pose:
    """Node transforms of a model at a time of one animation."""

    def __init__(self, m: Model, anim: int = 0) -> None:
        self.m = m
        self.nodes = m.j["nodes"]
        self.parent = {}
        for i, n in enumerate(self.nodes):
            for c in n.get("children", []):
                self.parent[c] = i
        self.channels = []
        if m.j.get("animations"):
            a = m.j["animations"][anim]
            for ch in a["channels"]:
                s = a["samplers"][ch["sampler"]]
                self.channels.append((ch["target"]["node"], ch["target"]["path"], m.acc(s["input"])[:, 0],
                                      m.acc(s["output"]), s.get("interpolation", "LINEAR")))
        self.duration = max((c[2][-1] for c in self.channels), default=0.0)

    def local(self, t: float) -> list[np.ndarray]:
        trs = []
        for n in self.nodes:
            trs.append({"translation": np.array(n.get("translation", [0, 0, 0]), float),
                        "rotation": np.array(n.get("rotation", [0, 0, 0, 1]), float),
                        "scale": np.array(n.get("scale", [1, 1, 1]), float)})
        for node, path, times, vals, interp in self.channels:
            if path not in ("translation", "rotation", "scale"):
                continue
            k = int(np.searchsorted(times, t, side="right")) - 1
            if k < 0:
                v = vals[0]
            elif k >= len(times) - 1 or interp == "STEP":
                v = vals[min(k, len(vals) - 1)]
            else:
                f = (t - times[k]) / max(times[k + 1] - times[k], 1e-9)
                v = slerp(vals[k], vals[k + 1], f) if path == "rotation" else vals[k] * (1 - f) + vals[k + 1] * f
            trs[node][path] = np.asarray(v, float)
        out = []
        for i, n in enumerate(self.nodes):
            if "matrix" in n and not any(c[0] == i for c in self.channels):
                out.append(np.array(n["matrix"], float).reshape(4, 4).T)
                continue
            M = np.eye(4)
            M[:3, :3] = quat_mat(trs[i]["rotation"]) * trs[i]["scale"]
            M[:3, 3] = trs[i]["translation"]
            out.append(M)
        return out

    def world(self, t: float) -> list[np.ndarray]:
        loc = self.local(t)
        done: dict[int, np.ndarray] = {}

        def g(i: int) -> np.ndarray:
            if i not in done:
                done[i] = g(self.parent[i]) @ loc[i] if i in self.parent else loc[i]
            return done[i]

        return [g(i) for i in range(len(self.nodes))]


def skinned_meshes(m: Model, pose: Pose, t: float) -> list[dict[str, Any]]:
    """World-space vertices, normals, uvs, triangles and material per primitive."""
    W = pose.world(t)
    out = []
    for ni, n in enumerate(m.j["nodes"]):
        if "mesh" not in n:
            continue
        skin = m.j["skins"][n["skin"]] if "skin" in n else None
        joints_m = None
        if skin is not None:
            ibm = m.acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
            joints_m = np.stack([W[jn] @ ibm[k] for k, jn in enumerate(skin["joints"])])
        for p in m.j["meshes"][n["mesh"]]["primitives"]:
            at = p["attributes"]
            pos = m.acc(at["POSITION"])
            nor = m.acc(at["NORMAL"]) if "NORMAL" in at else np.zeros_like(pos)
            uv = m.acc(at["TEXCOORD_0"]) if "TEXCOORD_0" in at else np.zeros((len(pos), 2))
            if joints_m is not None and "JOINTS_0" in at:
                J = m.acc(at["JOINTS_0"]).astype(int)
                Wt = m.acc(at["WEIGHTS_0"])
                Wt = Wt / np.maximum(Wt.sum(1, keepdims=True), 1e-9)
                M = np.einsum("vk,vkij->vij", Wt, joints_m[J])
            else:
                M = np.repeat(W[ni][None], len(pos), 0)
            P = np.einsum("vij,vj->vi", M[:, :3, :3], pos) + M[:, :3, 3]
            N = np.einsum("vij,vj->vi", M[:, :3, :3], nor)
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
            idx = m.acc(p["indices"]).astype(int).reshape(-1, 3) if "indices" in p else \
                np.arange(len(pos)).reshape(-1, 3)
            out.append({"P": P, "N": N, "UV": uv, "F": idx, "mat": p.get("material")})
    return out


# ---------------------------------------------------------------- raster
def look_at(eye, target, up=(0, 1, 0)):
    eye, target, up = (np.asarray(v, float) for v in (eye, target, up))
    f = target - eye; f /= np.linalg.norm(f)
    r = np.cross(f, up); r /= np.linalg.norm(r)
    u = np.cross(r, f)
    V = np.eye(4)
    V[0, :3], V[1, :3], V[2, :3] = r, u, -f
    V[:3, 3] = -V[:3, :3] @ eye
    return V


def render(m: Model, meshes, view: np.ndarray, fov_deg: float, size: tuple[int, int],
           lights: dict[str, Any], ss: int = 2) -> Image.Image:
    """RGBA picture (straight alpha) of `meshes` from `view`."""
    f = 0.5 * size[1] / math.tan(math.radians(fov_deg) / 2)
    color, alpha, _ = raster(m, meshes, view, f, (size[0] / 2, size[1] / 2), size, lights, ss)
    return to_image(color, alpha, size)


def to_image(color: np.ndarray, alpha: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """A supersampled colour + coverage pair, LANCZOS-reduced to `size` (straight alpha)."""
    rgba = np.dstack([np.clip(color, 0, 1) * alpha[..., None], alpha])
    big = Image.fromarray((np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
    small = big.resize(size, Image.LANCZOS)
    arr = np.asarray(small).astype(np.float32)
    a = arr[..., 3:4] / 255
    rgb = np.where(a > 0.004, arr[..., :3] / np.maximum(a, 1e-3), 0)
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), arr[..., 3]]).astype(np.uint8), "RGBA")


def raster(m: Model, meshes, view: np.ndarray, f: float, center: tuple[float, float],
           size: tuple[int, int], lights: dict[str, Any], ss: int = 2):
    """Colour (H, W, 3), coverage (H, W) and depth (H, W) at `ss` times `size`, from a pinhole camera
    `view` with focal length `f` and principal point `center` (both in output pixels, the point
    measured from the picture's top-left corner: a crop of a larger, shifted-lens view)."""
    w, h = size[0] * ss, size[1] * ss
    f = f * ss
    pcx, pcy = center[0] * ss, center[1] * ss
    color = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)
    zbuf = np.full((h, w), np.inf, np.float32)
    eye = -view[:3, :3].T @ view[:3, 3]
    mat = m.j["materials"][0] if m.j.get("materials") else {}
    ext = mat.get("extensions", {}).get("KHR_materials_pbrSpecularGlossiness", {})
    pbr = mat.get("pbrMetallicRoughness", {})
    diff_i = (ext.get("diffuseTexture") or pbr.get("baseColorTexture") or {}).get("index")
    emis_i = (mat.get("emissiveTexture") or {}).get("index")
    diff = m.texture(diff_i) if diff_i is not None else None
    emis = m.texture(emis_i) if emis_i is not None else None
    key = np.asarray(lights["key"], float); key /= np.linalg.norm(key)
    rims = [(np.asarray(d, float) / np.linalg.norm(d), np.asarray(c, float)) for d, c in lights.get("rims", [])]
    amb = np.asarray(lights.get("ambient", (0.25, 0.25, 0.3)), float)
    keyc = np.asarray(lights.get("key_color", (1, 1, 1)), float)
    for mesh in meshes:
        P = mesh["P"]
        C = (view[:3, :3] @ P.T).T + view[:3, 3]
        z = -C[:, 2]
        sx = pcx + f * C[:, 0] / np.maximum(z, 1e-6)
        sy = pcy - f * C[:, 1] / np.maximum(z, 1e-6)
        N, UV = mesh["N"], mesh["UV"]
        # per-vertex lighting (Gouraud) with view-dependent specular
        V = eye - P; V /= np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
        Nf = np.where((N * V).sum(1, keepdims=True) < 0, -N, N)  # double-sided
        lam = np.clip(Nf @ key, 0, 1)[:, None]
        Hh = key + V; Hh /= np.maximum(np.linalg.norm(Hh, axis=1, keepdims=True), 1e-9)
        spec = np.clip((Nf * Hh).sum(1), 0, 1)[:, None] ** 40
        rim = np.zeros((len(P), 3))
        for d, c in rims:
            fres = (1 - np.clip((Nf * V).sum(1), 0, 1)) ** 2.5
            rim += c * (np.clip(Nf @ d, 0, 1) * fres)[:, None]
        light = amb + lam * keyc
        for lp, lc, lr in lights.get("points", []):
            Ld = np.asarray(lp, float) - P
            dist = np.maximum(np.linalg.norm(Ld, axis=1, keepdims=True), 1e-6)
            fall = 1 / (1 + (dist / lr) ** 2)
            light = light + np.asarray(lc, float) * np.clip((Nf * (Ld / dist)).sum(1, keepdims=True), 0, 1) * fall
        for tri in mesh["F"]:
            zs = z[tri]
            if (zs <= 0.01).any():
                continue
            xs, ys = sx[tri], sy[tri]
            x0, x1 = int(max(0, math.floor(xs.min()))), int(min(w - 1, math.ceil(xs.max())))
            y0, y1 = int(max(0, math.floor(ys.min()))), int(min(h - 1, math.ceil(ys.max())))
            if x0 > x1 or y0 > y1:
                continue
            area = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
            if abs(area) < 1e-9:
                continue
            gy, gx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            px, py = gx + 0.5, gy + 0.5
            w0 = ((xs[1] - px) * (ys[2] - py) - (xs[2] - px) * (ys[1] - py)) / area
            w1 = ((xs[2] - px) * (ys[0] - py) - (xs[0] - px) * (ys[2] - py)) / area
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not inside.any():
                continue
            # perspective-correct interpolation
            iz = w0 / zs[0] + w1 / zs[1] + w2 / zs[2]
            zz = 1 / iz
            sub = zbuf[y0:y1 + 1, x0:x1 + 1]
            ok = inside & (zz < sub)
            if not ok.any():
                continue
            b0, b1, b2 = (w0 / zs[0]) * zz, (w1 / zs[1]) * zz, (w2 / zs[2]) * zz
            b0, b1, b2 = b0[ok], b1[ok], b2[ok]
            uv = UV[tri[0]] * b0[:, None] + UV[tri[1]] * b1[:, None] + UV[tri[2]] * b2[:, None]
            lt = light[tri[0]] * b0[:, None] + light[tri[1]] * b1[:, None] + light[tri[2]] * b2[:, None]
            sp = spec[tri[0]] * b0[:, None] + spec[tri[1]] * b1[:, None] + spec[tri[2]] * b2[:, None]
            rm = rim[tri[0]] * b0[:, None] + rim[tri[1]] * b1[:, None] + rim[tri[2]] * b2[:, None]
            if diff is not None:
                th, tw = diff.shape[:2]
                u = (uv[:, 0] % 1.0) * (tw - 1)
                v = (uv[:, 1] % 1.0) * (th - 1)
                base = diff[v.astype(int), u.astype(int)]
            else:
                base = np.full((len(uv), 3), 0.7)
            col = base * lt + sp * 0.6 + rm
            if emis is not None:
                eh, ew = emis.shape[:2]
                col = col + emis[((uv[:, 1] % 1) * (eh - 1)).astype(int), ((uv[:, 0] % 1) * (ew - 1)).astype(int)]
            ys_, xs_ = np.nonzero(ok)
            ys_ += y0; xs_ += x0
            zbuf[ys_, xs_] = zz[ok]
            color[ys_, xs_] = col
            alpha[ys_, xs_] = 1.0
    return color, alpha, zbuf
