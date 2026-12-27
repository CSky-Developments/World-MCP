"""Suncrest Sanctuary Compact — Natural Flat PvP Meadow & Red-Bordered SafeZone (v4 client edit).

Implements the client's latest requirements directly on our existing Suncrest Spawn:
  - Keeps existing Suncrest courtyard (expanded to exact 45x45: X=74..118, Z=74..118),
    cherry centerpiece, NPC Cloister & sunken escape-proof AFK Pit.
  - REMOVES all surrounding mountains, cliffs, lake, East waterfall, outer stone frame,
    and ALL outside geometric tile/diamond block patterns.
  - Grounds the entire world seamlessly flat at Y=66 (PLAZA_Y) with natural organic meadow
    (grass_block + broad gentle moss_block patches) and feathered flowing warm paths
    (dirt_path, coarse_dirt, packed_mud — zero hard sandstone stripes).
  - Keeps crisp flush RED SafeZone border (red_terracotta + red_concrete corners/exits)
    at X=46..126, Z=49..126 (81x78).
  - Slightly larger compact surrounding PvP meadow (X=16..156, Z=19..156, 141x138).
  - Adds rich natural low vegetation (short_grass, fern, wildflowers, pink_petals, moss_carpet,
    plus a few compact low azalea bushes tucked inside SafeZone lawn corners only).
  - STRICTLY ZERO additional trees anywhere (trees_placed = 0)!
  - Embeds hidden mob-proof night lighting (ochre_froglight at Y=66 under moss_carpet at Y=67).
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np

from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, SparseWorld

from . import config as cfg

# Exact expanded compact footprint bounding boxes
MAIN_SPAWN_45_BBOX: Tuple[int, int, int, int, int, int] = (74, 60, 74, 118, 88, 118)
SAFEZONE_X0, SAFEZONE_Z0 = 46, 49
SAFEZONE_X1, SAFEZONE_Z1 = 126, 126
SAFEZONE_BBOX: Tuple[int, int, int, int, int, int] = (SAFEZONE_X0, 57, SAFEZONE_Z0, SAFEZONE_X1, 88, SAFEZONE_Z1)

PVP_X0, PVP_Z0 = 16, 19
PVP_X1, PVP_Z1 = 156, 156
PVP_BBOX: Tuple[int, int, int, int, int, int] = (PVP_X0, 60, PVP_Z0, PVP_X1, 76, PVP_Z1)

# SafeZone cardinal exit centers aligned with Spawn courtyard openings
EXIT_NORTH_X = 96
EXIT_SOUTH_X = 96
EXIT_WEST_Z = 96
EXIT_EAST_Z = 96

# Smooth rounded-rectangle SDF for the flowing curved ring combat path (~15 blocks outside red border)
_RING_PAD = 15.0
_RING_CORNER_R = 16.0
_RING_HALF_WIDTH = 2.65

WILDFLOWERS: Tuple[str, ...] = (
    "minecraft:oxeye_daisy",
    "minecraft:dandelion",
    "minecraft:poppy",
    "minecraft:cornflower",
    "minecraft:azure_bluet",
    "minecraft:pink_tulip",
    "minecraft:allium",
)

PVP_WILDFLOWERS: Tuple[str, ...] = (
    "minecraft:oxeye_daisy",
    "minecraft:dandelion",
    "minecraft:poppy",
    "minecraft:cornflower",
    "minecraft:azure_bluet",
    "minecraft:pink_tulip",
)

ALLOWED_SOILS = ("minecraft:grass_block", "minecraft:moss_block", "minecraft:dirt", "minecraft:coarse_dirt")


def _rounded_rect_ring_dist(x: float, z: float) -> float:
    """Distance from (x, z) to the center curve of the flowing ring combat lane."""
    bx0 = SAFEZONE_X0 - _RING_PAD + _RING_CORNER_R
    bx1 = SAFEZONE_X1 + _RING_PAD - _RING_CORNER_R
    bz0 = SAFEZONE_Z0 - _RING_PAD + _RING_CORNER_R
    bz1 = SAFEZONE_Z1 + _RING_PAD - _RING_CORNER_R

    cx = max(bx0, min(bx1, x))
    cz = max(bz0, min(bz1, z))
    dx = x - cx
    dz = z - cz
    if dx == 0.0 and dz == 0.0:
        d_in = min(x - bx0, bx1 - x, z - bz0, bz1 - z)
        return abs(d_in + _RING_CORNER_R)
    return abs(math.hypot(dx, dz) - _RING_CORNER_R)


def _cardinal_path_dist(x: float, z: float) -> float:
    """Distance from (x, z) to the 4 cardinal PvP combat paths radiating out of the red SafeZone."""
    dists: List[float] = []
    if z > SAFEZONE_Z1:
        dists.append(abs(x - EXIT_SOUTH_X))
    if z < SAFEZONE_Z0:
        dists.append(abs(x - EXIT_NORTH_X))
    if x > SAFEZONE_X1:
        dists.append(abs(z - EXIT_EAST_Z))
    if x < SAFEZONE_X0:
        dists.append(abs(z - EXIT_WEST_Z))
    return min(dists) if dists else 999.0


def _pick_path_block(x: int, z: int) -> str:
    """Cohesive warm flowing path palette (dirt_path, coarse_dirt, subtle packed_mud)."""
    n1 = blob_noise_3d_hash(x, cfg.PLAZA_Y, z, scale=5.2, seed=4101)
    n2 = blob_noise_3d_hash(x + 17, cfg.PLAZA_Y, z - 11, scale=2.7, seed=4217)
    v = n1 * 0.65 + n2 * 0.35
    if v < 0.48:
        return "minecraft:dirt_path"
    if v < 0.82:
        return "minecraft:coarse_dirt"
    return "minecraft:packed_mud"


def _pick_meadow_ground(x: int, z: int) -> str:
    """Natural organic flat meadow ground (NO geometric tile/diamond pattern!)."""
    n1 = blob_noise_3d_hash(x, 0, z, scale=11.0, seed=4409)
    n2 = blob_noise_3d_hash(x - 23, 0, z + 19, scale=5.0, seed=4517)
    v = n1 * 0.72 + n2 * 0.28
    return "minecraft:moss_block" if v > 0.63 else "minecraft:grass_block"


def _pick_safezone_lawn_block(x: int, z: int) -> str:
    """Clean sunlit grass/moss lawn inside the red-marked SafeZone (around Spawn, NPC & AFK)."""
    # Smooth sandstone entrance aprons flush to the red border exits
    if EXIT_SOUTH_X - 3 <= x <= EXIT_SOUTH_X + 3 and 117 <= z <= SAFEZONE_Z1 - 1:
        if abs(x - EXIT_SOUTH_X) == 0:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_sandstone" if abs(x - EXIT_SOUTH_X) <= 2 else "minecraft:stone_bricks"

    if EXIT_EAST_Z - 3 <= z <= EXIT_EAST_Z + 3 and 117 <= x <= SAFEZONE_X1 - 1:
        if abs(z - EXIT_EAST_Z) == 0:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_sandstone" if abs(z - EXIT_EAST_Z) <= 2 else "minecraft:stone_bricks"

    if EXIT_NORTH_X - 3 <= x <= EXIT_NORTH_X + 3 and SAFEZONE_Z0 + 1 <= z <= 56:
        if abs(x - EXIT_NORTH_X) == 0:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_sandstone" if abs(x - EXIT_NORTH_X) <= 2 else "minecraft:stone_bricks"

    if EXIT_WEST_Z - 3 <= z <= EXIT_WEST_Z + 3 and SAFEZONE_X0 + 1 <= x <= 53:
        if abs(z - EXIT_WEST_Z) == 0:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_sandstone" if abs(z - EXIT_WEST_Z) <= 2 else "minecraft:stone_bricks"

    # Subtle flush sandstone walkway from NW courtyard edge toward West SafeZone lawn
    if SAFEZONE_X0 + 1 <= x <= 75 and 79 <= z <= 86:
        if z in (82, 83):
            return "minecraft:smooth_sandstone"
        return _pick_meadow_ground(x, z)

    return _pick_meadow_ground(x, z)


def _is_red_border_cell(x: int, z: int) -> bool:
    on_x = (x in (SAFEZONE_X0, SAFEZONE_X1)) and (SAFEZONE_Z0 <= z <= SAFEZONE_Z1)
    on_z = (z in (SAFEZONE_Z0, SAFEZONE_Z1)) and (SAFEZONE_X0 <= x <= SAFEZONE_X1)
    return on_x or on_z


def _is_exit_crossing(x: int, z: int) -> bool:
    if z in (SAFEZONE_Z0, SAFEZONE_Z1) and abs(x - EXIT_SOUTH_X) <= 2:
        return True
    if x in (SAFEZONE_X0, SAFEZONE_X1) and abs(z - EXIT_EAST_Z) <= 2:
        return True
    return False


def build_landscape_base(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build flat Y=66 natural meadow, red-marked Spawn SafeZone & feathered PvP paths (NO pattern!)."""
    w, h = world.size_x, world.size_z
    py = cfg.PLAZA_Y  # 66

    # 1. Clean flat foundation everywhere at exact Y=66 (seamless with FLAT_MEADOW_LAYERS!)
    world.fill_box(0, 0, 0, w - 1, 0, h - 1, "minecraft:bedrock")
    world.fill_box(0, 1, 0, w - 1, py - 4, h - 1, "minecraft:stone")
    world.fill_box(0, py - 3, 0, w - 1, py - 1, h - 1, "minecraft:dirt")
    world.fill_box(0, py, 0, w - 1, py, h - 1, "minecraft:grass_block")

    red_border_tiles = 0
    pvp_plain_tiles = 0
    path_tiles = 0

    for z in range(PVP_Z0, PVP_Z1 + 1):
        for x in range(PVP_X0, PVP_X1 + 1):
            in_safe = SAFEZONE_X0 <= x <= SAFEZONE_X1 and SAFEZONE_Z0 <= z <= SAFEZONE_Z1

            # A. Crisp flush RED SafeZone border marking Main Spawn Area
            if _is_red_border_cell(x, z):
                is_corner = x in (SAFEZONE_X0, SAFEZONE_X1) and z in (SAFEZONE_Z0, SAFEZONE_Z1)
                if is_corner or _is_exit_crossing(x, z):
                    world.set(x, py, z, "minecraft:red_concrete")
                else:
                    world.set(x, py, z, "minecraft:red_terracotta")
                red_border_tiles += 1
                continue

            # B. Inside Red SafeZone border (around 45x45 courtyard, NPC Cloister & AFK Pit)
            if in_safe:
                world.set(x, py, z, _pick_safezone_lawn_block(x, z))
                continue

            # C. Natural flat PvP meadow with feathered flowing warm combat paths (NO tile pattern!)
            warp = (blob_noise_3d_hash(x, 0, z, scale=6.5, seed=4603) - 0.5) * 1.1
            d_ring = _rounded_rect_ring_dist(float(x), float(z))
            d_card = _cardinal_path_dist(float(x), float(z))
            d_path = min(d_ring, d_card) + warp

            if d_path <= _RING_HALF_WIDTH:
                world.set(x, py, z, _pick_path_block(x, z))
                path_tiles += 1
            elif d_path <= _RING_HALF_WIDTH + 1.05:
                # Soft feathered dirt/moss transition into meadow (zero hard stone curbs!)
                n_edge = blob_noise_3d_hash(x + 9, 0, z - 7, scale=2.4, seed=4721)
                if n_edge > 0.62:
                    world.set(x, py, z, "minecraft:coarse_dirt")
                elif n_edge > 0.34:
                    world.set(x, py, z, "minecraft:moss_block")
                else:
                    world.set(x, py, z, "minecraft:grass_block")
                path_tiles += 1
            else:
                world.set(x, py, z, _pick_meadow_ground(x, z))
            pvp_plain_tiles += 1

    # Register compact Spawn, SafeZone & PvP meadow zones
    world.add_zone("Main_Spawn_45x45", "spawn", MAIN_SPAWN_45_BBOX, metadata={"target": "45x45"})
    world.add_zone(
        "Spawn_Safezone",
        "safezone",
        SAFEZONE_BBOX,
        metadata={"border_block": "red_terracotta/red_concrete", "style": "red_marked_reference"},
    )
    world.add_zone(
        "PvP_Surrounding_Plain",
        "pvp_plain",
        PVP_BBOX,
        metadata={"style": "natural_meadow_vegetation_no_pattern", "trees": 0},
    )

    return {
        "flat_y": py,
        "mountains": False,
        "outside_pattern": False,
        "red_border_tiles": red_border_tiles,
        "pvp_plain_tiles": pvp_plain_tiles,
        "path_tiles": path_tiles,
        "safezone_bbox": list(SAFEZONE_BBOX),
        "pvp_bbox": list(PVP_BBOX),
    }


def build_landscaping_decor(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Populate natural low vegetation & hidden floor lights across SafeZone & PvP meadow (0 new trees!)."""
    rng = np.random.default_rng(4889)
    py = cfg.PLAZA_Y  # 66
    pvp_lights = 0
    safezone_lights = 0
    vegetation_placed = 0
    bushes_placed = 0

    def _near_safezone_apron(x: int, z: int) -> bool:
        if abs(x - EXIT_SOUTH_X) <= 3 and z >= 117:
            return True
        if abs(z - EXIT_EAST_Z) <= 3 and x >= 117:
            return True
        if abs(x - EXIT_NORTH_X) <= 3 and z <= 56:
            return True
        if abs(z - EXIT_WEST_Z) <= 3 and x <= 53:
            return True
        if SAFEZONE_X0 + 1 <= x <= 75 and 80 <= z <= 85:
            return True
        return False

    # 1. Hidden mob-proof night lighting: ochre_froglight at Y=66 under flush moss_carpet at Y=67
    for z in range(PVP_Z0 + 6, PVP_Z1 - 5, 14):
        for x in range(PVP_X0 + 6, PVP_X1 - 5, 14):
            if _is_red_border_cell(x, z):
                continue
            in_safe = SAFEZONE_X0 < x < SAFEZONE_X1 and SAFEZONE_Z0 < z < SAFEZONE_Z1
            soil = world.get(x, py, z)
            if soil not in ALLOWED_SOILS or world.get(x, py + 1, z) != AIR:
                continue
            if in_safe:
                if math.hypot(x - cfg.PLAZA_CX, z - cfg.PLAZA_CZ) < 24.5:
                    continue
                if math.hypot(x - cfg.AFK_CX, z - cfg.AFK_CZ) < 12.8:
                    continue
                if 74 <= x <= 118 and 54 <= z <= 80:
                    continue
                if _near_safezone_apron(x, z):
                    continue
                world.set(x, py, z, "minecraft:ochre_froglight[axis=y]")
                world.set(x, py + 1, z, "minecraft:moss_carpet")
                safezone_lights += 1
            else:
                d_path = min(_rounded_rect_ring_dist(float(x), float(z)), _cardinal_path_dist(float(x), float(z)))
                if d_path <= _RING_HALF_WIDTH + 1.8:
                    continue
                world.set(x, py, z, "minecraft:ochre_froglight[axis=y]")
                world.set(x, py + 1, z, "minecraft:moss_carpet")
                pvp_lights += 1

    # 2. Natural low vegetation inside the red SafeZone lawns (NO trees! Low azalea bushes in corners only)
    safezone_bush_corners: Tuple[Tuple[int, int], ...] = (
        (51, 54), (53, 55), (56, 54),
        (51, 59), (52, 62), (55, 65),
        (60, 56), (65, 58), (62, 64),
        (121, 54), (122, 57), (120, 62),
        (121, 118), (120, 121), (116, 121),
        (52, 121), (56, 121), (62, 120),
        (76, 121), (82, 121),
        (112, 121), (122, 112),
    )
    for bx, bz in safezone_bush_corners:
        if not (SAFEZONE_X0 + 2 <= bx <= SAFEZONE_X1 - 2 and SAFEZONE_Z0 + 2 <= bz <= SAFEZONE_Z1 - 2):
            continue
        if math.hypot(bx - cfg.PLAZA_CX, bz - cfg.PLAZA_CZ) < 24.0:
            continue
        if math.hypot(bx - cfg.AFK_CX, bz - cfg.AFK_CZ) < 12.8:
            continue
        if 74 <= bx <= 118 and 54 <= bz <= 80:
            continue
        if _near_safezone_apron(bx, bz):
            continue
        if world.get(bx, py, bz) not in ("minecraft:grass_block", "minecraft:moss_block"):
            continue
        if world.get(bx, py + 1, bz) != AIR:
            continue
        bush = "minecraft:flowering_azalea" if (bx + bz) % 2 == 0 else "minecraft:azalea"
        world.set(bx, py + 1, bz, bush)
        bushes_placed += 1
        vegetation_placed += 1

    # Clustered wildflowers, pink_petals, ferns & short_grass across SafeZone & outer PvP meadow
    for z in range(PVP_Z0 + 1, PVP_Z1):
        for x in range(PVP_X0 + 1, PVP_X1):
            if _is_red_border_cell(x, z):
                continue
            soil = world.get(x, py, z)
            if soil not in ("minecraft:grass_block", "minecraft:moss_block"):
                continue
            if world.get(x, py + 1, z) != AIR:
                continue

            in_safe = SAFEZONE_X0 < x < SAFEZONE_X1 and SAFEZONE_Z0 < z < SAFEZONE_Z1
            if in_safe:
                r_plaza = math.hypot(x - cfg.PLAZA_CX, z - cfg.PLAZA_CZ)
                r_afk = math.hypot(x - cfg.AFK_CX, z - cfg.AFK_CZ)
                if r_plaza < 23.2 or r_afk < 11.8:
                    continue
                if 74 <= x <= 118 and 54 <= z <= 80:
                    continue
                if _near_safezone_apron(x, z):
                    continue
                n_patch = blob_noise_3d_hash(x, 0, z, scale=6.2, seed=5101)
                n_fine = blob_noise_3d_hash(x + 5, 1, z - 3, scale=2.3, seed=5209)
                density = 0.42 if (r_plaza <= 27.5 or r_afk <= 15.0) else 0.28
                if float(rng.random()) > density:
                    continue
                if r_plaza <= 26.5 and n_fine > 0.68:
                    amt = int(rng.integers(2, 5))
                    facing = ("north", "south", "east", "west")[int(rng.integers(0, 4))]
                    world.set(x, py + 1, z, f"minecraft:pink_petals[facing={facing},flower_amount={amt}]")
                elif n_patch > 0.62:
                    world.set(x, py + 1, z, WILDFLOWERS[int((n_patch * 13 + n_fine * 7) % len(WILDFLOWERS))])
                elif n_fine > 0.68:
                    world.set(x, py + 1, z, "minecraft:fern")
                elif n_fine < 0.20 and soil == "minecraft:moss_block":
                    world.set(x, py + 1, z, "minecraft:moss_carpet")
                else:
                    world.set(x, py + 1, z, "minecraft:short_grass")
                vegetation_placed += 1
            else:
                # Outer natural PvP meadow: strictly pass-through low vegetation (NO bushes/trees/blocks!)
                d_path = min(_rounded_rect_ring_dist(float(x), float(z)), _cardinal_path_dist(float(x), float(z)))
                if d_path <= _RING_HALF_WIDTH + 0.9:
                    continue
                n_patch = blob_noise_3d_hash(x, 0, z, scale=8.2, seed=5303)
                n_fine = blob_noise_3d_hash(x - 11, 2, z + 7, scale=2.6, seed=5413)
                # Clustered organic drifts (~18% overall density so PvP stays crisp & unobstructed)
                cluster_boost = 0.34 if n_patch > 0.56 else 0.08
                if float(rng.random()) > cluster_boost:
                    continue
                if n_patch > 0.66 and n_fine > 0.50:
                    world.set(x, py + 1, z, PVP_WILDFLOWERS[int((n_patch * 11 + n_fine * 5) % len(PVP_WILDFLOWERS))])
                elif n_fine > 0.62:
                    world.set(x, py + 1, z, "minecraft:fern")
                elif soil == "minecraft:moss_block" and n_fine < 0.22:
                    world.set(x, py + 1, z, "minecraft:moss_carpet")
                else:
                    world.set(x, py + 1, z, "minecraft:short_grass")
                vegetation_placed += 1

    return {
        "trees_placed": 0,
        "boulders_placed": 0,
        "lamps_placed": 0,
        "bushes_placed": bushes_placed,
        "vegetation_placed": vegetation_placed,
        "pvp_lights": pvp_lights,
        "safezone_lights": safezone_lights,
        "safezone_bbox": list(SAFEZONE_BBOX),
        "pvp_bbox": list(PVP_BBOX),
    }
