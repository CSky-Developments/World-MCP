"""Authoritative Minecraft block registry built directly from local Minecraft client JAR (26.3.jar).

Extracts real blockstate properties, model textures, geometric shape classes,
biome tint channels, and perceptual Oklab colors for accurate generation,
blockstate solving, linting, rendering, and version validation.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
CACHE_DIR = HERE / "_cache"
CACHE_FILE = CACHE_DIR / "mc_26_3_registry.json"

VERSION_DATA_VERSIONS: Dict[str, int] = {
    "1.21.4": 4189,
    "1.21.5": 4325,
    "1.21.6": 4435,
    "1.21.7": 4438,
    "1.21.8": 4440,
    "1.21.9": 4554,
    "1.21.10": 4556,
    "1.21.11": 4671,
    "26.1": 4786,
    "26.1.2": 4786,
    "26.2": 4903,
    "26.3": 5023,
    "26.4": 5136,
    "26.4.1": 5141,
}

# Known minimum DataVersions for modern blocks (fallback assumes 1.21.4 = 4189)
_KNOWN_MIN_DV_PREFIXES: List[Tuple[str, int]] = [
    ("poplar_", 5023),
    ("red_poplar_", 5023),
    ("orange_poplar_", 5023),
    ("yellow_poplar_", 5023),
    ("cushion", 5023),
    ("wool_stairs", 5023),
    ("wool_slab", 5023),
    ("concrete_stairs", 5023),
    ("concrete_slab", 5023),
    ("iron_chain", 4671),
    ("copper_chain", 4671),
    ("copper_lantern", 4671),
    ("copper_bars", 4671),
    ("copper_torch", 4671),
    ("sulfur", 4903),
    ("cinnabar", 4903),
    ("packed_ice_bricks", 5136),
    ("snow_bricks", 5136),
    ("pale_oak_", 4189),
    ("resin_", 4189),
    ("creaking_", 4189),
    ("leaf_litter", 4325),
    ("wildflowers", 4325),
    ("firefly_bush", 4325),
    ("bush", 4325),
    ("short_dry_grass", 4325),
    ("tall_dry_grass", 4325),
    ("cactus_flower", 4325),
    ("dried_ghast", 4435),
]

_LIGHT_LEVELS: Dict[str, int] = {
    "glowstone": 15,
    "sea_lantern": 15,
    "shroomlight": 15,
    "ochre_froglight": 15,
    "verdant_froglight": 15,
    "pearlescent_froglight": 15,
    "lantern": 15,
    "jack_o_lantern": 15,
    "beacon": 15,
    "lava": 15,
    "fire": 15,
    "torch": 14,
    "wall_torch": 14,
    "end_rod": 14,
    "campfire": 15,
    "soul_campfire": 10,
    "soul_lantern": 10,
    "soul_torch": 10,
    "soul_wall_torch": 10,
    "soul_fire": 10,
    "crying_obsidian": 10,
    "glow_lichen": 7,
    "magma_block": 3,
    "amethyst_cluster": 5,
    "large_amethyst_bud": 4,
    "medium_amethyst_bud": 2,
    "small_amethyst_bud": 1,
    "redstone_lamp": 15,
    "copper_lantern": 15,
    "copper_torch": 14,
    "light": 15,
}

_GRAVITY_BLOCKS = {
    "sand",
    "red_sand",
    "gravel",
    "suspicious_sand",
    "suspicious_gravel",
    "anvil",
    "chipped_anvil",
    "damaged_anvil",
    "dragon_egg",
    "pointed_dripstone",
    "scaffolding",
}

_NON_FULL_SHAPES = {
    "air",
    "stair",
    "slab",
    "wall",
    "fence",
    "fence_gate",
    "pane_or_bars",
    "trapdoor",
    "door",
    "lantern",
    "chain",
    "torch",
    "foliage_cross",
    "liquid",
    "carpet",
    "crop",
    "campfire",
    "banner",
    "sign",
    "bed",
    "button",
    "pressure_plate",
    "rail",
    "candle",
    "flower_pot",
    "bell",
    "ladder",
    "vine",
    "snow_layer",
    "amethyst_bud",
}

_STATE_RE = re.compile(r"^(?:minecraft:)?([a-z0-9_]+)(?:\[(.*)\])?$")

_GRASS_TINT_BLOCKS = {
    "grass_block",
    "short_grass",
    "tall_grass",
    "fern",
    "large_fern",
    "sugar_cane",
    "bush",
}
_FOLIAGE_TINT_BLOCKS = {
    "oak_leaves",
    "jungle_leaves",
    "acacia_leaves",
    "dark_oak_leaves",
    "mangrove_leaves",
    "vine",
}
_FIXED_LEAF_TINTS = {
    "spruce_leaves": (97, 153, 97),
    "birch_leaves": (128, 167, 85),
    "lily_pad": (32, 128, 48),
}


def srgb_to_linear(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_oklab(r: int, g: int, b: int) -> Tuple[float, float, float]:
    lr = srgb_to_linear(r / 255.0)
    lg = srgb_to_linear(g / 255.0)
    lb = srgb_to_linear(b / 255.0)
    l = 0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb
    m = 0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb
    s = 0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb
    l_ = math.copysign(abs(l) ** (1.0 / 3.0), l)
    m_ = math.copysign(abs(m) ** (1.0 / 3.0), m)
    s_ = math.copysign(abs(s) ** (1.0 / 3.0), s)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return (round(L, 4), round(a, 4), round(bb, 4))


def hex_to_rgb(hex_str: str) -> Tuple[int, int, int]:
    s = hex_str.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str}")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def parse_blockstate(state: str) -> Tuple[str, Dict[str, str]]:
    """Parse 'minecraft:oak_stairs[facing=north,half=bottom]' -> ('oak_stairs', {...})."""
    s = state.strip()
    m = _STATE_RE.match(s)
    if not m:
        raise ValueError(f"Invalid blockstate syntax: {state!r}")
    name = m.group(1)
    props: Dict[str, str] = {}
    if m.group(2):
        for kv in m.group(2).split(","):
            kv = kv.strip()
            if not kv:
                continue
            if "=" not in kv:
                raise ValueError(f"Invalid property {kv!r} in blockstate {state!r}")
            k, v = kv.split("=", 1)
            props[k.strip()] = v.strip()
    return name, props


def format_blockstate(name: str, props: Optional[Dict[str, str]] = None, namespace: bool = True) -> str:
    bare = name.split(":", 1)[1] if ":" in name else name
    prefix = f"minecraft:{bare}" if namespace else bare
    if not props:
        return prefix
    items = ",".join(f"{k}={props[k]}" for k in sorted(props.keys()))
    return f"{prefix}[{items}]"


def canonicalize_blockstate(state: str) -> str:
    name, props = parse_blockstate(state)
    return format_blockstate(name, props, namespace=True)


_DOWNGRADE_PRE_4671: Dict[str, str] = {
    "iron_chain": "chain",
    "copper_chain": "chain",
    "copper_lantern": "lantern",
    "copper_bars": "iron_bars",
    "copper_torch": "torch",
}

_DOWNGRADE_PRE_5023: Dict[str, str] = {
    "poplar_planks": "birch_planks",
    "poplar_log": "birch_log",
    "poplar_wood": "birch_wood",
    "poplar_slab": "birch_slab",
    "poplar_stairs": "birch_stairs",
    "red_poplar_leaves": "oak_leaves",
    "orange_poplar_leaves": "oak_leaves",
    "yellow_poplar_leaves": "birch_leaves",
}


def downgrade_blockstate_for_version(state: str, target_version: str) -> str:
    """Remap newer block IDs to older equivalents while preserving compatible properties."""
    target_dv = VERSION_DATA_VERSIONS.get(target_version, 4189)
    name, props = parse_blockstate(state)
    new_name = name
    if target_dv < 5023 and new_name in _DOWNGRADE_PRE_5023:
        new_name = _DOWNGRADE_PRE_5023[new_name]
    if target_dv < 4671 and new_name in _DOWNGRADE_PRE_4671:
        new_name = _DOWNGRADE_PRE_4671[new_name]
    return format_blockstate(new_name, props, namespace=True)


@dataclass
class BlockInfo:
    name: str
    shape: str = "full"
    properties: Dict[str, List[str]] = field(default_factory=dict)
    texture: str = ""
    top_texture: str = ""
    side_texture: str = ""
    rgb: List[int] = field(default_factory=lambda: [128, 128, 128])
    oklab: List[float] = field(default_factory=lambda: [0.5, 0.0, 0.0])
    tex_std: float = 0.0
    is_air: bool = False
    is_solid: bool = True
    is_full_opaque: bool = True
    is_fragile: bool = False
    is_gravity: bool = False
    is_liquid: bool = False
    is_transparent: bool = False
    light_level: int = 0
    biome_tint: str = "none"
    min_dv: int = 4189
    waterloggable: bool = False
    needs_support_below: bool = False
    needs_ceiling_or_floor: bool = False


def _infer_shape(name: str, props: Dict[str, List[str]]) -> str:
    if name in ("air", "cave_air", "void_air", "structure_void", "light"):
        return "air"
    if name in ("water", "lava", "bubble_column"):
        return "liquid"
    if name.endswith("_stairs"):
        return "stair"
    if name.endswith("_slab"):
        return "slab"
    if name.endswith("_wall") and not name.endswith("_sign") and "torch" not in name and "banner" not in name and "fan" not in name and "head" not in name and "skull" not in name:
        return "wall"
    if name.endswith("_fence_gate"):
        return "fence_gate"
    if name.endswith("_fence"):
        return "fence"
    if name.endswith("_pane") or name.endswith("_bars"):
        return "pane_or_bars"
    if name.endswith("_trapdoor"):
        return "trapdoor"
    if name.endswith("_door"):
        return "door"
    if name.endswith("lantern"):
        return "lantern"
    if name.endswith("chain"):
        return "chain"
    if name.endswith("torch"):
        return "torch"
    if name.endswith("_carpet") or name == "moss_carpet" or name == "pale_moss_carpet":
        return "carpet"
    if name == "snow":
        return "snow_layer"
    if name.endswith("_leaves"):
        return "leaves"
    if name.endswith("_campfire") or name == "campfire":
        return "campfire"
    if name.endswith("_banner"):
        return "banner"
    if name.endswith("_sign"):
        return "sign"
    if name.endswith("_bed"):
        return "bed"
    if name.endswith("_button"):
        return "button"
    if name.endswith("_pressure_plate"):
        return "pressure_plate"
    if name.endswith("rail"):
        return "rail"
    if name.endswith("_candle") or name == "candle":
        return "candle"
    if name == "ladder":
        return "ladder"
    if name in ("vine", "weeping_vines", "weeping_vines_plant", "twisting_vines", "twisting_vines_plant", "glow_lichen", "sculk_vein"):
        return "vine"
    if name.startswith("potted_") or name == "flower_pot":
        return "flower_pot"
    if name == "bell":
        return "bell"
    if "amethyst_bud" in name or name == "amethyst_cluster":
        return "amethyst_bud"
    if name in ("wheat", "carrots", "potatoes", "beetroots", "torchflower_crop", "pitcher_crop", "nether_wart"):
        return "crop"
    if name in (
        "short_grass", "tall_grass", "fern", "large_fern", "dead_bush", "bush",
        "short_dry_grass", "tall_dry_grass", "dandelion", "poppy", "blue_orchid",
        "allium", "azure_bluet", "red_tulip", "orange_tulip", "white_tulip",
        "pink_tulip", "oxeye_daisy", "cornflower", "lily_of_the_valley",
        "wither_rose", "torchflower", "sunflower", "lilac", "rose_bush", "peony",
        "pink_petals", "wildflowers", "leaf_litter", "firefly_bush", "sugar_cane",
        "sweet_berry_bush", "seagrass", "tall_seagrass", "kelp", "kelp_plant",
        "brown_mushroom", "red_mushroom", "crimson_fungus", "warped_fungus",
        "crimson_roots", "warped_roots", "nether_sprouts", "lily_pad", "cactus_flower",
    ) or name.endswith("_sapling") or name == "azalea" or name == "flowering_azalea" or name == "bamboo":
        return "foliage_cross"
    if name.endswith("_glass"):
        return "full"
    return "full"


def _infer_min_dv(name: str) -> int:
    for prefix, dv in _KNOWN_MIN_DV_PREFIXES:
        if name.startswith(prefix) or name.endswith(prefix) or name == prefix:
            return dv
    return 4189


def _find_mc_jar() -> Optional[Tuple[str, Path]]:
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    versions_dir = Path(appdata) / ".minecraft" / "versions"
    for ver in ("26.3", "26.4.1", "26.2", "26.1.2", "1.21.11", "1.21.4"):
        p = versions_dir / ver / f"{ver}.jar"
        if p.exists():
            return ver, p
    return None


def _parse_blockstate_props(bs_data: Dict[str, Any]) -> Dict[str, List[str]]:
    props: Dict[str, set] = {}
    if "variants" in bs_data:
        for key in bs_data["variants"].keys():
            if not key:
                continue
            for kv in key.split(","):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    props.setdefault(k.strip(), set()).add(v.strip())
    if "multipart" in bs_data:
        for part in bs_data["multipart"]:
            when = part.get("when")
            if isinstance(when, dict):
                _collect_when_props(when, props)
    return {k: sorted(v) for k, v in sorted(props.items())}


def _collect_when_props(when: Dict[str, Any], props: Dict[str, set]) -> None:
    for k, v in when.items():
        if k in ("OR", "AND") and isinstance(v, list):
            for sub in v:
                if isinstance(sub, dict):
                    _collect_when_props(sub, props)
        elif isinstance(v, str):
            for val in v.split("|"):
                props.setdefault(k, set()).add(val)
        elif isinstance(v, bool):
            props.setdefault(k, set()).add("true" if v else "false")


def _extract_model_name(bs_data: Dict[str, Any]) -> Optional[str]:
    if "variants" in bs_data:
        for val in bs_data["variants"].values():
            entry = val[0] if isinstance(val, list) else val
            if isinstance(entry, dict) and "model" in entry:
                return entry["model"]
    if "multipart" in bs_data:
        for part in bs_data["multipart"]:
            app = part.get("apply")
            entry = app[0] if isinstance(app, list) else app
            if isinstance(entry, dict) and "model" in entry:
                return entry["model"]
    return None


def _resolve_model_textures(zf: zipfile.ZipFile, model_ref: str, name_set: set, cache: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    key = model_ref.replace("minecraft:", "")
    if key in cache:
        return cache[key]
    path = f"assets/minecraft/{key}.json" if key.startswith("models/") else f"assets/minecraft/models/{key}.json"
    if path not in name_set:
        cache[key] = {}
        return {}
    try:
        data = json.loads(zf.read(path))
    except Exception:
        cache[key] = {}
        return {}
    tex: Dict[str, str] = {}
    parent = data.get("parent")
    if isinstance(parent, str):
        tex.update(_resolve_model_textures(zf, parent, name_set, cache))
    for k, v in data.get("textures", {}).items():
        if isinstance(v, str):
            tex[k] = v
    # Resolve #references
    for _ in range(4):
        changed = False
        for k, v in list(tex.items()):
            if v.startswith("#") and v[1:] in tex:
                tex[k] = tex[v[1:]]
                changed = True
        if not changed:
            break
    cache[key] = tex
    return tex


def _strip_tex_prefix(tex_ref: str) -> str:
    s = tex_ref.replace("minecraft:", "")
    if s.startswith("block/"):
        s = s[6:]
    return s


def _sample_colormap(zf: zipfile.ZipFile, name_set: set, cmap: str, fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    path = f"assets/minecraft/textures/colormap/{cmap}.png"
    if path not in name_set:
        return fallback
    with zf.open(path) as f:
        cm = Image.open(io.BytesIO(f.read())).convert("RGBA")
    t, d = 0.8, 0.32
    r, g, b, _ = cm.getpixel((int((1.0 - t) * 255), int((1.0 - d) * 255)))
    return (r, g, b)


def _compute_png_stats(
    zf: zipfile.ZipFile,
    name_set: set,
    tex_name: str,
    tint_rgb: Optional[Tuple[int, int, int]] = None,
) -> Tuple[List[int], List[float], float, bool]:
    path = f"assets/minecraft/textures/block/{tex_name}.png"
    if not tex_name or path not in name_set:
        return [128, 128, 128], [0.5, 0.0, 0.0], 0.0, False
    with zf.open(path) as f:
        im = Image.open(io.BytesIO(f.read())).convert("RGBA")
    w, h = im.size
    if h > w:
        im = im.crop((0, 0, w, w))
    arr = np.asarray(im, dtype=np.float32)
    alpha = arr[:, :, 3]
    mask = alpha > 16
    if not np.any(mask):
        return [128, 128, 128], [0.5, 0.0, 0.0], 0.0, True
    rgb_px = arr[:, :, :3][mask]
    if tint_rgb is not None:
        rgb_px = rgb_px * (np.array(tint_rgb, dtype=np.float32) / 255.0)
    mean_rgb = np.clip(rgb_px.mean(axis=0), 0, 255)
    r, g, b = int(round(mean_rgb[0])), int(round(mean_rgb[1])), int(round(mean_rgb[2]))
    std_val = float(rgb_px.std())
    has_trans = bool(np.any(alpha < 250))
    oklab = list(rgb_to_oklab(r, g, b))
    return [r, g, b], oklab, round(std_val, 2), has_trans


def _build_registry_from_jar(jar_path: Path, mc_version: str) -> Dict[str, Any]:
    blocks: Dict[str, Dict[str, Any]] = {}
    model_cache: Dict[str, Dict[str, str]] = {}
    with zipfile.ZipFile(jar_path) as zf:
        name_set = set(zf.namelist())
        grass_tint = _sample_colormap(zf, name_set, "grass", (145, 189, 89))
        foliage_tint = _sample_colormap(zf, name_set, "foliage", (119, 171, 47))
        water_tint = (63, 118, 228)

        bs_files = sorted(n for n in name_set if n.startswith("assets/minecraft/blockstates/") and n.endswith(".json"))
        for path in bs_files:
            name = Path(path).stem
            try:
                bs_data = json.loads(zf.read(path))
            except Exception:
                continue
            props = _parse_blockstate_props(bs_data)
            shape = _infer_shape(name, props)
            model_ref = _extract_model_name(bs_data)
            tex_map = _resolve_model_textures(zf, model_ref, name_set, model_cache) if model_ref else {}

            raw_tex = (
                tex_map.get("all")
                or tex_map.get("side")
                or tex_map.get("wall")
                or tex_map.get("cross")
                or tex_map.get("plant")
                or tex_map.get("pane")
                or tex_map.get("texture")
                or tex_map.get("top")
                or tex_map.get("front")
                or tex_map.get("particle")
                or name
            )
            raw_top = tex_map.get("top") or tex_map.get("end") or raw_tex
            raw_side = tex_map.get("side") or raw_tex
            tex_name = _strip_tex_prefix(raw_tex)
            top_name = _strip_tex_prefix(raw_top)
            side_name = _strip_tex_prefix(raw_side)

            # Handle special built-in animated liquids / grass block / ripe wheat
            if name == "water":
                tex_name = top_name = side_name = "water_still"
            elif name == "lava":
                tex_name = top_name = side_name = "lava_still"
            elif name == "grass_block":
                top_name = "grass_block_top"
                side_name = "grass_block_side"
                tex_name = "grass_block_top"
            elif name == "wheat":
                tex_name = top_name = side_name = "wheat_stage7"

            biome_tint = "none"
            tint_rgb: Optional[Tuple[int, int, int]] = None
            if name in _GRASS_TINT_BLOCKS:
                biome_tint = "grass"
                tint_rgb = grass_tint
            elif name in _FOLIAGE_TINT_BLOCKS:
                biome_tint = "foliage"
                tint_rgb = foliage_tint
            elif name in _FIXED_LEAF_TINTS:
                biome_tint = "fixed"
                tint_rgb = _FIXED_LEAF_TINTS[name]
            elif name == "water":
                biome_tint = "water"
                tint_rgb = water_tint

            rgb, oklab, tex_std, has_trans = _compute_png_stats(zf, name_set, tex_name, tint_rgb)

            is_air = shape == "air"
            is_liquid = shape == "liquid"
            is_transparent = (
                is_air
                or is_liquid
                or shape in _NON_FULL_SHAPES
                or shape == "leaves"
                or "glass" in name
                or name in ("ice", "packed_ice" if False else "barrier", "slime_block", "honey_block", "spawner", "iron_bars")
                or has_trans
            )
            is_solid = not (
                is_air
                or is_liquid
                or shape in (
                    "foliage_cross", "carpet", "crop", "torch", "vine",
                    "button", "pressure_plate", "rail", "sign", "banner",
                    "amethyst_bud", "snow_layer", "ladder",
                )
            )
            is_full_opaque = (
                shape == "full"
                and not is_air
                and not is_liquid
                and "glass" not in name
                and name not in ("ice", "barrier", "spawner", "slime_block", "honey_block")
                and not has_trans
            )
            is_fragile = shape in (
                "foliage_cross", "crop", "torch", "carpet", "rail",
                "pressure_plate", "flower_pot", "candle", "amethyst_bud",
                "snow_layer", "banner", "sign", "door", "bed", "button",
            )
            needs_support_below = shape in (
                "foliage_cross", "crop", "carpet", "rail", "pressure_plate",
                "flower_pot", "candle", "snow_layer", "door", "bed",
            )
            needs_ceiling_or_floor = shape in ("lantern", "torch", "bell", "amethyst_bud")
            waterloggable = "waterlogged" in props
            light_level = _LIGHT_LEVELS.get(name, 0)

            info = BlockInfo(
                name=name,
                shape=shape,
                properties=props,
                texture=tex_name,
                top_texture=top_name,
                side_texture=side_name,
                rgb=rgb,
                oklab=oklab,
                tex_std=tex_std,
                is_air=is_air,
                is_solid=is_solid,
                is_full_opaque=is_full_opaque,
                is_fragile=is_fragile,
                is_gravity=name in _GRAVITY_BLOCKS,
                is_liquid=is_liquid,
                is_transparent=is_transparent,
                light_level=light_level,
                biome_tint=biome_tint,
                min_dv=_infer_min_dv(name),
                waterloggable=waterloggable,
                needs_support_below=needs_support_below,
                needs_ceiling_or_floor=needs_ceiling_or_floor,
            )
            blocks[name] = asdict(info)

        # Ensure air & barrier always exist cleanly
        if "air" not in blocks:
            blocks["air"] = asdict(BlockInfo(name="air", shape="air", is_air=True, is_solid=False, is_full_opaque=False, is_transparent=True))

    return {
        "source_version": mc_version,
        "data_version": VERSION_DATA_VERSIONS.get(mc_version, 5023),
        "block_count": len(blocks),
        "grass_tint": list(grass_tint),
        "foliage_tint": list(foliage_tint),
        "water_tint": list(water_tint),
        "blocks": blocks,
    }


def _fallback_registry() -> Dict[str, Any]:
    """Minimal built-in fallback if no local Minecraft JAR is present."""
    seeds = [
        ("air", "air", [0, 0, 0]),
        ("barrier", "full", [220, 220, 220]),
        ("bedrock", "full", [85, 85, 85]),
        ("stone", "full", [125, 125, 125]),
        ("andesite", "full", [136, 136, 136]),
        ("polished_andesite", "full", [132, 135, 134]),
        ("cobblestone", "full", [127, 127, 127]),
        ("mossy_cobblestone", "full", [110, 118, 94]),
        ("stone_bricks", "full", [122, 122, 122]),
        ("mossy_stone_bricks", "full", [115, 121, 105]),
        ("cracked_stone_bricks", "full", [118, 118, 118]),
        ("tuff", "full", [108, 109, 102]),
        ("tuff_bricks", "full", [100, 102, 95]),
        ("deepslate", "full", [80, 80, 82]),
        ("cobbled_deepslate", "full", [77, 77, 80]),
        ("polished_deepslate", "full", [72, 72, 73]),
        ("deepslate_bricks", "full", [70, 70, 71]),
        ("deepslate_tiles", "full", [54, 54, 55]),
        ("calcite", "full", [223, 224, 220]),
        ("diorite", "full", [188, 188, 188]),
        ("grass_block", "full", [145, 189, 89]),
        ("dirt", "full", [134, 96, 67]),
        ("coarse_dirt", "full", [119, 85, 59]),
        ("podzol", "full", [122, 87, 57]),
        ("rooted_dirt", "full", [144, 103, 76]),
        ("moss_block", "full", [89, 109, 45]),
        ("gravel", "full", [131, 127, 126]),
        ("sand", "full", [219, 207, 163]),
        ("water", "liquid", [63, 118, 228]),
        ("oak_log", "full", [109, 85, 50]),
        ("oak_wood", "full", [109, 85, 50]),
        ("oak_planks", "full", [162, 130, 78]),
        ("spruce_log", "full", [58, 37, 16]),
        ("spruce_wood", "full", [58, 37, 16]),
        ("spruce_planks", "full", [114, 84, 48]),
        ("dark_oak_log", "full", [60, 46, 26]),
        ("dark_oak_planks", "full", [66, 43, 20]),
        ("cherry_log", "full", [54, 33, 44]),
        ("cherry_leaves", "leaves", [229, 162, 192]),
        ("oak_leaves", "leaves", [119, 171, 47]),
        ("spruce_leaves", "leaves", [97, 153, 97]),
        ("stone_brick_stairs", "stair", [122, 122, 122]),
        ("stone_brick_slab", "slab", [122, 122, 122]),
        ("stone_brick_wall", "wall", [122, 122, 122]),
        ("spruce_stairs", "stair", [114, 84, 48]),
        ("spruce_slab", "slab", [114, 84, 48]),
        ("spruce_fence", "fence", [114, 84, 48]),
        ("lantern", "lantern", [120, 100, 70]),
        ("iron_chain", "chain", [70, 75, 85]),
    ]
    blocks = {}
    for name, shape, rgb in seeds:
        is_air = shape == "air"
        blocks[name] = asdict(
            BlockInfo(
                name=name,
                shape=shape,
                texture=name,
                top_texture=name,
                side_texture=name,
                rgb=rgb,
                oklab=list(rgb_to_oklab(*rgb)),
                is_air=is_air,
                is_solid=shape not in ("air", "liquid"),
                is_full_opaque=shape == "full",
                is_liquid=shape == "liquid",
                is_transparent=shape != "full",
                light_level=_LIGHT_LEVELS.get(name, 0),
            )
        )
    return {
        "source_version": "fallback",
        "data_version": 5023,
        "block_count": len(blocks),
        "grass_tint": [145, 189, 89],
        "foliage_tint": [119, 171, 47],
        "water_tint": [63, 118, 228],
        "blocks": blocks,
    }


class BlockRegistry:
    """Authoritative block metadata, state validator, and Oklab palette query engine."""

    def __init__(self, data: Dict[str, Any]):
        self.source_version: str = data["source_version"]
        self.data_version: int = int(data["data_version"])
        self.grass_tint: Tuple[int, int, int] = tuple(data.get("grass_tint", [145, 189, 89]))  # type: ignore
        self.foliage_tint: Tuple[int, int, int] = tuple(data.get("foliage_tint", [119, 171, 47]))  # type: ignore
        self.water_tint: Tuple[int, int, int] = tuple(data.get("water_tint", [63, 118, 228]))  # type: ignore
        self._blocks: Dict[str, BlockInfo] = {
            k: BlockInfo(**v) for k, v in data["blocks"].items()
        }

    def __len__(self) -> int:
        return len(self._blocks)

    def __contains__(self, name: str) -> bool:
        bare = name.split(":", 1)[1] if ":" in name else name
        bare = bare.split("[", 1)[0]
        return bare in self._blocks

    def get(self, state_or_name: str) -> Optional[BlockInfo]:
        bare = state_or_name.split(":", 1)[1] if ":" in state_or_name else state_or_name
        bare = bare.split("[", 1)[0]
        return self._blocks.get(bare)

    def all_blocks(self) -> Iterable[BlockInfo]:
        return self._blocks.values()

    def shape_of(self, state_or_name: str) -> str:
        info = self.get(state_or_name)
        return info.shape if info else "full"

    def is_air(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_air if info else state_or_name in ("air", "minecraft:air", "cave_air", "void_air")

    def is_solid(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_solid if info else (not self.is_air(state_or_name))

    def is_full_opaque(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_full_opaque if info else False

    def is_liquid(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_liquid if info else False

    def is_transparent(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_transparent if info else False

    def is_fragile(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_fragile if info else False

    def is_gravity(self, state_or_name: str) -> bool:
        info = self.get(state_or_name)
        return info.is_gravity if info else False

    def light_level(self, state_or_name: str) -> int:
        info = self.get(state_or_name)
        return info.light_level if info else 0

    def validate_blockstate(self, state: str, target_version: str = "26.3") -> Tuple[bool, str]:
        try:
            name, props = parse_blockstate(state)
        except ValueError as e:
            return False, str(e)
        info = self._blocks.get(name)
        if info is None:
            return False, f"Unknown block '{name}' in MC {self.source_version} registry"
        target_dv = VERSION_DATA_VERSIONS.get(target_version, 5023)
        if info.min_dv > target_dv:
            return False, f"Block '{name}' requires DataVersion >= {info.min_dv} (not in {target_version} DV {target_dv})"
        if info.properties:
            for k, v in props.items():
                if k not in info.properties:
                    if k == "waterlogged" and info.waterloggable:
                        continue
                    return False, f"Invalid property '{k}' for block '{name}'. Valid: {sorted(info.properties.keys())}"
                allowed = info.properties[k]
                if allowed and v not in allowed:
                    return False, f"Invalid value '{k}={v}' for '{name}'. Allowed: {allowed}"
        return True, "ok"

    def query_blocks(
        self,
        query: str = "",
        shape: Optional[str] = None,
        color_hex: Optional[str] = None,
        target_version: str = "26.3",
        full_opaque_only: bool = False,
        limit: int = 24,
    ) -> List[Dict[str, Any]]:
        target_dv = VERSION_DATA_VERSIONS.get(target_version, 5023)
        q = query.strip().lower()
        target_lab = rgb_to_oklab(*hex_to_rgb(color_hex)) if color_hex else None
        results: List[Tuple[float, BlockInfo]] = []
        for info in self._blocks.values():
            if info.min_dv > target_dv:
                continue
            if shape and info.shape != shape:
                continue
            if full_opaque_only and not info.is_full_opaque:
                continue
            if q and q not in info.name:
                continue
            score = 0.0
            if target_lab is not None:
                dl = info.oklab[0] - target_lab[0]
                da = info.oklab[1] - target_lab[1]
                db = info.oklab[2] - target_lab[2]
                score = math.sqrt(dl * dl + da * da + db * db)
            elif q:
                score = 0.0 if info.name == q else (0.1 if info.name.startswith(q) else 0.5 + len(info.name) * 0.001)
            else:
                score = info.oklab[0]
            results.append((score, info))
        results.sort(key=lambda item: item[0])
        return [
            {
                "name": f"minecraft:{info.name}",
                "shape": info.shape,
                "rgb": info.rgb,
                "oklab": info.oklab,
                "tex_std": info.tex_std,
                "is_full_opaque": info.is_full_opaque,
                "light_level": info.light_level,
                "properties": info.properties,
                "distance": round(score, 4),
            }
            for score, info in results[:limit]
        ]

    def build_oklab_ramp(
        self,
        start_block: str,
        end_block: str,
        steps: int = 5,
        shape: str = "full",
        target_version: str = "26.3",
    ) -> List[str]:
        a = self.get(start_block)
        b = self.get(end_block)
        if not a or not b or steps < 2:
            return []
        target_dv = VERSION_DATA_VERSIONS.get(target_version, 5023)
        candidates = [
            info
            for info in self._blocks.values()
            if info.shape == shape
            and info.min_dv <= target_dv
            and info.is_full_opaque == (shape == "full")
            and "shulker" not in info.name
            and "command" not in info.name
            and "structure" not in info.name
            and "jigsaw" not in info.name
            and "barrier" not in info.name
            and "bed" not in info.name
            and "ore" not in info.name
            and "spawner" not in info.name
            and "leaves" not in info.name
            and "infested" not in info.name
            and "tnt" not in info.name
            and "observer" not in info.name
            and "dispenser" not in info.name
            and "dropper" not in info.name
            and "piston" not in info.name
            and "furnace" not in info.name
            and "crafting" not in info.name
            and "bee" not in info.name
            and "sponge" not in info.name
            and "coral" not in info.name
        ]
        ramp: List[str] = []
        used: set = set()
        for i in range(steps):
            t = i / (steps - 1)
            tl = a.oklab[0] + (b.oklab[0] - a.oklab[0]) * t
            ta = a.oklab[1] + (b.oklab[1] - a.oklab[1]) * t
            tb = a.oklab[2] + (b.oklab[2] - a.oklab[2]) * t
            if i == 0:
                chosen = a
            elif i == steps - 1:
                chosen = b
            else:
                best = None
                best_d = 1e9
                for info in candidates:
                    if info.name in used:
                        continue
                    d = (info.oklab[0] - tl) ** 2 + (info.oklab[1] - ta) ** 2 + (info.oklab[2] - tb) ** 2
                    if d < best_d:
                        best_d = d
                        best = info
                chosen = best or a
            used.add(chosen.name)
            ramp.append(f"minecraft:{chosen.name}")
        return ramp


_GLOBAL_REGISTRY: Optional[BlockRegistry] = None


def get_registry(force_rebuild: bool = False) -> BlockRegistry:
    global _GLOBAL_REGISTRY
    if _GLOBAL_REGISTRY is not None and not force_rebuild:
        return _GLOBAL_REGISTRY
    if not force_rebuild and CACHE_FILE.exists():
        try:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if data.get("block_count", 0) > 100:
                _GLOBAL_REGISTRY = BlockRegistry(data)
                return _GLOBAL_REGISTRY
        except Exception:
            pass
    found = _find_mc_jar()
    if found is not None:
        ver, jar_path = found
        data = _build_registry_from_jar(jar_path, ver)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        _GLOBAL_REGISTRY = BlockRegistry(data)
        return _GLOBAL_REGISTRY
    _GLOBAL_REGISTRY = BlockRegistry(_fallback_registry())
    return _GLOBAL_REGISTRY
