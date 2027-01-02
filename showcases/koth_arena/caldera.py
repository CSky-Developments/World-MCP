"""Highland Caldera Fortress terrain & outer alpine forest builder (192x192x144).

Implements two builders matching Suncrest Deluxe craftsmanship:
  - build_caldera_terrain(world, painter): rocky Highland Caldera amphitheater,
    battle-worn cardinal trails, twin watertight cliff waterfalls (NE & SW)
    with solid plunge basins outside the fortified wall, and symmetric 1-block-deep
    shallow spring brooks inside the arena crossing East/West at (138, 96) and (54, 96).
  - build_outer_forest(world, painter): 40 staggered varied custom trees (spruce,
    oak, birch), ~14 mossy boulders, cliff moss/leaf overhangs, and lush clustered
    ground flora strictly outside R > 60.5.

Zero minecraft:calcite horizontal stripes, zero uniform bleacher-step rings,
zero soldier-row trees. Compatible with BOTH Minecraft 1.21.11 and 26.3.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from world_mcp.material_painter import (
    MaterialPainter,
    blob_noise_3d_hash,
    domain_warp_2d,
    fbm_2d,
    ridged_fbm_2d,
    value_noise_2d,
)
from world_mcp.organics import _place_leaf_cloud, _place_trunk_seg, place_boulder, place_custom_tree
from world_mcp.sparse_world import AIR, SparseWorld
from world_mcp.terrain import catmull_rom_spline, compute_slope_deg, thermal_erosion

from .config import (
    ARENA_INNER_R,
    BASE_GROUND_Y,
    BROOK_BED_Y,
    BROOK_WATER_Y,
    KOTH_CX,
    KOTH_CZ,
    KOTH_FLOOR_Y,
    KOTH_SPAWNS,
    RUIN_CENTERS,
    WALL_OUTER_R,
    WATERFALL_NE_SRC,
    WATERFALL_SW_SRC,
    WORLD_SIZE,
)

# Exact symmetric brook control points (strictly inside R <= 54.0).
# Crossing East road at X=137..139, Z=94..98 (center 138, 96).
_NE_BROOK_CTRL: Tuple[Tuple[float, float], ...] = (
    (124.0, 54.0),
    (132.0, 59.0),
    (136.0, 67.0),
    (139.0, 76.0),
    (140.0, 86.0),
    (138.0, 93.0),
    (138.0, 96.0),
    (138.0, 99.0),
    (137.0, 104.0),
)
# Exact 180-degree rotational mirror crossing West road at X=53..55, Z=94..98 (center 54, 96).
_SW_BROOK_CTRL: Tuple[Tuple[float, float], ...] = tuple(
    (float(WORLD_SIZE) - x, float(WORLD_SIZE) - z) for x, z in _NE_BROOK_CTRL
)

_SOIL_BLOCKS: Set[str] = {
    "minecraft:grass_block",
    "minecraft:dirt",
    "minecraft:coarse_dirt",
    "minecraft:rooted_dirt",
    "minecraft:moss_block",
    "minecraft:podzol",
}

_ROCK_BLOCKS: Set[str] = {
    "minecraft:stone",
    "minecraft:andesite",
    "minecraft:cobblestone",
    "minecraft:tuff",
    "minecraft:mossy_cobblestone",
}

_NO_OVERWRITE_FLORA_OR_WATER: Set[str] = {
    "minecraft:water",
    "minecraft:light_blue_stained_glass",
    "minecraft:white_stained_glass",
}


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _scalar_smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _rasterize_brook_mask(
    ctrl_pts: Sequence[Tuple[float, float]],
    cross_cx: int,
    seed: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Rasterize a graceful 1-block-deep spring brook mask + distance field."""
    samples = catmull_rom_spline(ctrl_pts, samples_per_seg=18)
    yy, xx = np.meshgrid(
        np.arange(WORLD_SIZE, dtype=np.float32),
        np.arange(WORLD_SIZE, dtype=np.float32),
        indexing="ij",
    )
    # Compute distance from every voxel to the spline centerline
    min_d2 = np.full((WORLD_SIZE, WORLD_SIZE), 1e9, dtype=np.float32)
    t_closest = np.zeros((WORLD_SIZE, WORLD_SIZE), dtype=np.float32)
    n_pts = len(samples)
    for i in range(n_pts - 1):
        ax, az = float(samples[i, 0]), float(samples[i, 1])
        bx, bz = float(samples[i + 1, 0]), float(samples[i + 1, 1])
        abx, abz = bx - ax, bz - az
        denom = max(1e-6, abx * abx + abz * abz)
        u = np.clip(((xx - ax) * abx + (zz := yy - az) * abz) / denom, 0.0, 1.0)
        dx = xx - (ax + u * abx)
        dz = yy - (az + u * abz)
        d2 = dx * dx + dz * dz
        better = d2 < min_d2
        min_d2 = np.where(better, d2, min_d2)
        t_val = (i + u) / max(1.0, float(n_pts - 1))
        t_closest = np.where(better, t_val, t_closest)

    dist = np.sqrt(min_d2)
    w_noise = (fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=18.0, octaves=3, seed=seed) - 0.5) * 0.85

    # Natural widening near the spring head (t~0.16) and lily pond tail (t~0.92), crisp 1.45 half-width mid-run
    half_w = (
        1.55
        + 0.70 * np.exp(-((t_closest - 0.14) / 0.10) ** 2)
        + 0.55 * np.exp(-((t_closest - 0.90) / 0.12) ** 2)
        + w_noise * 0.55
    )
    # Taper softly at very ends so head/tail round naturally
    head_taper = _smoothstep(0.0, 0.05, t_closest)
    tail_taper = 1.0 - _smoothstep(0.95, 1.0, t_closest)
    half_w = half_w * (0.45 + 0.55 * np.minimum(head_taper, tail_taper))

    r_center = np.sqrt((xx - KOTH_CX) ** 2 + (yy - KOTH_CZ) ** 2)
    mask = (dist <= half_w) & (r_center <= 54.0) & (r_center >= 34.0)

    # Lock clean straight 3-wide bridge crossing across Z=93..99 at X=cross_cx-1..cross_cx+1
    cross_band = (yy >= 93.0) & (yy <= 99.0)
    mask = np.where(cross_band & (np.abs(xx - float(cross_cx)) <= 1.05), True, mask)
    mask = np.where(cross_band & (np.abs(xx - float(cross_cx)) > 1.05) & (np.abs(xx - float(cross_cx)) <= 6.0), False, mask)

    # Keep cleanly away from cardinal N/S corridors, spawns, and ruin centers
    mask &= (np.abs(xx - float(KOTH_CX)) >= 6.5)
    for rx, rz in RUIN_CENTERS:
        mask &= ((xx - rx) ** 2 + (yy - rz) ** 2) >= (9.5 ** 2)
    for sx, _, sz, _ in KOTH_SPAWNS.values():
        mask &= ((xx - sx) ** 2 + (yy - sz) ** 2) >= (7.0 ** 2)

    return mask, dist


def _pick_cliff_rock(x: int, y: int, z: int, slope: float, elev: float, seed: int) -> str:
    """Coherent cohesive rock palette — ZERO horizontal calcite stripes or white bands."""
    n_macro = blob_noise_3d_hash(x, y, z, scale=8.5, seed=seed + 11)
    n_mid = blob_noise_3d_hash(x, y, z, scale=4.2, seed=seed + 37)
    # Use 3D blob clusters (vertical + horizontal cohesion), NEVER pure y-mod strata!
    v = n_macro * 0.65 + n_mid * 0.35

    # Damp lower talus & shaded joints pick up moss_cobble & tuff
    damp = max(0.0, 1.0 - max(0.0, elev - 64.0) / 14.0)
    if damp > 0.42 and n_mid > 0.62 and slope < 58.0:
        return "minecraft:mossy_cobblestone"
    if v < 0.22:
        return "minecraft:tuff"
    if v < 0.48:
        return "minecraft:andesite"
    if v < 0.72:
        return "minecraft:stone"
    if v < 0.89:
        return "minecraft:cobblestone"
    return "minecraft:mossy_cobblestone" if (damp > 0.28 or n_macro > 0.78) else "minecraft:andesite"


def _build_cliff_waterfall(
    world: SparseWorld,
    src: Tuple[int, int, int],
    inward_dir: Tuple[int, int],
    seed: int,
) -> Dict[str, Any]:
    """Carve a solid, watertight 3-tier mossy cliff waterfall with a sealed plunge basin.

    All basin water stays strictly at R >= 60.0 (outside the R=55.5..59.5 arena wall)
    and is completely enclosed by solid stone walls and bed so ZERO leaks can occur.
    """
    sx, sy, sz = src
    dx, dz = inward_dir  # unit diagonal: (-1, 1) for NE, (1, -1) for SW
    px, pz = 1, 1  # perpendicular diagonal tangent (unit steps along cliff face)

    def _solid_rock(wx: int, wy: int, wz: int, moist: float = 0.65) -> str:
        n = blob_noise_3d_hash(wx, wy, wz, scale=3.6, seed=seed)
        if wy >= sy - 2 and n > 0.64:
            return "minecraft:moss_block"
        if n < moist * 0.42:
            return "minecraft:mossy_cobblestone"
        if n < 0.62:
            return "minecraft:andesite"
        if n < 0.82:
            return "minecraft:stone"
        return "minecraft:tuff"

    def _set_if_valid(wx: int, wy: int, wz: int, st: str) -> None:
        if world.in_bounds(wx, wy, wz):
            world.set(wx, wy, wz, st)

    # Track exact water positions for splash mist & audit
    water_voxels: List[Tuple[int, int, int]] = []
    # Tier steps marching inward along diagonal (dx, dz):
    # (step_dist, top_y, bottom_y, half_width)
    # 100% solid rock backing at step-1, solid side cheek walls at +- (half_width + 1).
    tiers = [
        (0, sy, 73, 1),      # Source lip Y=77 cascading to mossy shelf Y=73
        (1, 73, 73, 1),      # Upper mossy shelf pool (depth 1 -> solid Y=72)
        (2, 73, 69, 1),      # Middle cascade Y=73 -> Y=69
        (3, 69, 69, 1),      # Middle mossy shelf pool (depth 1 -> solid Y=68)
        (4, 69, 65, 1),      # Lower cascade Y=69 -> Y=65
    ]

    # Build a proud mossy rock headwall curving behind the waterfall source (steps -3..-1)
    for back in range(-3, 0):
        for w in range(-3, 4):
            cx = sx + back * dx + w * px
            cz = sz + back * dz + w * pz
            top_h = sy + 2 + (1 if abs(w) >= 2 else 0) + (1 if back <= -2 else 0)
            if blob_noise_3d_hash(cx, top_h, cz, scale=3.2, seed=seed + 5) > 0.60 and abs(w) >= 1:
                top_h += 1
            for y in range(BROOK_BED_Y - 1, top_h + 1):
                _set_if_valid(cx, y, cz, _solid_rock(cx, y, cz, moist=0.55))
            # Moss drape cap over rocky lip
            if back == -1 and abs(w) <= 2:
                _set_if_valid(cx, top_h, cz, "minecraft:moss_block")
            elif back <= -2 and abs(w) >= 2 and blob_noise_3d_hash(cx, 0, cz, scale=4.0, seed=seed + 19) > 0.45:
                _set_if_valid(cx, top_h, cz, "minecraft:moss_block")

    # Small recessed headwater spring pool right behind source at step=-1, Y=77 (sealed!)
    for w in (-1, 0, 1):
        cx = sx - dx + w * px
        cz = sz - dz + w * pz
        _set_if_valid(cx, sy - 1, cz, "minecraft:mossy_cobblestone")
        _set_if_valid(cx, sy, cz, "minecraft:water[level=0]")
        water_voxels.append((cx, sy, cz))
        # Ensure backing behind spring pool at step=-2 is solid above water
        bx, bz = cx - dx, cz - dz
        _set_if_valid(bx, sy, bz, _solid_rock(bx, sy, bz, moist=0.8))
        _set_if_valid(bx, sy + 1, bz, _solid_rock(bx, sy + 1, bz, moist=0.7))

    # Seal diagonal corners around the spring pool so cardinal neighbors are ALWAYS solid
    for step, top_y, bot_y, hw in tiers:
        for w in range(-(hw + 2), hw + 3):
            cx = sx + step * dx + w * px
            cz = sz + step * dz + w * pz
            # On diagonal grid steps, also fill the adjacent cardinal bridge voxel (step*dx, (w)*pz)
            # to eliminate diagonal air-pinholes!
            if abs(w) <= hw:
                # Clear channel airspace above cascade so water reads boldly from front
                for y in range(top_y + 1, sy + 5):
                    _set_if_valid(cx, y, cz, AIR)
                # Solid rock bed beneath tier
                for y in range(BROOK_BED_Y - 1, bot_y):
                    _set_if_valid(cx, y, cz, _solid_rock(cx, y, cz, moist=0.85))
                # Water column
                for y in range(bot_y, top_y + 1):
                    _set_if_valid(cx, y, cz, "minecraft:water[level=0]")
                    water_voxels.append((cx, y, cz))
                # Back solid rock wall for every vertical drop so water never leaks backward
                if top_y > bot_y:
                    for y in range(bot_y, top_y + 1):
                        bx = cx - dx
                        bz = cz - dz
                        if world.get(bx, y, bz) == AIR:
                            _set_if_valid(bx, y, bz, _solid_rock(bx, y, bz, moist=0.9))
                # Subtle cardinal-neighbor backstop: ensure step-1 with same x or z is solid if air
                for nx_off, nz_off in ((-dx, 0), (0, -dz)):
                    nx, nz = cx + nx_off, cz + nz_off
                    r_n = math.hypot(nx - KOTH_CX, nz - KOTH_CZ)
                    if r_n >= 60.0 and world.get(nx, bot_y, nz) == AIR:
                        _set_if_valid(nx, bot_y, nz, _solid_rock(nx, bot_y, nz, moist=0.85))
                        if bot_y == top_y:
                            _set_if_valid(nx, bot_y - 1, nz, _solid_rock(nx, bot_y - 1, nz, moist=0.85))
            else:
                # Solid flanking rocky cheek walls sealing sides tightly
                wall_h = top_y + 1 + (1 if abs(w) == hw + 1 else 2)
                for y in range(BROOK_BED_Y - 1, wall_h + 1):
                    _set_if_valid(cx, y, cz, _solid_rock(cx, y, cz, moist=0.72))
                if abs(w) == hw + 1:
                    _set_if_valid(cx, wall_h, cz, "minecraft:moss_block")

    # Fill diagonal seam-seal columns between successive (step, w) positions so water
    # NEVER has a cardinal neighbor opening onto AIR on diagonal waterfall steps.
    water_set = set(water_voxels)
    for wx, wy, wz in list(water_set):
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = wx + ox, wz + oz
            if (nx, wy, nz) in water_set:
                continue
            if world.get(nx, wy, nz) == AIR:
                # If this neighbor is strictly BEHIND/BESIDE the cascade (further from center), seal it with rock!
                r_cur = math.hypot(wx - KOTH_CX, wz - KOTH_CZ)
                r_nbr = math.hypot(nx - KOTH_CX, nz - KOTH_CZ)
                if r_nbr >= r_cur - 0.3:
                    _set_if_valid(nx, wy, nz, _solid_rock(nx, wy, nz, moist=0.85))
                    # Ensure block below newly sealed cheek is supported down to solid terrain
                    yy = wy - 1
                    while yy >= BROOK_BED_Y - 1 and world.get(nx, yy, nz) == AIR:
                        _set_if_valid(nx, yy, nz, _solid_rock(nx, yy, nz, moist=0.85))
                        yy -= 1

    # Carve watertight shallow plunge basin at steps 5..6 (centered around sx+5*dx, sz+5*dz, strictly R >= 60.0)
    bcx = sx + 5 * dx
    bcz = sz + 5 * dz
    basin_cells: List[Tuple[int, int]] = []
    for oz in range(-3, 4):
        for ox in range(-3, 4):
            wx, wz = bcx + ox, bcz + oz
            r_c = math.hypot(wx - KOTH_CX, wz - KOTH_CZ)
            if r_c < 60.4:
                continue
            dist_b = math.hypot(ox, oz)
            if dist_b <= 2.35:
                basin_cells.append((wx, wz))
                # Solid sealed clay/mossy bed at Y=63 (1-block-deep Y=64 water!)
                _set_if_valid(wx, BROOK_BED_Y - 1, wz, "minecraft:stone")
                n_bed = blob_noise_3d_hash(wx, BROOK_BED_Y, wz, scale=2.8, seed=seed + 77)
                bed_mat = (
                    "minecraft:mossy_cobblestone"
                    if n_bed < 0.35
                    else ("minecraft:clay" if n_bed < 0.68 else "minecraft:gravel")
                )
                _set_if_valid(wx, BROOK_BED_Y, wz, bed_mat)
                _set_if_valid(wx, BROOK_WATER_Y, wz, "minecraft:water[level=0]")
                water_voxels.append((wx, BROOK_WATER_Y, wz))
                for cy_air in range(BROOK_WATER_Y + 1, BROOK_WATER_Y + 6):
                    if world.get(wx, cy_air, wz) != "minecraft:water[level=0]":
                        _set_if_valid(wx, cy_air, wz, AIR)

    # Seal EVERY cardinal neighbor of basin water cells at Y=64 so zero leaks ever happen
    basin_set = set(basin_cells)
    for wx, wz in basin_cells:
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = wx + ox, wz + oz
            if (nx, nz) in basin_set:
                continue
            if world.get(nx, BROOK_WATER_Y, nz) == "minecraft:water[level=0]":
                continue
            # Build solid mossy rocky basin rim lip
            _set_if_valid(nx, BROOK_BED_Y - 1, nz, _solid_rock(nx, BROOK_BED_Y - 1, nz, moist=0.8))
            _set_if_valid(nx, BROOK_BED_Y, nz, _solid_rock(nx, BROOK_BED_Y, nz, moist=0.85))
            rim_mat = (
                "minecraft:moss_block"
                if blob_noise_3d_hash(nx, BROOK_WATER_Y, nz, scale=2.6, seed=seed + 41) > 0.56
                else "minecraft:mossy_cobblestone"
            )
            _set_if_valid(nx, BROOK_WATER_Y, nz, rim_mat)
            # Clear floating air? Keep natural cliff backing on the outer side, keep inner lip low
            r_n = math.hypot(nx - KOTH_CX, nz - KOTH_CZ)
            if r_n < 63.0 and world.get(nx, BROOK_WATER_Y + 1, nz) == AIR:
                if blob_noise_3d_hash(nx, BROOK_WATER_Y + 1, nz, scale=2.4, seed=seed + 63) > 0.72:
                    _set_if_valid(nx, BROOK_WATER_Y + 1, nz, "minecraft:moss_carpet")

    # Subtle grounded stained-glass splash mist at waterfall plunge shelves (ZERO calcite!)
    mist_spots = [
        (sx + 1 * dx, 74, sz + 1 * dz, "minecraft:white_stained_glass"),
        (sx + 3 * dx + px, 70, sz + 3 * dz + pz, "minecraft:light_blue_stained_glass"),
        (sx + 3 * dx - px, 70, sz + 3 * dz - pz, "minecraft:white_stained_glass"),
        (sx + 4 * dx, 65, sz + 4 * dz, "minecraft:white_stained_glass"),
        (sx + 5 * dx + px, 65, sz + 5 * dz + pz, "minecraft:light_blue_stained_glass"),
        (sx + 5 * dx - px, 65, sz + 5 * dz - pz, "minecraft:white_stained_glass"),
    ]
    mist_count = 0
    for mx, my, mz, mat in mist_spots:
        if world.get(mx, my, mz) == AIR and world.get(mx, my - 1, mz) != AIR:
            _set_if_valid(mx, my, mz, mat)
            mist_count += 1

    # Seal any stray cardinal air holes adjacent to the Y=65..77 waterfall sheet drops
    # (Only along the back/side edges where r >= r_cur - 0.1; front drop faces step cleanly onto water/stone.)
    front_air_checked = 0
    for wx, wy, wz in set(water_voxels):
        if wy <= BROOK_WATER_Y:
            continue
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = wx + ox, wz + oz
            if world.get(nx, wy, nz) == AIR:
                # Front of the drop is strictly inward along (dx, dz) — leave that crisp showcase face visible!
                dot_in = ox * dx + oz * dz
                if dot_in <= 0:
                    _set_if_valid(nx, wy, nz, _solid_rock(nx, wy, nz, moist=0.82))
                    if world.get(nx, wy - 1, nz) == AIR:
                        _set_if_valid(nx, wy - 1, nz, _solid_rock(nx, wy - 1, nz, moist=0.82))
                else:
                    front_air_checked += 1

    return {
        "source": list(src),
        "basin_center": [bcx, BROOK_WATER_Y, bcz],
        "water_voxels": len(set(water_voxels)),
        "basin_cells": len(basin_cells),
        "mist_blocks": mist_count,
        "front_face_cells": front_air_checked,
    }


def build_caldera_terrain(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Sculpt the 192x192 Highland Caldera amphitheater, trails, cliff waterfalls & brooks."""
    seed = painter.seed
    yy, xx = np.meshgrid(
        np.arange(WORLD_SIZE, dtype=np.float32),
        np.arange(WORLD_SIZE, dtype=np.float32),
        indexing="ij",
    )
    dx = xx - float(KOTH_CX)
    dz = yy - float(KOTH_CZ)
    r = np.sqrt(dx * dx + dz * dz)
    theta = np.arctan2(dz, dx)  # -pi..pi

    # Multi-octave organic noise fields
    fbm_low = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=44.0, octaves=4, seed=seed + 11)
    fbm_mid = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=22.0, octaves=4, seed=seed + 37)
    fbm_fine = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=10.0, octaves=3, seed=seed + 53)
    ridge = ridged_fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=40.0, octaves=4, seed=seed + 71)
    ridge_warped = domain_warp_2d(ridge, strength=8.5, scale=30.0, seed=seed + 89)

    # Irregular amphitheater rim profile (NOT a cookie-cutter donut!)
    # Subtle natural elevation dips behind the 4 cardinal axis directions (0, 90, 180, 270 deg)
    cardinal_dip = 0.5 + 0.5 * np.cos(4.0 * theta)  # 1 at N/S/E/W, 0 at diagonals NE/NW/SE/SW
    # Diagonal crags rise boldly (Y=78..86); cardinal backdrops dip amphitheater-like (Y=72..76)
    angular_asymmetry = 0.5 + 0.5 * np.sin(2.0 * theta + 0.7) * 0.45 + 0.35 * np.cos(3.0 * theta - 0.5)
    rim_r_warp = (fbm_low - 0.5) * 6.5 + (fbm_mid - 0.5) * 3.0
    rim_r_eff = r + rim_r_warp

    # Rim envelope: starts rising outside wall (R=59.5), crests around R=68..78, drops toward skirt
    rim_rise = _smoothstep(59.0, 66.5, rim_r_eff)
    rim_drop = 1.0 - _smoothstep(74.0, 86.5, rim_r_eff)
    rim_env = rim_rise * rim_drop

    # Dramatic crag height: bold spurs via ridged multifractal + organic asymmetry
    peak_gain = 14.5 + 7.5 * (1.0 - cardinal_dip) + 2.8 * (angular_asymmetry - 0.5)
    ridge_sculpt = 0.42 + 0.58 * ridge_warped
    rim_height = rim_env * (peak_gain * ridge_sculpt + (fbm_mid - 0.35) * 5.0 + (fbm_fine - 0.5) * 1.8)

    # Outer talus shoulders & organic rocky spurs extending from R=59..86
    talus_env = _smoothstep(59.2, 64.0, rim_r_eff) * (1.0 - _smoothstep(79.0, 89.0, rim_r_eff))
    talus_h = talus_env * (4.0 * fbm_low + 2.2 * ridge_warped)
    heights = np.full((WORLD_SIZE, WORLD_SIZE), float(BASE_GROUND_Y), dtype=np.float32) + np.maximum(rim_height, talus_h)

    # Reinforce rocky buttresses right behind NE & SW waterfalls so Y=77 lips feel natural & towering
    for wfx, _, wfz in (WATERFALL_NE_SRC, WATERFALL_SW_SRC):
        dwf = np.sqrt((xx - float(wfx)) ** 2 + (yy - float(wfz)) ** 2)
        buttress = np.exp(-((dwf - 3.0) / 8.5) ** 2) * (r >= 64.0)
        heights = np.maximum(heights, float(BASE_GROUND_Y) + 15.0 * buttress + 4.0 * ridge_warped * buttress)

    # Run gentle thermal erosion strictly on the rocky caldera ring so talus settles organically
    eroded = thermal_erosion(heights, iterations=7, talus=1.18, rate=0.38)
    rock_blend = _smoothstep(59.5, 63.0, r)
    heights = heights * (1.0 - rock_blend) + eroded * rock_blend

    # Cap caldera peaks strictly at Y=86
    heights = np.clip(heights, float(BASE_GROUND_Y), 86.0)

    # Playable battlefield (R <= 55.0): gentle organic rolling meadow strictly Y=64..66
    arena_meadow_noise = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=26.0, octaves=3, seed=seed + 113)
    meadow_roll = np.clip((arena_meadow_noise - 0.36) * 3.4, 0.0, 2.0)

    # Flat grading mask inside arena (1.0 = strictly flat Y=64, 0.0 = allow gentle Y=64..66 roll)
    flat_mask = np.zeros((WORLD_SIZE, WORLD_SIZE), dtype=np.float32)
    # Central hill pad (R <= 17)
    flat_mask = np.maximum(flat_mask, 1.0 - _smoothstep(16.5, 20.5, r))
    # Cardinal spawn corridors (|x-96|<=5 or |z-96|<=5)
    corridor_d = np.minimum(np.abs(dx), np.abs(dz))
    flat_mask = np.maximum(flat_mask, 1.0 - _smoothstep(5.0, 8.5, corridor_d))
    # Ruin pads (R <= 7)
    for rx, rz in RUIN_CENTERS:
        dr = np.sqrt((xx - float(rx)) ** 2 + (yy - float(rz)) ** 2)
        flat_mask = np.maximum(flat_mask, 1.0 - _smoothstep(7.0, 10.5, dr))
    # Spawn pads (R <= 6.5)
    for sx, _, sz, _ in KOTH_SPAWNS.values():
        ds = np.sqrt((xx - float(sx)) ** 2 + (yy - float(sz)) ** 2)
        flat_mask = np.maximum(flat_mask, 1.0 - _smoothstep(6.5, 9.5, ds))
    # Wall footing & inner rim apron (R=53..60) strictly flat Y=64
    wall_apron = _smoothstep(51.5, 53.5, r) * (1.0 - _smoothstep(59.6, 61.5, r))
    flat_mask = np.maximum(flat_mask, wall_apron)

    # Rasterize twin symmetric brook masks so banks also grade gently to Y=64
    ne_brook_mask, ne_brook_dist = _rasterize_brook_mask(_NE_BROOK_CTRL, cross_cx=138, seed=seed + 211)
    sw_brook_mask, sw_brook_dist = _rasterize_brook_mask(_SW_BROOK_CTRL, cross_cx=54, seed=seed + 223)
    brook_mask = ne_brook_mask | sw_brook_mask
    brook_dist = np.minimum(ne_brook_dist, sw_brook_dist)
    flat_mask = np.maximum(flat_mask, 1.0 - _smoothstep(3.0, 6.5, brook_dist))

    arena_h = float(KOTH_FLOOR_Y) + meadow_roll * (1.0 - np.clip(flat_mask, 0.0, 1.0))
    arena_blend = 1.0 - _smoothstep(54.8, 59.8, r)
    heights = heights * (1.0 - arena_blend) + arena_h * arena_blend

    # Enforce strict Y=64..66 inside R <= 55.0 and exact Y=64 on the wall footing band R=54.5..59.5
    heights = np.where(r <= ARENA_INNER_R, np.clip(heights, float(KOTH_FLOOR_Y), float(KOTH_FLOOR_Y + 2)), heights)
    heights = np.where((r >= 54.5) & (r <= 59.5), float(KOTH_FLOOR_Y), heights)

    # Seamless outer skirt: x < 10, x > 181, z < 10, z > 181 smoothly taper to exact BASE_GROUND_Y=64
    edge_dist = np.minimum(np.minimum(xx, float(WORLD_SIZE - 1) - xx), np.minimum(yy, float(WORLD_SIZE - 1) - yy))
    skirt_t = _smoothstep(5.0, 15.0, edge_dist)
    heights = float(BASE_GROUND_Y) + (heights - float(BASE_GROUND_Y)) * skirt_t
    heights = np.where(edge_dist <= 5.0, float(BASE_GROUND_Y), heights)

    heights_int = np.rint(heights).astype(np.int32)
    # Final hard clamps for competitive invariants
    heights_int = np.where(r <= ARENA_INNER_R, np.clip(heights_int, KOTH_FLOOR_Y, KOTH_FLOOR_Y + 2), heights_int)
    heights_int = np.where(edge_dist <= 5.0, BASE_GROUND_Y, heights_int)
    # Carve 1-block-deep shallow brook beds (Y=63) before writing
    heights_int = np.where(brook_mask, BROOK_BED_Y, heights_int)

    # Recompute slopes for geological material splatting (excluding brook step edges)
    slope_deg = compute_slope_deg(heights_int.astype(np.float32))

    # Build terrain palette (strictly MC 1.21.11 + 26.3 compatible, ZERO calcite!)
    palette = [
        "minecraft:bedrock",             # 0
        "minecraft:stone",               # 1
        "minecraft:dirt",                # 2
        "minecraft:grass_block",         # 3
        "minecraft:andesite",            # 4
        "minecraft:cobblestone",         # 5
        "minecraft:tuff",                # 6
        "minecraft:mossy_cobblestone",   # 7
        "minecraft:moss_block",          # 8
        "minecraft:coarse_dirt",         # 9
        "minecraft:rooted_dirt",         # 10
        "minecraft:dirt_path",           # 11
        "minecraft:gravel",              # 12
        "minecraft:clay",                # 13
        "minecraft:sand",                # 14
        "minecraft:podzol",              # 15
        "minecraft:water[level=0]",      # 16
    ]
    top_idx = np.full((WORLD_SIZE, WORLD_SIZE), 3, dtype=np.int32)   # grass_block
    sub_idx = np.full((WORLD_SIZE, WORLD_SIZE), 2, dtype=np.int32)   # dirt
    deep_idx = np.full((WORLD_SIZE, WORLD_SIZE), 1, dtype=np.int32)  # stone

    # Smooth low-frequency noise for organic trail feathering & meadow patches
    trail_noise = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=12.0, octaves=3, seed=seed + 307)
    patch_noise = fbm_2d(WORLD_SIZE, WORLD_SIZE, base_scale=14.0, octaves=3, seed=seed + 331)

    for wz in range(WORLD_SIZE):
        for wx in range(WORLD_SIZE):
            ri = float(r[wz, wx])
            ed = float(edge_dist[wz, wx])
            hi = int(heights_int[wz, wx])
            slp = float(slope_deg[wz, wx])

            # Seamless outer border strictly grass_block on dirt/stone
            if ed < 9.0:
                top_idx[wz, wx] = 3
                sub_idx[wz, wx] = 2
                continue

            # Shallow brook bed: organic clay / sand / gravel / mossy_cobblestone clusters
            if brook_mask[wz, wx]:
                nb = blob_noise_3d_hash(wx, hi, wz, scale=3.8, seed=seed + 401)
                if nb < 0.34:
                    top_idx[wz, wx] = 14  # sand
                elif nb < 0.62:
                    top_idx[wz, wx] = 12  # gravel
                elif nb < 0.85:
                    top_idx[wz, wx] = 13  # clay
                else:
                    top_idx[wz, wx] = 7   # mossy_cobblestone
                sub_idx[wz, wx] = 13 if nb > 0.45 else 12
                continue

            # Playable arena floor (R <= 55.0)
            if ri <= ARENA_INNER_R:
                # 5-wide battle-worn cardinal trails connecting spawns (R=51) toward central hill (R=16)
                in_ns = abs(wx - KOTH_CX) <= 2.6 and 16.0 <= abs(wz - KOTH_CZ) <= 52.0
                in_ew = abs(wz - KOTH_CZ) <= 2.6 and 16.0 <= abs(wx - KOTH_CX) <= 52.0
                on_spawn_pad = any(math.hypot(wx - sx, wz - sz) <= 3.6 for sx, _, sz, _ in KOTH_SPAWNS.values())
                edge_feather = abs(wx - KOTH_CX) if in_ns else (abs(wz - KOTH_CZ) if in_ew else 99.0)
                tn = float(trail_noise[wz, wx])
                if (in_ns or in_ew or on_spawn_pad) and not brook_mask[wz, wx]:
                    n_road = blob_noise_3d_hash(wx, 0, wz, scale=4.6, seed=seed + 421)
                    if on_spawn_pad or edge_feather <= 1.55 or (edge_feather <= 2.8 and tn > 0.44):
                        if n_road < 0.50:
                            top_idx[wz, wx] = 11  # dirt_path
                        elif n_road < 0.78:
                            top_idx[wz, wx] = 9   # coarse_dirt
                        else:
                            top_idx[wz, wx] = 12  # gravel
                        sub_idx[wz, wx] = 2
                        continue
                    elif edge_feather <= 3.6 and tn > 0.58:
                        top_idx[wz, wx] = 9 if n_road < 0.68 else 10  # feathered coarse/rooted edge
                        sub_idx[wz, wx] = 2
                        continue

                # Subtle organic mossy pebble/coarse-dirt accents near brook banks
                if float(brook_dist[wz, wx]) <= 2.8:
                    nbk = blob_noise_3d_hash(wx, hi, wz, scale=3.2, seed=seed + 457)
                    if nbk < 0.34:
                        top_idx[wz, wx] = 8  # moss_block
                    elif nbk < 0.58:
                        top_idx[wz, wx] = 9  # coarse_dirt
                    elif nbk < 0.72:
                        top_idx[wz, wx] = 12  # gravel
                    else:
                        top_idx[wz, wx] = 3
                    continue

                # Subtle wild meadow variation (mossy hollows & worn turf clusters)
                pn = float(patch_noise[wz, wx])
                if pn > 0.76 and hi == KOTH_FLOOR_Y:
                    top_idx[wz, wx] = 8  # moss_block patch
                elif pn < 0.22 and ri >= 24.0:
                    top_idx[wz, wx] = 9  # worn coarse_dirt micro-patch
                else:
                    top_idx[wz, wx] = 3  # grass_block
                continue

            # Wall footing band stays clean grass/mossy-stone apron
            if ri <= 59.8:
                top_idx[wz, wx] = 3 if float(patch_noise[wz, wx]) > 0.32 else 8
                continue

            # Outer caldera rim cliffs & ridges (R > 59.8)
            n_rock = blob_noise_3d_hash(wx, hi, wz, scale=6.2, seed=seed + 503)
            # Steep faces and higher crags expose coherent rock palette (ZERO calcite!)
            if slp >= 29.0 or (hi >= 76 and n_rock > 0.34):
                st = _pick_cliff_rock(wx, hi, wz, slp, float(hi), seed)
                top_idx[wz, wx] = palette.index(st)
                sub_idx[wz, wx] = 1 if st != "minecraft:andesite" else 4
            elif slp >= 18.0:
                if n_rock < 0.36:
                    top_idx[wz, wx] = 8   # moss_block shoulder
                elif n_rock < 0.62:
                    top_idx[wz, wx] = 9   # coarse_dirt talus
                elif n_rock < 0.80:
                    top_idx[wz, wx] = 7   # mossy_cobblestone scree
                else:
                    top_idx[wz, wx] = 4   # andesite outcrop
                sub_idx[wz, wx] = 1 if n_rock > 0.60 else 2
            else:
                # Gentler ledges, outer slopes & ridge meadows
                if hi >= 74 and n_rock > 0.66:
                    top_idx[wz, wx] = 8   # moss_block
                elif hi >= 72 and n_rock < 0.22:
                    top_idx[wz, wx] = 15  # podzol upland patch
                elif n_rock > 0.78:
                    top_idx[wz, wx] = 8   # moss_block
                else:
                    top_idx[wz, wx] = 3   # grass_block
                sub_idx[wz, wx] = 2

    # Write vectorized terrain with water_level=-1 so NO unintended basin flooding occurs!
    biome_names = ["minecraft:plains", "minecraft:windswept_hills", "minecraft:river"]
    biome_map = np.zeros((WORLD_SIZE, WORLD_SIZE), dtype=np.uint8)
    biome_map = np.where(r >= 61.0, 1, biome_map)
    biome_map = np.where(brook_mask, 2, biome_map)

    written = world.apply_heightfield_chunked(
        heights=heights_int,
        palette=palette,
        top_idx=top_idx,
        sub_idx=sub_idx,
        deep_idx=deep_idx,
        bedrock_idx=0,
        water_idx=16,
        water_level=-1,
        biome_map=biome_map,
        biome_names=biome_names,
        sub_depth=3,
    )
    world.terrain_height = heights_int.astype(np.float32)
    world.water_level = BROOK_WATER_Y

    # Paint deeper exposed vertical cliff faces (so 2-8 block vertical rock walls show cohesive geology!)
    cliff_painted = 0
    for wz in range(6, WORLD_SIZE - 6):
        for wx in range(6, WORLD_SIZE - 6):
            if float(r[wz, wx]) < 60.0:
                continue
            hi = int(heights_int[wz, wx])
            min_nbr = min(
                int(heights_int[wz - 1, wx]),
                int(heights_int[wz + 1, wx]),
                int(heights_int[wz, wx - 1]),
                int(heights_int[wz, wx + 1]),
            )
            if hi - min_nbr >= 2:
                slp = float(slope_deg[wz, wx])
                for wy in range(max(BASE_GROUND_Y, min_nbr), hi):
                    st = _pick_cliff_rock(wx, wy, wz, max(slp, 42.0), float(wy), seed)
                    if world.get(wx, wy, wz) != st:
                        world.set(wx, wy, wz, st)
                        cliff_painted += 1
                # Occasional draped moss edge on top lip of sheer rock drops
                if hi - min_nbr >= 3 and blob_noise_3d_hash(wx, hi, wz, scale=4.2, seed=seed + 571) > 0.62:
                    if world.get(wx, hi, wz) in _ROCK_BLOCKS:
                        world.set(wx, hi, wz, "minecraft:moss_block")

    # Fill watertight shallow spring brooks inside the arena (Y=64 water[level=0], Y=63 bed)
    brook_water_count = 0
    brook_coords: List[Tuple[int, int]] = []
    ys, xs = np.nonzero(brook_mask)
    for wz, wx in zip(ys.tolist(), xs.tolist()):
        world.set(wx, BROOK_WATER_Y, wz, "minecraft:water[level=0]")
        brook_water_count += 1
        brook_coords.append((wx, wz))
    # Guarantee solid watertight Y=64 bank lips around every brook cell
    brook_set = set(brook_coords)
    for wx, wz in brook_coords:
        for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = wx + ox, wz + oz
            if (nx, nz) in brook_set:
                continue
            if world.get(nx, BROOK_WATER_Y, nz) == AIR:
                world.set(nx, BROOK_WATER_Y, nz, "minecraft:moss_block")
                world.set(nx, BROOK_BED_Y, nz, "minecraft:dirt")

    # Carve & seal twin symmetric mossy cliff waterfalls (NE & SW)
    wf_ne = _build_cliff_waterfall(world, WATERFALL_NE_SRC, inward_dir=(-1, 1), seed=seed + 701)
    wf_sw = _build_cliff_waterfall(world, WATERFALL_SW_SRC, inward_dir=(1, -1), seed=seed + 733)

    # Record stats
    arena_h_vals = heights_int[r <= ARENA_INNER_R]
    rim_h_vals = heights_int[(r >= 60.0) & (r <= 85.0)]
    return {
        "blocks_written": written,
        "cliff_face_painted": cliff_painted,
        "arena_y_min": int(arena_h_vals.min()),
        "arena_y_max": int(arena_h_vals.max()),
        "rim_y_min": int(rim_h_vals.min()),
        "rim_y_max": int(rim_h_vals.max()),
        "brook_water_cells": brook_water_count,
        "brook_crossings": {
            "NE_east_bridge": {"center": [138, BROOK_WATER_Y, 96], "water_x": [137, 139], "span_z": [94, 98]},
            "SW_west_bridge": {"center": [54, BROOK_WATER_Y, 96], "water_x": [53, 55], "span_z": [94, 98]},
        },
        "waterfall_ne": wf_ne,
        "waterfall_sw": wf_sw,
    }


class _ClippedWorld:
    """Safety proxy preventing outer trees/boulders from intruding into R <= 60.5 or water."""

    def __init__(self, world: SparseWorld, min_r: float = 60.5) -> None:
        self._world = world
        self._min_r = min_r
        self.blocked = 0

    def get(self, x: int, y: int, z: int) -> str:
        return self._world.get(x, y, z)

    def find_ground(self, x: int, z: int, ignore_foliage: bool = True) -> Optional[int]:
        return self._world.find_ground(x, z, ignore_foliage=ignore_foliage)

    def set(self, x: int, y: int, z: int, state: str) -> bool:
        if not self._world.in_bounds(x, y, z):
            self.blocked += 1
            return False
        if math.hypot(x - KOTH_CX, z - KOTH_CZ) <= self._min_r:
            self.blocked += 1
            return False
        cur = self._world.get(x, y, z)
        if cur in _NO_OVERWRITE_FLORA_OR_WATER:
            self.blocked += 1
            return False
        return self._world.set(x, y, z, state)


def _place_birch_tree(
    world: Any,
    pos: Tuple[int, int, int],
    scale: float = 1.0,
    seed: int = 1,
) -> int:
    """Custom skeleton-first birch tree matching organics.py craftsmanship."""
    rng = np.random.default_rng(seed)
    ox, oy, oz = pos
    h = int(round(rng.integers(12, 16) * scale))
    written = 0

    # Delicate flared roots gripping rocky moss slopes
    for r_i in range(3):
        ang = r_i * (math.tau / 3.0) + float(rng.uniform(-0.4, 0.4))
        rx, rz = ox + int(round(math.cos(ang))), oz + int(round(math.sin(ang)))
        world.set(rx, oy, rz, "minecraft:birch_wood")
        world.set(rx, oy - 1, rz, "minecraft:birch_wood")

    lean_x = float(rng.uniform(-1.1, 1.1)) * scale
    lean_z = float(rng.uniform(-1.1, 1.1)) * scale
    mid = (ox + lean_x * 0.45, oy + h * 0.52, oz + lean_z * 0.45)
    top = (ox + lean_x, oy + h * 0.86, oz + lean_z)
    _place_trunk_seg(world, (ox, oy - 1, oz), mid, 0.52 * scale, 0.36 * scale, "minecraft:birch_log[axis=y]")
    _place_trunk_seg(world, mid, top, 0.36 * scale, 0.22, "minecraft:birch_log[axis=y]")

    leaves = ("minecraft:birch_leaves[persistent=true]", "minecraft:birch_leaves[persistent=true]", "minecraft:azalea_leaves[persistent=true]")
    # Tall airy layered birch crown (not a round sphere!)
    n_lobes = 4
    for i in range(n_lobes):
        ba = (i / n_lobes) * math.tau + float(rng.uniform(-0.35, 0.35))
        dist = float(rng.uniform(1.4, 2.3)) * scale
        ly = mid[1] + float(rng.uniform(1.5, 4.2)) * scale
        lx, lz = mid[0] + math.cos(ba) * dist, mid[2] + math.sin(ba) * dist
        _place_trunk_seg(world, (mid[0], ly - 1.2, mid[2]), (lx, ly, lz), 0.22, 0.12, "minecraft:birch_wood")
        written += _place_leaf_cloud(
            world, lx, ly + 0.5, lz,
            float(rng.uniform(2.1, 2.8)) * scale,
            float(rng.uniform(1.9, 2.5)) * scale,
            float(rng.uniform(2.1, 2.8)) * scale,
            leaves, rng, density=0.82, core_d=0.68,
        )
    written += _place_leaf_cloud(
        world, top[0], top[1] + 0.8, top[2],
        2.5 * scale, 2.7 * scale, 2.5 * scale,
        leaves, rng, density=0.84, core_d=0.70,
    )
    return written


def _near_waterfall(x: int, z: int, min_dist: float = 6.5) -> bool:
    for (sx, _, sz), (dx, dz) in ((WATERFALL_NE_SRC, (-1, 1)), (WATERFALL_SW_SRC, (1, -1))):
        for step in range(-3, 8):
            cx = sx + step * dx
            cz = sz + step * dz
            if math.hypot(x - cx, z - cz) < min_dist:
                return True
    return False


def build_outer_forest(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Populate the outer caldera rim & slopes (R >= 63) with staggered alpine forest.

    Runs after battlefield_and_walls and citadel_hill so zero trees clip the arena wall.
    """
    seed = painter.seed + 9001
    rng = np.random.default_rng(seed)
    clipped = _ClippedWorld(world, min_r=60.5)

    # Precompute valid candidate sites for organic Poisson/clustered scatter (zero soldier rows!)
    target_trees = 40
    placed_trees: List[Tuple[int, int, int, str, float]] = []
    tree_xy: List[Tuple[int, int]] = []

    def _valid_tree_spot(wx: int, wz: int, min_spacing: float, max_slope: float) -> Optional[int]:
        if not (8 <= wx <= WORLD_SIZE - 9 and 8 <= wz <= WORLD_SIZE - 9):
            return None
        r = math.hypot(wx - KOTH_CX, wz - KOTH_CZ)
        if r < 63.0 or r > 86.0:
            return None
        # Keep dramatic sightline gap directly behind the 4 cardinal gateways (R < 71)
        if r < 71.0 and (abs(wx - KOTH_CX) <= 5 or abs(wz - KOTH_CZ) <= 5):
            return None
        if _near_waterfall(wx, wz, min_dist=6.5):
            return None
        for tx, tz in tree_xy:
            if math.hypot(wx - tx, wz - tz) < min_spacing:
                return None
        gy = world.find_ground(wx, wz, ignore_foliage=True)
        if gy is None or gy < BASE_GROUND_Y or gy > 85:
            return None
        ground_mat = world.get(wx, gy, wz).split("[", 1)[0]
        if ground_mat not in (_SOIL_BLOCKS | {"minecraft:moss_block"}):
            # Allow rare alpine spruce perched on flat-ish mossy rock ledge in fallback pass
            if max_slope < 4.5 or ground_mat not in {"minecraft:andesite", "minecraft:stone", "minecraft:tuff"}:
                return None
        # Local slope check (avoid sheer vertical cliff walls)
        nbrs = []
        for ox, oz in ((2, 0), (-2, 0), (0, 2), (0, -2)):
            ny = world.find_ground(wx + ox, wz + oz, ignore_foliage=True)
            if ny is not None:
                nbrs.append(abs(ny - gy))
        if nbrs and max(nbrs) > max_slope:
            return None
        # Ensure sky above trunk is clear
        if world.get(wx, gy + 1, wz) != AIR:
            return None
        return gy

    # Pass 1: organic clustered groves using blob density bias + random dart-throwing
    passes = [
        (3600, 9.5, 3.8, 0.34),
        (2600, 7.8, 4.6, 0.20),
        (2600, 6.4, 5.5, 0.0),
    ]
    species_counts = {"spruce": 0, "oak": 0, "birch": 0}
    for attempts, min_sp, max_slp, grove_thresh in passes:
        for _ in range(attempts):
            if len(placed_trees) >= target_trees:
                break
            ang = float(rng.uniform(0.0, math.tau))
            rad = float(rng.uniform(63.2, 85.0))
            wx = int(round(KOTH_CX + math.cos(ang) * rad))
            wz = int(round(KOTH_CZ + math.sin(ang) * rad))
            # Grove clustering mask breaks up uniform rings naturally
            grove = blob_noise_3d_hash(wx, 0, wz, scale=22.0, seed=seed + 17)
            if grove < grove_thresh:
                continue
            gy = _valid_tree_spot(wx, wz, min_spacing=min_sp, max_slope=max_slp)
            if gy is None:
                continue
            sc = float(rng.uniform(0.78, 1.18))
            # Species mix: higher crags favor spruce, mid slopes blend oak & birch
            roll = float(rng.random())
            if gy >= 75:
                sp = "spruce" if roll < 0.72 else ("birch" if roll < 0.90 else "oak")
            elif gy >= 69:
                sp = "spruce" if roll < 0.44 else ("oak" if roll < 0.76 else "birch")
            else:
                sp = "oak" if roll < 0.46 else ("birch" if roll < 0.78 else "spruce")

            t_seed = seed + len(placed_trees) * 97 + 13
            if sp == "birch":
                _place_birch_tree(clipped, (wx, gy + 1, wz), scale=sc, seed=t_seed)
            else:
                place_custom_tree(clipped, (wx, gy + 1, wz), species=sp, scale=sc, seed=t_seed)
            placed_trees.append((wx, gy + 1, wz, sp, round(sc, 2)))
            tree_xy.append((wx, wz))
            species_counts[sp] += 1
        if len(placed_trees) >= target_trees:
            break

    # Place ~14 solid mossy boulders framing waterfall lips & caldera toes
    boulder_spots: List[Tuple[int, int, float]] = []
    # Intentional hero boulders flanking NE & SW waterfall shoulders/lips
    hero_boulders = [
        (149, 46, 2.3),
        (142, 46, 2.1),
        (148, 53, 2.0),
        (43, 146, 2.3),
        (50, 146, 2.1),
        (44, 139, 2.0),
    ]
    for bx, bz, br in hero_boulders:
        if math.hypot(bx - KOTH_CX, bz - KOTH_CZ) < 62.5:
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is not None and world.get(bx, gy, bz) != "minecraft:water[level=0]":
            place_boulder(clipped, (bx, gy, bz), radius=br, seed=seed + bx * 13 + bz, painter=painter)
            boulder_spots.append((bx, bz, br))

    # Additional 8 organic scattered boulders around caldera toes & rocky ridges
    target_boulders = 14
    for _ in range(1500):
        if len(boulder_spots) >= target_boulders:
            break
        ang = float(rng.uniform(0.0, math.tau))
        rad = float(rng.uniform(62.8, 84.0))
        bx = int(round(KOTH_CX + math.cos(ang) * rad))
        bz = int(round(KOTH_CZ + math.sin(ang) * rad))
        if not (8 <= bx <= WORLD_SIZE - 9 and 8 <= bz <= WORLD_SIZE - 9):
            continue
        if _near_waterfall(bx, bz, min_dist=5.2):
            continue
        if any(math.hypot(bx - ox, bz - oz) < 11.0 for ox, oz, _ in boulder_spots):
            continue
        if any(math.hypot(bx - tx, bz - tz) < 4.5 for tx, tz in tree_xy):
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is None or gy < BASE_GROUND_Y or world.get(bx, gy, bz) == "minecraft:water[level=0]":
            continue
        br = float(rng.uniform(1.7, 2.9))
        place_boulder(clipped, (bx, gy, bz), radius=br, seed=seed + len(boulder_spots) * 53, painter=painter)
        boulder_spots.append((bx, bz, round(br, 2)))

    # Draped cliff moss & leaf overhangs naturally cascading down steep rocky edges (R >= 62.0)
    overhang_blocks = 0
    leaf_hang_palette = (
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    for wz in range(8, WORLD_SIZE - 8):
        for wx in range(8, WORLD_SIZE - 8):
            r = math.hypot(wx - KOTH_CX, wz - KOTH_CZ)
            if r < 62.0 or r > 86.0:
                continue
            if _near_waterfall(wx, wz, min_dist=3.6):
                continue
            gy = world.find_ground(wx, wz, ignore_foliage=True)
            if gy is None or gy < 68:
                continue
            # Check for exposed cliff drop neighbor >= 2 blocks lower
            drop_dir = None
            for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = wx + ox, wz + oz
                if math.hypot(nx - KOTH_CX, nz - KOTH_CZ) < 61.5:
                    continue
                ny = world.find_ground(nx, nz, ignore_foliage=True)
                if ny is not None and gy - ny >= 2:
                    drop_dir = (ox, oz, ny)
                    break
            if drop_dir is None:
                continue
            n_hang = blob_noise_3d_hash(wx, gy, wz, scale=5.0, seed=seed + 311)
            if n_hang < 0.72:
                continue
            ox, oz, ny = drop_dir
            hx, hz = wx + ox, wz + oz
            drop_len = min(int(rng.integers(2, 4)), max(1, gy - ny))
            use_leaf = n_hang > 0.84
            mat = leaf_hang_palette[int(rng.integers(0, len(leaf_hang_palette)))] if use_leaf else "minecraft:moss_block"
            for dy in range(drop_len):
                yy_h = gy - dy
                if clipped.get(hx, yy_h, hz) == AIR:
                    if clipped.set(hx, yy_h, hz, mat):
                        overhang_blocks += 1

    # Lush clustered wildflowers, ferns, short grass & azaleas strictly on valid soil (R >= 62.0)
    flora_palette = (
        "minecraft:short_grass",
        "minecraft:short_grass",
        "minecraft:short_grass",
        "minecraft:fern",
        "minecraft:fern",
        "minecraft:moss_carpet",
        "minecraft:azalea",
        "minecraft:flowering_azalea",
        "minecraft:dandelion",
        "minecraft:poppy",
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
        "minecraft:azure_bluet",
    )
    flora_count = 0
    for wz in range(6, WORLD_SIZE - 6):
        for wx in range(6, WORLD_SIZE - 6):
            r = math.hypot(wx - KOTH_CX, wz - KOTH_CZ)
            if r < 62.0:
                continue
            gy = world.find_ground(wx, wz, ignore_foliage=True)
            if gy is None or gy < BASE_GROUND_Y:
                continue
            ground_mat = world.get(wx, gy, wz).split("[", 1)[0]
            if ground_mat not in _SOIL_BLOCKS:
                continue
            if world.get(wx, gy + 1, wz) != AIR:
                continue
            # Coherent clustered meadow density (zero uniform TV static scatter)
            cluster = blob_noise_3d_hash(wx, 0, wz, scale=8.5, seed=seed + 509)
            if cluster < 0.42:
                continue
            if rng.random() > (0.18 + (cluster - 0.42) * 0.48):
                continue
            # Choose regionally coherent flora
            f_roll = float(rng.random())
            f_blob = blob_noise_3d_hash(wx, gy, wz, scale=5.5, seed=seed + 547)
            if f_blob > 0.78 and f_roll < 0.16:
                mat = "minecraft:flowering_azalea" if f_roll < 0.08 else "minecraft:azalea"
            elif f_blob > 0.62 and f_roll < 0.40:
                # Flower patches clustered naturally
                mat = ("minecraft:dandelion", "minecraft:poppy", "minecraft:oxeye_daisy", "minecraft:cornflower", "minecraft:azure_bluet")[
                    int(f_blob * 23) % 5
                ]
            elif ground_mat == "minecraft:moss_block" and f_roll < 0.42:
                mat = "minecraft:moss_carpet"
            elif gy >= 71 and f_roll < 0.55:
                mat = "minecraft:fern"
            else:
                mat = flora_palette[int(rng.integers(0, 6))]
            if clipped.set(wx, gy + 1, wz, mat):
                flora_count += 1

    return {
        "trees_placed": len(placed_trees),
        "species_counts": species_counts,
        "boulders_placed": len(boulder_spots),
        "overhang_blocks": overhang_blocks,
        "flora_placed": flora_count,
        "clipped_attempts": clipped.blocked,
    }
