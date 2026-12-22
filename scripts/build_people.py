# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy>=2", "pillow>=11", "scipy>=1.14"]
# ///
"""Make the people and the shoes the 3D view shows for scale (web/src/three/people/*.glb).

The figures come from MakeHuman's human model, clothes, hair and skins, all released into the public domain
(CC0). Only those data files are used here, none of the MakeHuman or MPFB program code. To run it again:

    curl -L -o mpfb.zip https://extensions.blender.org/add-ons/mpfb/   (the add-on's zip: base mesh, targets, rig)
    curl -L -o sys.zip  https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip
    unzip mpfb.zip -d mpfb && unzip sys.zip -d sys
    uv run scripts/build_people.py <folder with mpfb/ and sys/>

Each figure is dressed first and only then written: skin that clothes cover is left out of the mesh and of the
picture on it. Every bone's axes run along the world's (no rest turn), so the app can pose a figure by turning
bones in plain x (left), y (up), z (forward).
"""
from __future__ import annotations

import gzip
import io
import itertools
import json
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "src" / "three" / "people"
DM = 0.1  # MakeHuman works in decimetres


# ---- reading -----------------------------------------------------------------------------------------------


@dataclass
class Mesh:
    v: np.ndarray
    vt: np.ndarray
    f: list[list[tuple[int, int]]]  # faces as (vertex, uv) pairs
    group: list[str] = field(default_factory=list)


def read_obj(path: Path) -> Mesh:
    v, vt, f, group, g = [], [], [], [], ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            v.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vt "):
            vt.append([float(x) for x in line.split()[1:3]])
        elif line.startswith("g "):
            g = line[2:].strip()
        elif line.startswith("f "):
            f.append([(int(a) - 1, int(b) - 1) for a, b in (c.split("/")[:2] for c in line.split()[1:])])
            group.append(g)
    return Mesh(np.array(v), np.array(vt), f, group)


def read_target(path: Path, n: int) -> np.ndarray:
    d = np.zeros((n, 3))
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for line in lines:
        if line.startswith("#") or not line.strip():
            continue
        i, x, y, z = line.split()[:4]
        d[int(i)] = float(x), float(y), float(z)
    return d


@dataclass
class Fit:
    ref: np.ndarray  # three body vertices per clothes vertex
    w: np.ndarray
    off: np.ndarray
    scale: list[tuple[int, int, float] | None]
    delete: set[int]


def read_mhclo(path: Path) -> Fit:
    ref, w, off, delete, mode = [], [], [], set(), ""
    scale: list[tuple[int, int, float] | None] = [None, None, None]
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.split()
        if not s or s[0].startswith("#"):
            continue
        if s[0] in ("x_scale", "y_scale", "z_scale"):
            scale["xyz".index(s[0][0])] = (int(s[1]), int(s[2]), float(s[3]))
        elif s[0] == "verts":  # header lines may still follow before the first vertex
            mode = "verts"
        elif s[0] == "delete_verts":
            mode = "delete"
        elif mode == "verts" and re.match(r"^-?\d", s[0]):
            if len(s) == 1:  # follows one body vertex
                ref.append([int(s[0])] * 3)
                w.append([1, 0, 0])
                off.append([0, 0, 0])
            else:
                ref.append([int(x) for x in s[:3]])
                w.append([float(x) for x in s[3:6]])
                off.append([float(x) for x in s[6:9]] if len(s) >= 9 else [0, 0, 0])
        elif mode == "delete" and s[0].isdigit():
            toks = s
            k = 0
            while k < len(toks):
                if k + 2 < len(toks) and toks[k + 1] == "-":
                    delete.update(range(int(toks[k]), int(toks[k + 2]) + 1))
                    k += 3
                else:
                    delete.add(int(toks[k]))
                    k += 1
    return Fit(np.array(ref), np.array(w, float), np.array(off, float), scale, delete)


# ---- the body ----------------------------------------------------------------------------------------------


def parts(value: float, names: list[tuple[float, str]]) -> dict[str, float]:
    """Between two named stages: how much of each ("child" and "young" at 15 years)."""
    for (a, na), (b, nb) in itertools.pairwise(names):
        if value <= b:
            t = (value - a) / (b - a)
            return {na: 1 - t, nb: t}
    return {names[-1][1]: 1.0}


class Source:
    def __init__(self, folder: Path):
        self.mh = folder / "mpfb" / "data"
        self.sys = folder / "sys"
        self.base = read_obj(self.mh / "3dobjs" / "base.obj")
        self.rig = json.loads((self.mh / "rigs/standard/rig.game_engine.json").read_text())
        w = json.loads((self.mh / "rigs/standard/weights.game_engine.json").read_text())["weights"]
        self.bones = self._order()
        self.weights = np.zeros((len(self.base.v), len(self.bones)))
        for name, pairs in w.items():
            for i, x in pairs:
                self.weights[i, self.bones.index(name)] = x
        s = self.weights.sum(1, keepdims=True)
        self.weights = np.where(s > 0, self.weights / np.where(s > 0, s, 1), 0)
        cubes: dict[str, set[int]] = {}
        for face, g in zip(self.base.f, self.base.group):
            if g.startswith("joint-"):
                cubes.setdefault(g, set()).update(i for i, _ in face)
        self.cubes = {k: sorted(v) for k, v in cubes.items()}

    def _order(self) -> list[str]:
        out: list[str] = []
        left = dict(self.rig)
        while left:
            for k in list(left):
                p = left[k]["parent"]
                if not p or p in out:
                    out.append(k)
                    del left[k]
        return out

    def shape(self, gender: str, years: float, muscle: float, weight: float, race: dict[str, float],
              ideal: float) -> np.ndarray:
        """The body's vertices for a person like this (decimetres)."""
        n = len(self.base.v)
        v = self.base.v.copy()
        macro = self.mh / "targets" / "macrodetails"
        ages = parts(years, [(1, "baby"), (10, "child"), (25, "young"), (90, "old")])
        mus = parts(muscle, [(0, "minmuscle"), (0.5, "averagemuscle"), (1, "maxmuscle")])
        wei = parts(weight, [(0, "minweight"), (0.5, "averageweight"), (1, "maxweight")])
        for a, wa in ages.items():
            for r, wr in race.items():
                if wa * wr > 1e-3:
                    v += wa * wr * read_target(macro / f"{r}-{gender}-{a}.target.gz", n)
            for m, wm in mus.items():
                for g, wg in wei.items():
                    if wa * wm * wg < 1e-3:
                        continue
                    v += wa * wm * wg * read_target(macro / f"universal-{gender}-{a}-{m}-{g}.target.gz", n)
                    p = macro / "proportions" / f"{gender}-{a}-{m}-{g}-idealproportions.target.gz"
                    if ideal > 0 and p.exists():
                        v += wa * wm * wg * ideal * read_target(p, n)
        # a friendly look: the corners of the mouth up a little (less on a small face)
        smile = 0.34 if years > 18 else 0.2
        for r, wr in race.items():
            v += smile * wr * read_target(self.mh / "targets" / "expression" / "units" / r / "mouth-corner-puller.target.gz", n)
        return v + smile * read_target(self.mh / "targets" / "mouth" / "mouth-angles-up.target.gz", n)

    def joints(self, v: np.ndarray) -> np.ndarray:
        return np.array([v[self.cubes[self.rig[b]["head"]["cube_name"]]].mean(0) for b in self.bones])


def dress(src: Source, v: np.ndarray, fit: Fit) -> tuple[np.ndarray, np.ndarray]:
    """A garment's vertices on this body, and how they follow the bones."""
    s = np.ones(3)
    for k, sc in enumerate(fit.scale):
        if sc:
            s[k] = abs(v[sc[0]][k] - v[sc[1]][k]) / sc[2]
    pos = (v[fit.ref] * fit.w[:, :, None]).sum(1) + fit.off * s
    w = (src.weights[fit.ref] * np.clip(fit.w, 0, None)[:, :, None]).sum(1)
    return pos, w / np.maximum(w.sum(1, keepdims=True), 1e-9)


# ---- pictures ----------------------------------------------------------------------------------------------


def uv_mask(mesh: Mesh, faces: list[int], size: int) -> np.ndarray:
    im = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(im)
    for k in faces:
        d.polygon([(mesh.vt[t][0] % 1.0001 * size, (1 - mesh.vt[t][1]) * size) for _, t in mesh.f[k]], fill=255)
    return np.array(im.filter(ImageFilter.MaxFilter(7))) > 0


def lin(hexa: str) -> np.ndarray:
    return np.array([int(hexa[i : i + 2], 16) for i in (1, 3, 5)], float)


def garment_picture(folder: Path, name: str, mesh: Mesh, comp: np.ndarray, colours: dict[int, str | None], size: int) -> Image.Image:
    """The garment's own shading (folds, seams) in plain colours: a print or a logo on it is left out."""
    ao_p = folder / f"{name}_ao.png"
    diff = np.array(Image.open(folder / f"{name}_diffuse.png").convert("RGB").resize((size, size), Image.LANCZOS), float)
    ao = (np.array(Image.open(ao_p).convert("L").resize((size, size), Image.LANCZOS), float) / 255 if ao_p.exists()
          else np.ones((size, size)))
    out = diff * (0.45 + 0.55 * ao[:, :, None])
    for c, colour in colours.items():
        if colour is None:
            continue
        faces = [k for k, f in enumerate(mesh.f) if comp[f[0][0]] == c]
        m = uv_mask(mesh, faces, size)
        plain = lin(colour)[None, None, :] * (0.42 + 0.58 * ao[:, :, None])
        out = np.where(m[:, :, None], plain, out)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def only_used(im: Image.Image, mesh: Mesh, faces: list[int]) -> Image.Image:
    """Keep the picture where the mesh uses it; the rest becomes one flat tone."""
    a = np.array(im)
    m = uv_mask(mesh, faces, im.width)
    fill = a[m].reshape(-1, a.shape[2]).mean(0).astype(np.uint8)
    a[~m] = fill
    return Image.fromarray(a)


def webp(im: Image.Image, q: int) -> bytes:
    b = io.BytesIO()
    im.save(b, "WEBP", quality=q, method=6)
    return b.getvalue()


# ---- writing glTF --------------------------------------------------------------------------------------------


@dataclass
class Piece:
    name: str
    mesh: Mesh
    pos: np.ndarray  # metres
    w: np.ndarray | None
    faces: list[int]
    image: bytes | None
    normal: bytes | None = None
    rough: float = 0.8
    colour: tuple[float, float, float] = (1, 1, 1)
    alpha: str = ""  # "MASK": cut out (hair); "BLEND": soft (brows)
    both: bool = False  # drawn from both sides (the inside of a sleeve)


class Glb:
    def __init__(self) -> None:
        self.bin = bytearray()
        self.j: dict = {
            "asset": {"version": "2.0", "generator": "scripts/build_people.py",
                      "copyright": "CC0: made from MakeHuman's public domain human model, clothes and hair"},
            "extensionsUsed": ["KHR_mesh_quantization", "EXT_texture_webp"],
            "extensionsRequired": ["KHR_mesh_quantization", "EXT_texture_webp"],
            "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "textures": [], "images": [],
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
            "accessors": [], "bufferViews": [],
        }

    def view(self, data: bytes, target: int | None = None, stride: int | None = None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            v["target"] = target
        if stride:
            v["byteStride"] = stride
        self.bin += data
        self.j["bufferViews"].append(v)
        return len(self.j["bufferViews"]) - 1

    def accessor(self, a: np.ndarray, kind: str, comp: int, *, norm=False, target=None, stride=None, minmax=False) -> int:
        acc = {"bufferView": self.view(a.tobytes(), target, stride), "componentType": comp, "count": len(a), "type": kind}
        if norm:
            acc["normalized"] = True
        if minmax:
            acc["min"], acc["max"] = [float(x) for x in a.min(0)], [float(x) for x in a.max(0)]
        self.j["accessors"].append(acc)
        return len(self.j["accessors"]) - 1

    def texture(self, data: bytes) -> int:
        self.j["images"].append({"bufferView": self.view(data), "mimeType": "image/webp"})
        self.j["textures"].append({"sampler": 0, "extensions": {"EXT_texture_webp": {"source": len(self.j["images"]) - 1}}})
        return len(self.j["textures"]) - 1

    def add(self, p: Piece) -> int:
        """One mesh node for the piece."""
        n = normals(p.pos, p.mesh.f)
        ids: dict[tuple[int, int], int] = {}
        idx: list[int] = []
        for k in p.faces:
            q = [ids.setdefault(c, len(ids)) for c in p.mesh.f[k]]
            for a in range(1, len(q) - 1):
                idx += [q[0], q[a], q[a + 1]]
        vi = np.array([a for a, _ in ids])
        ti = np.array([b for _, b in ids])
        pos = np.round(p.pos[vi] * 8192) / 8192
        uv = p.mesh.vt[ti].copy()
        uv[:, 1] = 1 - uv[:, 1]
        attr = {
            "POSITION": self.accessor(pos.astype(np.float32), "VEC3", 5126, target=34962, minmax=True),
            "NORMAL": self.accessor(np.pad(np.round(n[vi] * 127).astype(np.int8), ((0, 0), (0, 1))), "VEC3", 5120, norm=True,
                                    target=34962, stride=4),
            "TEXCOORD_0": self.accessor(np.round(np.clip(uv, 0, 1) * 65535).astype(np.uint16), "VEC2", 5123, norm=True, target=34962),
        }
        if p.w is not None:
            top = np.argsort(-p.w[vi], axis=1)[:, :4]
            ww = np.take_along_axis(p.w[vi], top, 1)
            ww = np.round(ww / ww.sum(1, keepdims=True) * 255).astype(int)
            ww[:, 0] += 255 - ww.sum(1)
            attr["JOINTS_0"] = self.accessor(np.where(ww > 0, top, 0).astype(np.uint8), "VEC4", 5121, target=34962)
            attr["WEIGHTS_0"] = self.accessor(ww.astype(np.uint8), "VEC4", 5121, norm=True, target=34962)
        mat: dict = {"name": p.name, "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": p.rough,
                                                             "baseColorFactor": [*p.colour, 1]}}
        if p.image:
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": self.texture(p.image)}
        if p.normal:
            mat["normalTexture"] = {"index": self.texture(p.normal), "scale": 0.8}
        if p.alpha == "MASK":
            mat.update(alphaMode="MASK", alphaCutoff=0.42)
        elif p.alpha:
            mat["alphaMode"] = p.alpha
        if p.both:
            mat["doubleSided"] = True
        self.j["materials"].append(mat)
        i16 = np.array(idx, np.uint16 if len(ids) < 65535 else np.uint32)
        self.j["meshes"].append({"name": p.name, "primitives": [{
            "attributes": attr, "material": len(self.j["materials"]) - 1,
            "indices": self.accessor(i16, "SCALAR", 5123 if i16.dtype == np.uint16 else 5125, target=34963)}]})
        self.j["nodes"].append({"name": p.name, "mesh": len(self.j["meshes"]) - 1})
        return len(self.j["nodes"]) - 1

    def save(self, path: Path) -> None:
        for k in ("materials", "textures", "images"):
            if not self.j[k]:
                del self.j[k]
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.j, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(self.bin)) + struct.pack("<I4s", len(js), b"JSON") + js
                         + struct.pack("<I4s", len(self.bin), b"BIN\0") + bytes(self.bin))
        print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB")


def normals(v: np.ndarray, faces) -> np.ndarray:
    n = np.zeros_like(v)
    for f in faces:
        i = [a for a, _ in f]
        c = np.cross(v[i[1]] - v[i[0]], v[i[-1]] - v[i[0]])
        if len(i) == 4:
            c = c + np.cross(v[i[3]] - v[i[2]], v[i[1]] - v[i[2]])
        n[i] += c
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def components(mesh: Mesh) -> np.ndarray:
    """Which separate shell each vertex belongs to, the largest first."""
    a = [f[k][0] for f in mesh.f for k in range(len(f))]
    b = [f[(k + 1) % len(f)][0] for f in mesh.f for k in range(len(f))]
    n = len(mesh.v)
    _, lab = connected_components(coo_matrix((np.ones(len(a)), (a, b)), (n, n)), directed=False)
    order = np.argsort(-np.bincount(lab))
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    return rank[lab]


# ---- the figures ---------------------------------------------------------------------------------------------


@dataclass
class Look:
    file: str
    gender: str
    years: float
    stature: float  # metres, barefoot, without hair
    suit: str
    colours: dict[str, str]  # "top" / "bottom" -> plain colour; not named: the garment's own picture
    hair: str
    hair_tint: tuple[float, float, float]
    shoes: str
    skin: str
    eyes: str
    race: dict[str, float]
    muscle: float = 0.5
    weight: float = 0.5
    ideal: float = 0.6
    brows: tuple[float, float, float] = (0.16, 0.09, 0.05)
    warm: tuple[float, float, float] = (1.0, 0.9, 0.82)  # the skin pictures are photographed cool and pale


LOOKS = [
    Look("woman", "female", 32, 1.66, "female_casualsuit01", {"top": "#a9553c"}, "braid01", (0.95, 0.8, 0.7), "shoes05",
         "young_caucasian_female/young_lightskinned_female_diffuse.png", "brownlight", {"caucasian": 0.7, "asian": 0.3},
         weight=0.45, brows=(0.1, 0.06, 0.04)),
    Look("man", "male", 36, 1.78, "male_casualsuit01", {}, "short02", (0.62, 0.52, 0.44), "shoes01",
         "young_caucasian_male/young_lightskinned_male_diffuse.png", "brownlight", {"caucasian": 0.8, "african": 0.2}, weight=0.48),
    Look("child-3", "male", 3, 0.98, "male_casualsuit06", {"top": "#6f9a84"}, "short03", (1.0, 0.82, 0.62), "shoes06",
         "young_caucasian_male/young_lightskinned_male_diffuse.png", "bluegreen", {"caucasian": 1}, brows=(0.3, 0.17, 0.09)),
    Look("child-6", "female", 6, 1.16, "male_casualsuit06", {"top": "#cf9a3c"}, "long01", (0.9, 0.78, 0.68), "shoes06",
         "young_asian_female/young_lightskinned_female_diffuse3.png", "brownlight", {"asian": 0.6, "caucasian": 0.4}),
    Look("child-10", "male", 10, 1.4, "male_casualsuit04", {"top": "#5d7f9c"}, "short04", (0.7, 0.62, 0.56), "shoes05",
         "young_african_male/young_darkskinned_male_diffuse.png", "brownlight", {"african": 0.7, "caucasian": 0.3},
         brows=(0.05, 0.03, 0.02), warm=(1.12, 1.06, 1.0)),
]


def figure(src: Source, k: Look) -> None:
    v = src.shape(k.gender, k.years, k.muscle, k.weight, k.race, k.ideal)
    suit_dir, shoe_dir, hair_dir = src.sys / "clothes" / k.suit, src.sys / "clothes" / k.shoes, src.sys / "hair" / k.hair
    suit, shoes, hair = (read_obj(d / f"{d.name}.obj") for d in (suit_dir, shoe_dir, hair_dir))
    f_suit, f_shoes, f_hair = (read_mhclo(d / f"{d.name}.mhclo") for d in (suit_dir, shoe_dir, hair_dir))
    p_suit, w_suit = dress(src, v, f_suit)
    p_shoes, w_shoes = dress(src, v, f_shoes)
    p_hair, w_hair = dress(src, v, f_hair)
    body = [i for i, g in enumerate(src.base.group) if g == "body"]
    ids = sorted({a for i in body for a, _ in src.base.f[i]})
    scale = k.stature / (v[ids][:, 1].max() - v[ids][:, 1].min())
    floor = p_shoes[:, 1].min()

    def metres(p: np.ndarray) -> np.ndarray:
        q = p.copy()
        q[:, 1] -= floor
        return q * scale

    # Skin shows at the head, the neck and what the clothes leave of the arms: everything they cover goes, but for
    # a narrow band inside the collar and the sleeves, so no gap opens there when the figure moves.
    gone = f_suit.delete | f_shoes.delete | f_hair.delete
    for _ in range(2):
        edge = {a for i in body for a, _ in src.base.f[i] if any(b not in gone for b, _ in src.base.f[i])}
        gone -= edge
    shown = {src.bones.index(b) for b in src.bones
             if re.match(r"head|neck|hand|lowerarm|upperarm|thumb|index|middle|ring|pinky|clavicle|spine_03", b)}
    lead = src.weights.argmax(1)
    skin_faces = [i for i in body if not any(a in gone or lead[a] not in shown for a, _ in src.base.f[i])]

    # the socks end just inside the trouser legs
    hem = p_suit[:, 1].min()
    shoe_comp = components(shoes)
    tall = {c for c in range(shoe_comp.max() + 1) if p_shoes[shoe_comp == c][:, 1].max() > hem + 0.4}
    shoe_faces = [i for i, f in enumerate(shoes.f)
                  if shoe_comp[f[0][0]] not in tall or max(p_shoes[a][1] for a, _ in f) < hem + 0.25]

    comp = components(suit)
    mid = v[ids][:, 1].min() + 0.56 * (v[ids][:, 1].max() - v[ids][:, 1].min())
    colours: dict[int, str | None] = {}
    for c in range(comp.max() + 1):
        colours[c] = k.colours.get("top" if p_suit[comp == c][:, 1].mean() > mid else "bottom")
    size = 1024 if k.stature > 1.5 else 512
    skin = Image.open(src.sys / "skins" / k.skin).convert("RGB").resize((1024, 1024), Image.LANCZOS)
    skin = Image.fromarray(np.clip(np.array(skin, float) * np.array(k.warm), 0, 255).astype(np.uint8))
    norm = suit_dir / f"{k.suit}_normal.png"
    hair_im = Image.open(hair_dir / f"{k.hair}_diffuse.png").convert("RGBA").resize((512, 512), Image.LANCZOS)
    shoe_im = Image.open(shoe_dir / f"{k.shoes}_diffuse.png").convert("RGB").resize((512, 512), Image.LANCZOS)
    eye_dir = src.sys / "eyes"
    eyes = read_obj(eye_dir / "low-poly" / "low-poly.obj")
    p_eyes, w_eyes = dress(src, v, read_mhclo(eye_dir / "low-poly" / "low-poly.mhclo"))
    brow_dir = src.sys / "eyebrows" / "eyebrow001"
    brows = read_obj(brow_dir / "eyebrow001.obj")
    p_brows, w_brows = dress(src, v, read_mhclo(brow_dir / "eyebrow001.mhclo"))

    pieces = [
        Piece("skin", src.base, metres(v), src.weights, skin_faces, webp(only_used(skin, src.base, skin_faces), 80), rough=0.62),
        Piece("clothes", suit, metres(p_suit), w_suit, list(range(len(suit.f))),
              webp(garment_picture(suit_dir, k.suit, suit, comp, colours, size), 78),
              webp(Image.open(norm).convert("RGB").resize((512, 512), Image.LANCZOS), 72) if norm.exists() else None, rough=0.9, both=True),
        Piece("shoes", shoes, metres(p_shoes), w_shoes, shoe_faces, webp(shoe_im, 76), rough=0.7),
        Piece("hair", hair, metres(p_hair), w_hair, list(range(len(hair.f))), webp(hair_im, 76), rough=0.72, colour=k.hair_tint, alpha="MASK", both=True),
        Piece("eyes", eyes, metres(p_eyes), w_eyes, list(range(len(eyes.f))),
              webp(Image.open(eye_dir / "materials" / f"{k.eyes}_eye.png").convert("RGB").resize((256, 256), Image.LANCZOS), 82), rough=0.3,
              colour=(0.82, 0.8, 0.78)),
        Piece("brows", brows, metres(p_brows), w_brows, list(range(len(brows.f))),
              webp(Image.open(brow_dir / "eyebrow001.png").convert("RGBA").resize((256, 128), Image.LANCZOS), 80), rough=0.9,
              colour=k.brows, alpha="BLEND"),
    ]
    g = Glb()
    joints = metres(src.joints(v))
    joints[0] = 0
    n0 = 0
    for b, p in zip(src.bones, joints):
        parent = src.rig[b]["parent"]
        rel = p - (joints[src.bones.index(parent)] if parent else 0)
        g.j["nodes"].append({"name": b, "translation": [round(float(x), 5) for x in rel]})
        if parent:
            g.j["nodes"][src.bones.index(parent)].setdefault("children", []).append(len(g.j["nodes"]) - 1)
    ibm = np.tile(np.eye(4, dtype=np.float32), (len(joints), 1, 1))
    ibm[:, 3, :3] = -joints  # column major: the translation is the last row here
    acc = g.accessor(ibm.reshape(-1, 16), "MAT4", 5126)
    g.j["skins"] = [{"joints": list(range(len(src.bones))), "inverseBindMatrices": acc, "skeleton": n0}]
    roots = [n0]
    for p in pieces:
        i = g.add(p)
        g.j["nodes"][i]["skin"] = 0
        roots.append(i)
    g.j["scenes"][0]["nodes"] = roots
    g.save(OUT / f"{k.file}.glb")


def shoe_pair(src: Source, name: str, asset: str, length: float, years: float, gender: str) -> None:
    """A pair of empty shoes, standing side by side, `length` metres from heel to toe."""
    v = src.shape(gender, years, 0.5, 0.5, {"caucasian": 1}, 0.5)
    d = src.sys / "clothes" / asset
    m = read_obj(d / f"{asset}.obj")
    pos, _ = dress(src, v, read_mhclo(d / f"{asset}.mhclo"))
    comp = components(m)
    top = {c: pos[comp == c][:, 1].max() for c in range(comp.max() + 1)}
    print(asset, {c: (int((comp == c).sum()), round(float(top[c]), 2), round(float(pos[comp == c][:, 0].mean()), 2)) for c in top})
    low = pos[:, 1].min()
    sock = {c for c in top if top[c] - low > 1.35 * (years / 25 if years < 25 else 1) ** 0.4}
    faces = [k for k, f in enumerate(m.f) if comp[f[0][0]] not in sock]
    used = np.array(sorted({a for k in faces for a, _ in m.f[k]}))
    out = pos.copy()
    for side in (1, -1):
        sel = used[np.sign(pos[used][:, 0]) == side]
        q = pos[sel] - [pos[sel][:, 0].mean(), low, pos[sel][:, 2].mean()]
        # turn each shoe to point straight ahead: along its longest direction seen from above
        _, _, vt = np.linalg.svd(q[:, [0, 2]] - q[:, [0, 2]].mean(0), full_matrices=False)
        ax = vt[0] if vt[0][1] > 0 else -vt[0]
        t = np.arctan2(ax[0], ax[1])
        c, s = np.cos(t), np.sin(t)
        q[:, [0, 2]] = q[:, [0, 2]] @ np.array([[c, s], [-s, c]])
        q *= length / np.ptp(q[:, 2])
        q[:, 2] -= (q[:, 2].max() + q[:, 2].min()) / 2
        q[:, 0] += side * (np.ptp(q[:, 0]) / 2 + 0.008) - (q[:, 0].max() + q[:, 0].min()) / 2
        out[sel] = q
    im = webp(Image.open(d / f"{asset}_diffuse.png").convert("RGB").resize((512, 512), Image.LANCZOS), 78)
    g = Glb()
    g.j["scenes"][0]["nodes"] = [g.add(Piece("shoes", m, out, None, faces, im, rough=0.68))]
    g.j["materials"][0]["doubleSided"] = True
    g.save(OUT / f"{name}.glb")


def main() -> None:
    src = Source(Path(sys.argv[1]))
    OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[2:])
    for k in LOOKS:
        if not only or k.file in only:
            figure(src, k)
    for name, asset, length, years, gender in (
        ("shoes-adult", "shoes01", 0.30, 30, "male"),
        ("shoes-child", "shoes06", 0.185, 5, "female"),
    ):
        if not only or name in only:
            shoe_pair(src, name, asset, length, years, gender)


if __name__ == "__main__":
    main()
