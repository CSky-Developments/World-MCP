"""Fortified caldera ramparts, 4 matching grand spawn archways, tactical ruins,
2 symmetrical 5-wide bridges, outer-perimeter trees, rocks & lighting for the
Highland Caldera Fortress KOTH Arena (116x116 playable interior).

Strict vanilla block compatibility (BOTH MC 1.21.11 and 26.3):
  - Always use minecraft:stone_brick_wall / minecraft:sandstone_wall (never smooth_sandstone_wall)
  - Always use minecraft:iron_chain[axis=y] (never chain)
"""
from __future__ import annotations

import math
from collections import deque
from typing import Dict, List, Optional, Set, Tuple

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.organics import place_boulder, place_custom_tree
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    ARENA_INNER_R,
    BROOK_BED_Y,
    BROOK_WATER_Y,
    KOTH_CX,
    KOTH_CZ,
    KOTH_FLOOR_Y,
    KOTH_SPAWNS,
    KOTH_ZONE_BBOX,
    RUIN_CENTERS,
    WALL_INNER_R,
    WALL_OUTER_R,
)

# ---------------------------------------------------------------------------
# Local constants (derived strictly from config.py contract)
# ---------------------------------------------------------------------------
_FOUNDATION_MIN_Y = 58
_WALL_TOP_SOLID_Y = 69
_WALL_COPING_Y = 70
_BARRIER_MIN_Y = 70
_BARRIER_MAX_Y = 78

_EAST_BRIDGE_X: Tuple[int, int] = (133, 143)
_WEST_BRIDGE_X: Tuple[int, int] = (49, 59)
_BRIDGE_WALK_Z: Tuple[int, int] = (94, 98)  # Crisp full 5-block walkable width
_BRIDGE_RAIL_Z: Tuple[int, int] = (93, 99)  # Railings & lantern posts strictly outside

_BANK_BLOCKS = frozenset({
    "minecraft:clay",
    "minecraft:gravel",
    "minecraft:sand",
    "minecraft:mud",
    "minecraft:mossy_cobblestone",
    "minecraft:coarse_dirt",
})

_FLOWERS = (
    "minecraft:dandelion",
    "minecraft:poppy",
    "minecraft:oxeye_daisy",
    "minecraft:azure_bluet",
    "minecraft:cornflower",
)

# 4 cardinal gate directions matching KOTH_SPAWNS: (name, out_x, out_z, neg_face, pos_face)
# Perpendicular axis (px, pz) always points positively along +X (N/S) or +Z (E/W).
_GATE_SPECS: Tuple[Tuple[str, int, int, str, str], ...] = (
    ("KOTH_Spawn_N", 0, -1, "west", "east"),
    ("KOTH_Spawn_S", 0, 1, "west", "east"),
    ("KOTH_Spawn_E", 1, 0, "north", "south"),
    ("KOTH_Spawn_W", -1, 0, "north", "south"),
)


# Twin symmetric NE & SW arched mossy aqueduct spillway crossings (exact 180° mirror)
_SPILLWAY_SPECS: Tuple[Tuple[str, int, int, int, int, str, str], ...] = (
    # (label, cross_x, cross_z, out_x, out_z, neg_face, pos_face)
    ("NE", 137, 55, 1, -1, "north", "east"),
    ("SW", 55, 137, -1, 1, "south", "west"),
)


# ---------------------------------------------------------------------------
# Shared geometry & block helpers
# ---------------------------------------------------------------------------
def _base_name(state: str) -> str:
    return state.split("[", 1)[0]


def _is_water(state: str) -> bool:
    return _base_name(state) == "minecraft:water"


def _is_cardinal_trail(x: int, z: int, half_w: int = 3) -> bool:
    dx, dz = x - KOTH_CX, z - KOTH_CZ
    return (abs(dx) <= half_w and 12 <= abs(dz) <= 55) or (abs(dz) <= half_w and 12 <= abs(dx) <= 55)


def _is_near_spawn_pad(x: int, z: int, margin: float = 4.5) -> bool:
    for sx, _, sz, _ in KOTH_SPAWNS.values():
        if math.hypot(x - sx, z - sz) <= margin:
            return True
    return False


def _is_in_ruin_footprint(x: int, z: int, pad: int = 6) -> bool:
    for rx, rz in RUIN_CENTERS:
        if abs(x - rx) <= pad and abs(z - rz) <= pad:
            return True
    return False


def _is_in_bridge_box(x: int, z: int, pad_x: int = 0, pad_z: int = 0) -> bool:
    if not (_BRIDGE_RAIL_Z[0] - pad_z <= z <= _BRIDGE_RAIL_Z[1] + pad_z):
        return False
    return (_EAST_BRIDGE_X[0] - pad_x <= x <= _EAST_BRIDGE_X[1] + pad_x) or (
        _WEST_BRIDGE_X[0] - pad_x <= x <= _WEST_BRIDGE_X[1] + pad_x
    )


def _ground_column(world: SparseWorld, x: int, z: int, top_y: int, top_mat: str, sub_mat: str = "minecraft:dirt", min_y: int = _FOUNDATION_MIN_Y) -> None:
    """Fill a grounded column from min_y up to top_y with no floating underside."""
    for y in range(min_y, top_y):
        if y < top_y - 2:
            world.set(x, y, z, "minecraft:stone")
        else:
            world.set(x, y, z, sub_mat)
    world.set(x, top_y, z, top_mat)


def _rampart_masonry_block(x: int, y: int, z: int, seed_offset: int = 0) -> str:
    """Cohesive weathered highland fortress masonry (low-frequency blobs, zero sawtooth striping)."""
    if y <= 62:
        n = blob_noise_3d_hash(x, y, z, scale=5.5, seed=701 + seed_offset)
        if n < 0.35:
            return "minecraft:cobblestone"
        if n < 0.68:
            return "minecraft:andesite"
        return "minecraft:stone"
    if y <= 64:
        n = blob_noise_3d_hash(x, y, z, scale=4.6, seed=733 + seed_offset)
        if n < 0.34:
            return "minecraft:mossy_stone_bricks"
        if n < 0.58:
            return "minecraft:cobblestone"
        if n < 0.80:
            return "minecraft:andesite"
        return "minecraft:stone_bricks"
    if y == 68:
        # Subtle cohesive timber-beam accent band tucked smoothly into highland masonry
        n = blob_noise_3d_hash(x, y, z, scale=7.0, seed=751 + seed_offset)
        return "minecraft:spruce_planks" if n < 0.62 else "minecraft:stone_bricks"
    n = blob_noise_3d_hash(x, y, z, scale=5.2, seed=787 + seed_offset)
    if y <= 66 and n < 0.24:
        return "minecraft:mossy_stone_bricks"
    if n < 0.34:
        return "minecraft:cobblestone"
    if n < 0.58:
        return "minecraft:andesite"
    return "minecraft:stone_bricks"


def _place_lantern_bollard(world: SparseWorld, x: int, y: int, z: int, post_mat: str = "minecraft:stone_brick_wall") -> None:
    """Waist-high stone wall bollard crowned with a standing warm lantern."""
    world.set(x, y, z, post_mat)
    world.set(x, y + 1, z, "minecraft:lantern[hanging=false]")
    for cy in range(y + 2, y + 5):
        world.set(x, cy, z, AIR)


# ---------------------------------------------------------------------------
# 1. Fortified Caldera Rampart Curtain Wall + 8 Copper Bastion Watch-Piers
# ---------------------------------------------------------------------------
def _build_curtain_wall_and_bastions(world: SparseWorld) -> Tuple[int, int]:
    """Build fortified curtain wall (R=55.5..59.5, Y=58..70), 8 diagonal copper watch-piers,
    and a continuous 360-degree invisible barrier ring (Y=70..78).
    """
    x0, _, z0, x1, _, z1 = KOTH_ZONE_BBOX
    wall_blocks = 0

    # Curtain wall ring
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r < WALL_INNER_R or r > WALL_OUTER_R:
                continue

            # Grounded solid foundation fused into caldera cliffs down to Y=58
            for y in range(_FOUNDATION_MIN_Y, _WALL_TOP_SOLID_Y + 1):
                if y == 68 and not (r <= WALL_INNER_R + 1.05 or r >= WALL_OUTER_R - 1.05):
                    # Keep wall interior core solid stone masonry behind timber accent faces
                    world.set(x, y, z, "minecraft:stone_bricks")
                elif y == _WALL_TOP_SOLID_Y:
                    n = blob_noise_3d_hash(x, y, z, scale=5.5, seed=811)
                    world.set(x, y, z, "minecraft:andesite" if n < 0.30 else "minecraft:stone_bricks")
                else:
                    world.set(x, y, z, _rampart_masonry_block(x, y, z))
                wall_blocks += 1

            # Crisp alternating weathered crenellations / merlons at Y=70..71 (still sealed Y=70..78!)
            arc = math.atan2(dz, dx) * WALL_INNER_R
            is_merlon = (int(math.floor(arc / 2.0)) % 2) == 0
            n_moss = blob_noise_3d_hash(x, _WALL_COPING_Y, z, scale=4.2, seed=829)
            merlon_mat = "minecraft:mossy_stone_bricks" if n_moss < 0.30 else "minecraft:stone_bricks"
            merlon_cap = "minecraft:mossy_stone_brick_slab[type=bottom]" if n_moss < 0.25 else "minecraft:stone_brick_slab[type=bottom]"

            if r <= WALL_INNER_R + 1.45 or r >= WALL_OUTER_R - 1.35:
                if is_merlon:
                    world.set(x, _WALL_COPING_Y, z, merlon_mat)
                    world.set(x, _WALL_COPING_Y + 1, z, merlon_cap)
                    for by in range(_WALL_COPING_Y + 2, _BARRIER_MAX_Y + 1):
                        world.set(x, by, z, "minecraft:barrier")
                else:
                    world.set(x, _WALL_COPING_Y, z, "minecraft:stone_brick_slab[type=bottom]")
                    for by in range(_WALL_COPING_Y + 1, _BARRIER_MAX_Y + 1):
                        world.set(x, by, z, "minecraft:barrier")
            else:
                # Watertight invisible barrier core spanning EVERY Y from 70..78
                for by in range(_BARRIER_MIN_Y, _BARRIER_MAX_Y + 1):
                    world.set(x, by, z, "minecraft:barrier")

    # 8 weathered-copper-capped bastion watch-piers at 22.5° diagonal offsets
    bastion_count = 0
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        ux, uz = math.cos(ang), math.sin(ang)
        wx = int(round(KOTH_CX + 57.5 * ux))
        wz = int(round(KOTH_CZ + 57.5 * uz))

        # Grounded masonry pier base (Y=58..70) + turret shaft (Y=71..72)
        for dz in range(-2, 3):
            for dx in range(-2, 3):
                px, pz = wx + dx, wz + dz
                if not (x0 <= px <= x1 and z0 <= pz <= z1):
                    continue
                adx, adz = abs(dx), abs(dz)
                if adx == 2 and adz == 2:
                    continue  # Chamfered octagonal bastion silhouette
                # Solid base Y=58..70
                for y in range(_FOUNDATION_MIN_Y, 71):
                    if y <= 63:
                        mat = "minecraft:cobblestone" if (adx + adz) >= 3 else "minecraft:stone"
                    elif y == 69:
                        mat = "minecraft:spruce_planks"
                    elif y == 70:
                        mat = "minecraft:stone_bricks"
                    elif adx == 2 or adz == 2:
                        mat = _rampart_masonry_block(px, y, pz, seed_offset=29)
                    else:
                        mat = "minecraft:stone_bricks"
                    world.set(px, y, pz, mat)

                # Upper watch-pier core (3x3, Y=71..72) with stripped_spruce_log corner trim
                if adx <= 1 and adz <= 1:
                    for y in (71, 72):
                        if adx == 1 and adz == 1:
                            world.set(px, y, pz, "minecraft:stripped_spruce_log[axis=y]")
                        else:
                            world.set(px, y, pz, _rampart_masonry_block(px, y, pz, seed_offset=53))
                    # Weathered cut copper stepped cap (Y=73, peak Y=74)
                    if adx == 0 and adz == 0:
                        world.set(px, 73, pz, "minecraft:weathered_cut_copper")
                        world.set(px, 74, pz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                    elif adx == 1 and adz == 1:
                        world.set(px, 73, pz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                    else:
                        world.set(px, 73, pz, "minecraft:weathered_cut_copper")
                else:
                    # Subtle weathered copper skirt trim around bastion shoulder
                    if adx == 2 and adz == 0 or adz == 2 and adx == 0:
                        world.set(px, 71, pz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                    else:
                        world.set(px, 71, pz, "minecraft:stone_brick_slab[type=bottom]")

        # Sleek compact dark_oak_fence lantern bracket facing inward (no chunky cantilevered logs)
        in_x, in_z = -ux, -uz
        arm_x = int(round(wx + in_x * 2.0))
        arm_z = int(round(wz + in_z * 2.0))
        tip_x = int(round(wx + in_x * 3.0))
        tip_z = int(round(wz + in_z * 3.0))
        if x0 <= tip_x <= x1 and z0 <= tip_z <= z1:
            world.set(arm_x, 72, arm_z, "minecraft:dark_oak_fence")
            world.set(tip_x, 72, tip_z, "minecraft:dark_oak_fence")
            world.set(tip_x, 71, tip_z, "minecraft:lantern[hanging=true]")
            # Clear bulky leftover space above/under the slim bracket where safe
            if world.get(tip_x, 73, tip_z) != "minecraft:barrier":
                world.set(tip_x, 73, tip_z, AIR)
            for cy in (69, 70):
                if world.get(tip_x, cy, tip_z) == "minecraft:barrier":
                    continue
                if math.hypot(tip_x - KOTH_CX, tip_z - KOTH_CZ) < WALL_INNER_R:
                    world.set(tip_x, cy, tip_z, AIR)
        bastion_count += 1

    # Belt-and-suspenders watertight angular sweep sealing any diagonal pinholes in wall/barrier
    for deg10 in range(0, 3600, 2):
        ang = math.radians(deg10 / 10.0)
        ca, sa = math.cos(ang), math.sin(ang)
        for rr in (56.0, 57.5, 58.6, 59.8, 60.6):
            bx = int(round(KOTH_CX + rr * ca))
            bz = int(round(KOTH_CZ + rr * sa))
            if not (x0 <= bx <= x1 and z0 <= bz <= z1):
                continue
            if rr < 59.0:
                for y in range(_FOUNDATION_MIN_Y, _WALL_TOP_SOLID_Y + 1):
                    if world.get(bx, y, bz) == AIR:
                        world.set(bx, y, bz, "minecraft:stone_bricks" if y >= 64 else "minecraft:stone")
            if rr >= 57.4:
                for by in range(_BARRIER_MIN_Y, _BARRIER_MAX_Y + 1):
                    if world.get(bx, by, bz) == AIR:
                        world.set(bx, by, bz, "minecraft:barrier")

    return wall_blocks, bastion_count


# ---------------------------------------------------------------------------
# 1b. Twin Arched Mossy Aqueduct Waterfall Spillways (NE & SW)
# ---------------------------------------------------------------------------
def _mossy_arch_stone(x: int, y: int, z: int, seed_offset: int = 0) -> str:
    n = blob_noise_3d_hash(x, y, z, scale=3.6, seed=911 + seed_offset)
    if y <= 63:
        return "minecraft:mossy_cobblestone" if n < 0.55 else "minecraft:cobblestone"
    if y <= 66:
        if n < 0.48:
            return "minecraft:mossy_stone_bricks"
        if n < 0.72:
            return "minecraft:stone_bricks"
        return "minecraft:mossy_cobblestone"
    return "minecraft:mossy_stone_bricks" if n < 0.36 else "minecraft:stone_bricks"


def _build_aqueduct_spillways(world: SparseWorld) -> int:
    """Carve dramatic 3-wide x 5-tall (Y=64..68) arched mossy aqueduct spillways
    straight through the ring wall along NE (137, 55) and SW (55, 137).

    Water cascades visibly from Y=69 down through the arch into a mossy splash pool
    at R~51..55 that connects smoothly into the NE/SW shallow spring brooks.
    Sealed with iron_bars + barrier (Y=64..78) so 0 escape gaps remain across 360°.
    """
    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    x0, _, z0, x1, _, z1 = KOTH_ZONE_BBOX
    spillway_count = 0

    for idx, (_, acx, acz, fx, fz, neg_face, pos_face) in enumerate(_SPILLWAY_SPECS):
        # Perpendicular axis (rotated 90° from outward direction)
        px, pz = -fz, fx
        pool_water: Set[Tuple[int, int]] = set()
        seed_off = idx * 41

        # Pass 1: Framing piers, carved 3x5 arch opening, elevated Y=69 aqueduct trough,
        #         iron_bars sluice grate, barrier seal, and cascading water curtain.
        for z in range(max(z0, acz - 9), min(z1, acz + 9) + 1):
            for x in range(max(x0, acx - 9), min(x1, acx + 9) + 1):
                dx, dz = x - acx, z - acz
                s = (dx * fx + dz * fz) * inv_sqrt2  # outward along ray (blocks)
                a = (dx * px + dz * pz) * inv_sqrt2  # lateral across arch (blocks)
                aa = abs(a)

                # --- Heavy mossy flanking buttress piers (1.50 < |a| <= 3.15) ---
                if 1.50 < aa <= 3.15 and -3.05 <= s <= 2.65:
                    for y in range(_FOUNDATION_MIN_Y, 72):
                        if y <= 63:
                            world.set(x, y, z, "minecraft:stone" if y < 61 else _mossy_arch_stone(x, y, z, seed_off))
                        elif y == 71:
                            # Stepped weathered coping cap on aqueduct side piers
                            if aa <= 2.55 and s <= 1.85:
                                world.set(x, y, z, "minecraft:mossy_stone_bricks" if (x + z) % 3 == 0 else "minecraft:stone_bricks")
                            else:
                                world.set(x, y, z, "minecraft:stone_brick_slab[type=bottom]")
                        else:
                            world.set(x, y, z, _mossy_arch_stone(x, y, z, seed_off))
                    # Watertight barrier seal above piers (and across back slice)
                    for by in range(72, _BARRIER_MAX_Y + 1):
                        world.set(x, by, z, "minecraft:barrier")
                    if 0.85 <= s <= 2.40:
                        for by in range(69, _BARRIER_MAX_Y + 1):
                            world.set(x, by, z, "minecraft:barrier")
                    continue

                # --- Outer aqueduct channel walls (1.50 < |a| <= 2.60, s > 2.65..5.6) ---
                if 1.50 < aa <= 2.60 and 2.65 < s <= 5.6:
                    for y in range(63, 71):
                        if y <= 67 and world.get(x, y, z) == AIR:
                            world.set(x, y, z, _mossy_arch_stone(x, y, z, seed_off + 7))
                        elif y >= 68:
                            world.set(x, y, z, _mossy_arch_stone(x, y, z, seed_off + 7))
                    continue

                # --- 3-wide x 5-tall carved arch & elevated aqueduct trough (|a| <= 1.50) ---
                if aa <= 1.50 and -3.05 <= s <= 5.6:
                    # Solid mossy foundation bed below Y=64
                    if s <= 2.65:
                        for y in range(_FOUNDATION_MIN_Y, 63):
                            world.set(x, y, z, "minecraft:stone")
                        bed_mat = "minecraft:mossy_cobblestone" if blob_noise_3d_hash(x, 63, z, scale=2.5, seed=941 + seed_off) < 0.55 else "minecraft:clay"
                        world.set(x, 63, z, bed_mat)
                    else:
                        # Support aqueduct trough floor at Y=68 outside the wall
                        for y in range(64, 68):
                            if world.get(x, y, z) == AIR:
                                world.set(x, y, z, _mossy_arch_stone(x, y, z, seed_off + 13))
                        world.set(x, 68, z, _mossy_arch_stone(x, 68, z, seed_off + 19))

                    # Clear & sculpt the 3x5 arch opening (s <= 2.65)
                    if s <= 2.65:
                        for cy in range(64, 70):
                            world.set(x, cy, z, AIR)

                        # Proud front mossy arch lintel & keystone brow at Y=69 (seals Y=69 across 360°!)
                        if -3.05 <= s <= -1.85:
                            world.set(x, 69, z, "minecraft:chiseled_stone_bricks" if aa <= 0.65 else _mossy_arch_stone(x, 69, z, seed_off + 23))
                            world.set(x, 70, z, "minecraft:stone_brick_slab[type=bottom]" if aa > 0.65 else "minecraft:mossy_stone_bricks")
                            world.set(x, 71, z, "minecraft:stone_brick_slab[type=bottom]" if aa <= 0.65 else "minecraft:barrier")
                            for by in range(72, _BARRIER_MAX_Y + 1):
                                world.set(x, by, z, "minecraft:barrier")
                        else:
                            # Elevated mossy water trough pouring forward into the waterfall curtain at Y=69
                            world.set(x, 69, z, "minecraft:water[level=0]")
                            for by in range(70, _BARRIER_MAX_Y + 1):
                                world.set(x, by, z, "minecraft:barrier")

                        # Upside-down stone_brick_stairs arch crown corbels at Y=68 framing the 3-wide vault
                        if 0.60 < aa <= 1.50 and -3.05 <= s <= -1.25:
                            facing = neg_face if a < 0 else pos_face
                            world.set(x, 68, z, f"minecraft:stone_brick_stairs[facing={facing},half=top,shape=straight]")

                        # Recessed iron_bars sluice grate at Y=65..68 (zero diagonal pinholes)
                        if -1.85 < s <= -0.55:
                            for iy in range(65, 69):
                                if world.get(x, iy, z) == AIR:
                                    world.set(x, iy, z, "minecraft:iron_bars")
                            world.set(x, 64, z, "minecraft:water[level=0]")
                            pool_water.add((x, z))
                        # Dramatic vertical cascading waterfall curtain from Y=69 straight down to Y=64
                        elif -0.55 < s <= 0.85:
                            for wy in range(64, 70):
                                world.set(x, wy, z, "minecraft:water[level=0]")
                            pool_water.add((x, z))
                        # Continuous watertight barrier sheet behind the water curtain (Y=64..78 -> 0 escape gaps!)
                        elif 0.85 < s <= 2.40:
                            for by in range(64, 69):
                                world.set(x, by, z, "minecraft:barrier")
                            world.set(x, 69, z, "minecraft:water[level=0]")
                            for by in range(70, _BARRIER_MAX_Y + 1):
                                world.set(x, by, z, "minecraft:barrier")
                        else:
                            # Front splash apron beneath arch mouth (s <= -1.85)
                            world.set(x, 64, z, "minecraft:water[level=0]")
                            pool_water.add((x, z))
                    else:
                        # Outer aqueduct trough water at Y=69 leading back to the cliff waterfall
                        world.set(x, 69, z, "minecraft:water[level=0]")
                        for cy in range(70, 73):
                            if world.get(x, cy, z) != "minecraft:water[level=0]":
                                world.set(x, cy, z, AIR)
                    continue

                # --- Mossy splash pool inside the arena (R~51..55, s in [-6.3, -3.05)) ---
                if -6.3 <= s < -3.05 and aa <= 2.55:
                    # Smoothly rounded organic outer corners
                    if s < -4.9 and aa > 1.85:
                        continue
                    r_here = math.hypot(x - KOTH_CX, z - KOTH_CZ)
                    if r_here >= WALL_INNER_R:
                        continue
                    world.set(x, 62, z, "minecraft:stone")
                    nb = blob_noise_3d_hash(x, 63, z, scale=2.7, seed=967 + seed_off)
                    bed_mat = "minecraft:mossy_cobblestone" if nb < 0.42 else ("minecraft:clay" if nb < 0.75 else "minecraft:gravel")
                    world.set(x, 63, z, bed_mat)
                    world.set(x, 64, z, "minecraft:water[level=0]")
                    pool_water.add((x, z))
                    for cy in range(65, 70):
                        st_here = world.get(x, cy, z)
                        if st_here != AIR and "barrier" not in st_here:
                            world.set(x, cy, z, AIR)

        # Pass 2: Smoothly connect the mossy splash pool into the nearest existing shallow spring brook
        brook_target: Optional[Tuple[int, int]] = None
        best_dist = 999.0
        for z in range(max(z0, acz - 12), min(z1, acz + 12) + 1):
            for x in range(max(x0, acx - 12), min(x1, acx + 12) + 1):
                if (x, z) in pool_water:
                    continue
                r_here = math.hypot(x - KOTH_CX, z - KOTH_CZ)
                if not (47.5 <= r_here <= 54.0):
                    continue
                if _is_water(world.get(x, BROOK_WATER_Y, z)):
                    d_ray = math.hypot(x - (acx - 4 * fx), z - (acz - 4 * fz))
                    if d_ray < best_dist:
                        best_dist = d_ray
                        brook_target = (x, z)

        if brook_target is not None and pool_water:
            bx, bz = brook_target
            src_x, src_z = min(pool_water, key=lambda p: math.hypot(p[0] - bx, p[1] - bz))
            steps = max(1, int(math.ceil(math.hypot(bx - src_x, bz - src_z) * 2.0)))
            for i in range(steps + 1):
                t = i / steps
                cx = int(round(src_x + (bx - src_x) * t))
                cz = int(round(src_z + (bz - src_z) * t))
                for ox in (-1, 0, 1):
                    for oz in (-1, 0, 1):
                        if abs(ox) + abs(oz) > 1:
                            continue
                        wx, wz = cx + ox, cz + oz
                        if math.hypot(wx - KOTH_CX, wz - KOTH_CZ) >= WALL_INNER_R:
                            continue
                        world.set(wx, 62, wz, "minecraft:stone")
                        if not _is_water(world.get(wx, 64, wz)):
                            world.set(wx, 63, wz, "minecraft:mossy_cobblestone" if (wx + wz) % 2 == 0 else "minecraft:clay")
                            world.set(wx, 64, wz, "minecraft:water[level=0]")
                        pool_water.add((wx, wz))
                        for cy in range(65, 69):
                            if world.get(wx, cy, wz) != AIR and "barrier" not in world.get(wx, cy, wz):
                                world.set(wx, cy, wz, AIR)

        # Pass 3: Seal every dry cardinal neighbor of splash pool water at Y=64 with mossy rim stone
        for wx, wz in list(pool_water):
            for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = wx + ox, wz + oz
                if (nx, nz) in pool_water or _is_water(world.get(nx, 64, nz)):
                    continue
                if world.get(nx, 64, nz) == AIR:
                    world.set(nx, 62, nz, "minecraft:stone")
                    world.set(nx, 63, nz, "minecraft:mossy_cobblestone")
                    rim = "minecraft:moss_block" if (nx + nz) % 3 == 0 else "minecraft:mossy_cobblestone"
                    world.set(nx, 64, nz, rim)

        spillway_count += 1

    return spillway_count


# ---------------------------------------------------------------------------
# 2. 4 Matching Grand Cardinal Spawn Archways (KOTH_Spawn_N/S/E/W)
# ---------------------------------------------------------------------------
def _build_cardinal_spawn_archways(world: SparseWorld) -> int:
    """Build 4 identical grand recessed fortress gatehouses + flush 5x5 spawn pads."""
    for _, ox, oz, neg_face, pos_face in _GATE_SPECS:
        px, pz = -oz, ox
        if px < 0 or pz < 0:
            px, pz = -px, -pz

        def _wp(d: int, across: int) -> Tuple[int, int]:
            return (KOTH_CX + ox * d + px * across, KOTH_CZ + oz * d + pz * across)

        # --- Flush 5x5 spawn pad at d=49..53, across=-2..+2 (center d=51, Y=64) ---
        for d in range(49, 54):
            for across in range(-2, 3):
                wx, wz = _wp(d, across)
                ad = abs(d - 51)
                aa = abs(across)
                if ad == 0 and aa == 0:
                    mat = "minecraft:chiseled_stone_bricks"
                elif ad <= 1 and aa <= 1:
                    mat = "minecraft:smooth_stone"
                elif ad == 2 and aa == 2:
                    mat = "minecraft:mossy_stone_bricks"
                else:
                    mat = "minecraft:stone_bricks"
                _ground_column(world, wx, wz, KOTH_FLOOR_Y, mat, sub_mat="minecraft:cobblestone")
                for cy in range(65, 69):
                    world.set(wx, cy, wz, AIR)

        # --- Twin flanking waist-high lantern bollards facing straight toward center ---
        for side in (-3, 3):
            bx, bz = _wp(49, side)
            _ground_column(world, bx, bz, KOTH_FLOOR_Y, "minecraft:stone_bricks", sub_mat="minecraft:cobblestone")
            _place_lantern_bollard(world, bx, KOTH_FLOOR_Y + 1, bz)

        # --- Flush walkway apron linking spawn pad (d=53) straight into gatehouse (d=54) ---
        for across in range(-2, 3):
            wx, wz = _wp(54, across)
            mat = "minecraft:smooth_stone" if abs(across) <= 1 else "minecraft:stone_bricks"
            _ground_column(world, wx, wz, KOTH_FLOOR_Y, mat, sub_mat="minecraft:cobblestone")
            for cy in range(65, 69):
                world.set(wx, cy, wz, AIR)

        # --- Grand recessed fortress gatehouse (d=55..59, across=-4..+4) ---
        # First clear archway interior headroom cleanly where needed, then build piers/arch/portcullis
        for d in range(54, 60):
            for across in range(-4, 5):
                aa = abs(across)
                wx, wz = _wp(d, across)

                # Projecting pilaster flanks at d=54 only exist at |across| == 3
                if d == 54:
                    if aa != 3:
                        continue
                    for y in range(_FOUNDATION_MIN_Y, 72):
                        if y <= 63:
                            world.set(wx, y, wz, "minecraft:cobblestone")
                        else:
                            world.set(wx, y, wz, "minecraft:stripped_spruce_log[axis=y]")
                    world.set(wx, 72, wz, "minecraft:weathered_cut_copper")
                    world.set(wx, 73, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                    continue

                # Side piers (|across| in 2..4)
                if aa >= 2:
                    top_y = 72 if aa <= 3 else 71
                    for y in range(_FOUNDATION_MIN_Y, top_y + 1):
                        if y <= 63:
                            mat = "minecraft:cobblestone" if y >= 61 else "minecraft:stone"
                        elif (aa == 4 and d == 55 and 64 <= y <= 71) or (aa == 2 and d == 55 and 64 <= y <= 69):
                            mat = "minecraft:stripped_spruce_log[axis=y]"
                        elif y == 68 and d == 55 and aa == 3:
                            mat = "minecraft:spruce_planks"
                        elif y == 70 and d == 55 and aa == 2:
                            mat = "minecraft:chiseled_stone_bricks"
                        elif y == top_y and aa == 3:
                            mat = "minecraft:stone_bricks"
                        else:
                            mat = _rampart_masonry_block(wx, y, wz, seed_offset=97)
                        world.set(wx, y, wz, mat)

                    # Copper trim ridge along gatehouse crown (Y=72..73)
                    if d == 55:
                        if aa == 4:
                            world.set(wx, 72, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                        elif aa == 3:
                            world.set(wx, 73, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                        else:
                            world.set(wx, 73, wz, "minecraft:weathered_cut_copper")
                    elif d in (56, 57) and aa <= 3:
                        world.set(wx, 73, wz, "minecraft:weathered_cut_copper")
                    elif aa == 4:
                        world.set(wx, 72, wz, "minecraft:stone_brick_slab[type=bottom]")

                    # Watertight barrier backing on d=58..59 from Y=70..78 (solid stone below Y=70)
                    if d >= 58:
                        for by in range(_BARRIER_MIN_Y, _BARRIER_MAX_Y + 1):
                            world.set(wx, by, wz, "minecraft:barrier")
                    else:
                        for by in range(74, _BARRIER_MAX_Y + 1):
                            world.set(wx, by, wz, "minecraft:barrier")
                    continue

                # Center recessed arched gate opening (|across| <= 1, i.e., 3 blocks wide)
                for y in range(_FOUNDATION_MIN_Y, 64):
                    world.set(wx, y, wz, "minecraft:stone" if y < 62 else "minecraft:cobblestone")
                if d == 55:
                    world.set(wx, 64, wz, "minecraft:smooth_stone")
                    for y in range(65, 68):
                        world.set(wx, y, wz, AIR)
                    if across == -1:
                        world.set(wx, 68, wz, f"minecraft:stone_brick_stairs[facing={neg_face},half=top,shape=straight]")
                    elif across == 1:
                        world.set(wx, 68, wz, f"minecraft:stone_brick_stairs[facing={pos_face},half=top,shape=straight]")
                    else:
                        # Warm hanging keystone lantern directly beneath Y=69 chiseled stone keystone
                        world.set(wx, 68, wz, "minecraft:lantern[hanging=true]")
                elif d == 56:
                    # Deep shadow recess
                    world.set(wx, 64, wz, "minecraft:cobblestone" if aa == 1 else "minecraft:smooth_stone")
                    for y in range(65, 69):
                        world.set(wx, y, wz, AIR)
                elif d == 57:
                    # Unmistakable iron_bars portcullis flush inside the arch
                    world.set(wx, 64, wz, "minecraft:andesite")
                    for y in range(65, 69):
                        world.set(wx, y, wz, "minecraft:iron_bars")
                else:
                    # d=58..59: solid stone backing behind portcullis + barrier above
                    for y in range(64, 70):
                        world.set(wx, y, wz, _rampart_masonry_block(wx, y, wz, seed_offset=131))

                # Arch lintel & copper trim ridge spanning across the 3-wide opening
                world.set(wx, 69, wz, "minecraft:chiseled_stone_bricks" if aa == 0 else "minecraft:stone_bricks")
                world.set(wx, 70, wz, "minecraft:stone_bricks" if d <= 57 else "minecraft:barrier")
                world.set(wx, 71, wz, "minecraft:stone_bricks" if d <= 57 else "minecraft:barrier")
                world.set(wx, 72, wz, "minecraft:stone_bricks" if d <= 57 else "minecraft:barrier")
                if d <= 57:
                    world.set(wx, 73, wz, "minecraft:weathered_cut_copper")
                    if aa == 0 and d == 56:
                        world.set(wx, 74, wz, "minecraft:weathered_cut_copper")
                    elif aa == 0 and d in (55, 57):
                        world.set(wx, 74, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                    else:
                        world.set(wx, 74, wz, "minecraft:barrier")
                    for by in range(75, _BARRIER_MAX_Y + 1):
                        world.set(wx, by, wz, "minecraft:barrier")
                else:
                    for by in range(73, _BARRIER_MAX_Y + 1):
                        world.set(wx, by, wz, "minecraft:barrier")

    # Guarantee continuous barrier slice directly behind every archway at R=58.0..59.0 (Y=70..78)
    for _, ox, oz, _, _ in _GATE_SPECS:
        px, pz = -oz, ox
        if px < 0 or pz < 0:
            px, pz = -px, -pz
        for d in (58, 59):
            for across in range(-4, 5):
                wx = KOTH_CX + ox * d + px * across
                wz = KOTH_CZ + oz * d + pz * across
                for y in range(64, 70):
                    if world.get(wx, y, wz) == AIR:
                        world.set(wx, y, wz, "minecraft:stone_bricks")
                for by in range(_BARRIER_MIN_Y, _BARRIER_MAX_Y + 1):
                    world.set(wx, by, wz, "minecraft:barrier")

    return len(_GATE_SPECS)


# ---------------------------------------------------------------------------
# 3. Battlefield Tactical Cover Ruins, Bridges, Boulders, Trees & Lighting
# ---------------------------------------------------------------------------
def _build_tactical_ruins(world: SparseWorld, painter: MaterialPainter) -> int:
    """4 atmospheric open highland ruin landmarks (11x11 wide) at RUIN_CENTERS.
    Broken stone archway pillar pairs, low crumbling curved L-walls, scattered mossy
    boulders & 2 warm lantern sconces. Strictly zero roofs, max height 4 (Y=65..68),
    zero camping perches, zero dead ends, wide sprint pass-through openings.
    """
    for rx, rz in RUIN_CENTERS:
        # Orient outer curved L-wall away from central hill so open pass-through faces center & flanks
        sx = 1 if rx < KOTH_CX else -1   # +1 if ruin is on West side (inward is +X)
        sz = 1 if rz < KOTH_CZ else -1   # +1 if ruin is on North side (inward is +Z)

        # Clear entire 11x11 ruin headroom strictly above max height 4 (Y=69..74)
        for dz in range(-5, 6):
            for dx in range(-5, 6):
                wx, wz = rx + dx, rz + dz
                for cy in range(69, 75):
                    world.set(wx, cy, wz, AIR)

        # Irregular weathered flagstone & moss courtyard floor at Y=64 (11x11 rounded footprint)
        for dz in range(-5, 6):
            for dx in range(-5, 6):
                if abs(dx) + abs(dz) > 8:
                    continue
                wx, wz = rx + dx, rz + dz
                if _is_water(world.get(wx, KOTH_FLOOR_Y, wz)):
                    continue
                n = blob_noise_3d_hash(wx, KOTH_FLOOR_Y, wz, scale=3.1, seed=409)
                if n < 0.22:
                    mat = "minecraft:mossy_cobblestone"
                elif n < 0.44:
                    mat = "minecraft:cobblestone"
                elif n < 0.62:
                    mat = "minecraft:stone_bricks"
                elif n < 0.72:
                    mat = "minecraft:cracked_stone_bricks"
                elif n < 0.84:
                    mat = "minecraft:coarse_dirt"
                else:
                    continue
                _ground_column(world, wx, wz, KOTH_FLOOR_Y, mat, sub_mat="minecraft:dirt", min_y=60)
                for cy in range(65, 69):
                    world.set(wx, cy, wz, AIR)

        # Low crumbling curved L-wall (heights 1..3) with wide sprint pass-through openings
        # Format: (x, z, height, top_kind)
        wall_plan: List[Tuple[int, int, int, str]] = []

        # Arm A (outer-Z wall curving gently inward at both ends, open pass-through at off_x in {0, 1})
        for off_x, off_z, h, top_kind in (
            (-4, -3, 2, "wall"),
            (-3, -4, 3, "solid"),
            (-2, -4, 2, "solid"),
            (-1, -4, 2, "wall"),
            # Wide 2-block gap at off_x = 0, 1
            (2,  -4, 2, "solid"),
            (3,  -4, 1, "slab"),
            (4,  -3, 2, "wall"),
        ):
            wall_plan.append((rx + sx * off_x, rz + sz * off_z, h, top_kind))

        # Arm B (outer-X wall curving gently inward at both ends, open pass-through at off_z in {0, 1})
        for off_x, off_z, h, top_kind in (
            (-4, -2, 3, "solid"),
            (-4, -1, 2, "solid"),
            # Wide 2-block gap at off_z = 0, 1
            (-4, 2,  2, "wall"),
            (-4, 3,  2, "solid"),
            (-3, 4,  1, "slab"),
        ):
            wall_plan.append((rx + sx * off_x, rz + sz * off_z, h, top_kind))

        # Flanking inner low curved dwarf-wall arrow cover (heights 1..2, open flanks)
        for off_x, off_z, h, top_kind in (
            (4, 1, 1, "slab"),
            (4, 2, 2, "wall"),
            (3, 3, 2, "solid"),
            (2, 4, 2, "wall"),
            (1, 4, 1, "slab"),
            (-1, 4, 1, "slab"),
        ):
            wall_plan.append((rx + sx * off_x, rz + sz * off_z, h, top_kind))

        for wx, wz, h, top_kind in wall_plan:
            _ground_column(world, wx, wz, KOTH_FLOOR_Y, "minecraft:mossy_stone_bricks", sub_mat="minecraft:cobblestone", min_y=60)
            for dy in range(1, h + 1):
                wy = KOTH_FLOOR_Y + dy  # Y=65..67
                if dy == h and top_kind == "wall":
                    world.set(wx, wy, wz, "minecraft:stone_brick_wall")
                elif dy == h and top_kind == "slab":
                    world.set(wx, wy, wz, "minecraft:mossy_cobblestone_slab[type=bottom]")
                else:
                    world.set(wx, wy, wz, painter.stone_wall_block(wx, wy, wz, KOTH_FLOOR_Y, KOTH_FLOOR_Y + 4, damp=0.48))

        # --- Two broken stone archway pillar pairs (max height 4 -> Y=65..68, ZERO roof/lintel!) ---
        inward_x_face = "east" if sx > 0 else "west"
        outward_x_face = "west" if sx > 0 else "east"
        inward_z_face = "south" if sz > 0 else "north"
        outward_z_face = "north" if sz > 0 else "south"

        arch_pillars = (
            # Pair 1: Main diagonal cloister portal framing center-hill approach (4-wide open sky!)
            (rx + sx * 3, rz - sz * 1, 4, outward_z_face),
            (rx - sx * 1, rz + sz * 3, 4, outward_x_face),
            # Pair 2: Outer curved corner portal flanking the main broken wall gap
            (rx - sx * 1, rz - sz * 5, 3, inward_x_face),
            (rx + sx * 2, rz - sz * 5, 3, outward_x_face),
            # Counter-buttress stub across Arm B gap
            (rx - sx * 5, rz - sz * 1, 3, inward_z_face),
            (rx - sx * 5, rz + sz * 2, 3, outward_z_face),
        )
        for px_w, pz_w, ph, spring_face in arch_pillars:
            _ground_column(world, px_w, pz_w, KOTH_FLOOR_Y, "minecraft:mossy_stone_bricks", sub_mat="minecraft:cobblestone", min_y=60)
            for dy in range(1, ph):
                wy = KOTH_FLOOR_Y + dy
                if dy == 1:
                    mat = "minecraft:mossy_stone_bricks"
                elif dy == 2:
                    mat = "minecraft:stone_bricks"
                else:
                    mat = "minecraft:cracked_stone_bricks" if (px_w + pz_w) % 2 == 0 else "minecraft:mossy_stone_bricks"
                world.set(px_w, wy, pz_w, mat)
            # Broken archway springer stair on top (max height ph <= 4 -> Y<=68)
            world.set(px_w, KOTH_FLOOR_Y + ph, pz_w, f"minecraft:stone_brick_stairs[facing={spring_face},half=bottom,shape=straight]")
            for cy in range(KOTH_FLOOR_Y + ph + 1, 75):
                world.set(px_w, cy, pz_w, AIR)

        # Scattered mossy rubble boulders & low slabs (height 1 -> Y=65, natural arrow/footwork cover)
        rubble_spots = (
            (rx - sx * 2, rz - sz * 2, "minecraft:mossy_cobblestone"),
            (rx - sx * 2, rz - sz * 1, "minecraft:mossy_cobblestone_slab[type=bottom]"),
            (rx + sx * 1, rz - sz * 2, "minecraft:andesite"),
            (rx - sx * 3, rz + sz * 2, "minecraft:mossy_cobblestone"),
            (rx + sx * 4, rz + sz * 3, "minecraft:mossy_cobblestone_slab[type=bottom]"),
            (rx + sx * 3, rz + sz * 4, "minecraft:cobblestone"),
            (rx - sx * 2, rz + sz * 1, "minecraft:mossy_cobblestone_slab[type=bottom]"),
        )
        for bx, bz, rmat in rubble_spots:
            if _is_water(world.get(bx, KOTH_FLOOR_Y, bz)):
                continue
            _ground_column(world, bx, bz, KOTH_FLOOR_Y, "minecraft:coarse_dirt", sub_mat="minecraft:dirt", min_y=60)
            world.set(bx, 65, bz, rmat)

        # Subtle shattered stripped_spruce_log timber accents (corner stub + fallen beam)
        stub_x, stub_z = rx - sx * 4, rz - sz * 4
        _ground_column(world, stub_x, stub_z, KOTH_FLOOR_Y, "minecraft:cobblestone", sub_mat="minecraft:dirt", min_y=60)
        world.set(stub_x, 65, stub_z, "minecraft:stripped_spruce_log[axis=y]")
        world.set(stub_x, 66, stub_z, "minecraft:stripped_spruce_log[axis=y]")
        world.set(stub_x, 67, stub_z, "minecraft:stripped_spruce_log[axis=y]")
        world.set(stub_x, 68, stub_z, "minecraft:spruce_slab[type=bottom]")

        beam_axis = "x" if sx == sz else "z"
        for step in (0, 1, 2):
            bx = rx + sx * (step - 1) if beam_axis == "x" else rx + sx * 1
            bz = rz + sz * 1 if beam_axis == "x" else rz + sz * (step - 1)
            if not _is_water(world.get(bx, KOTH_FLOOR_Y, bz)) and world.get(bx, 65, bz) == AIR:
                world.set(bx, 65, bz, f"minecraft:stripped_spruce_log[axis={beam_axis}]")

        # 2 warm ground lantern sconces on low grounded stone plinths (never camping perches)
        for lx, lz, h_plinth in (
            (rx - sx * 3, rz - sz * 3, 65),
            (rx + sx * 3, rz + sz * 2, 66),
        ):
            _ground_column(world, lx, lz, KOTH_FLOOR_Y, "minecraft:mossy_stone_bricks", sub_mat="minecraft:cobblestone", min_y=60)
            for py in range(65, h_plinth + 1):
                world.set(lx, py, lz, "minecraft:stone_brick_wall" if py == 66 else "minecraft:mossy_stone_bricks")
            world.set(lx, h_plinth + 1, lz, "minecraft:lantern[hanging=false]")
            for cy in range(h_plinth + 2, 74):
                world.set(lx, cy, lz, AIR)

    return len(RUIN_CENTERS)


def _column_has_brook(world: SparseWorld, x: int) -> bool:
    """True if x within a bridge corridor crosses brook water or carved brook banks."""
    water_nearby = False
    for zz in range(_BRIDGE_WALK_Z[0] - 2, _BRIDGE_WALK_Z[1] + 3):
        if _is_water(world.get(x, BROOK_WATER_Y, zz)) or _is_water(world.get(x, BROOK_BED_Y, zz)):
            water_nearby = True
            break
        for dx_chk in (-1, 1):
            if _is_water(world.get(x + dx_chk, BROOK_WATER_Y, zz)):
                water_nearby = True
                break
        if water_nearby:
            break

    for z in range(_BRIDGE_WALK_Z[0], _BRIDGE_WALK_Z[1] + 1):
        if _is_water(world.get(x, BROOK_WATER_Y, z)) or _is_water(world.get(x, BROOK_BED_Y, z)):
            return True
        gy = world.find_ground(x, z, ignore_foliage=True)
        if gy is not None and gy <= BROOK_BED_Y:
            return True
        if water_nearby and _base_name(world.get(x, KOTH_FLOOR_Y, z)) in _BANK_BLOCKS:
            return True
    return False


def _detect_bridge_span(world: SparseWorld, x_bounds: Tuple[int, int]) -> Tuple[int, int, bool]:
    """Return (span_start, span_end, found_brook) inside x_bounds."""
    bx0, bx1 = x_bounds
    hits = [x for x in range(bx0, bx1 + 1) if _column_has_brook(world, x)]
    if hits:
        s0 = max(bx0, min(hits) - 1)
        s1 = min(bx1, max(hits) + 1)
        # Ensure minimum graceful span of 5 blocks if a brook hit was very narrow
        while (s1 - s0 + 1) < 5 and (s0 > bx0 or s1 < bx1):
            if s0 > bx0:
                s0 -= 1
            if (s1 - s0 + 1) < 5 and s1 < bx1:
                s1 += 1
        return s0, s1, True
    # Standalone fallback when no brook is carved yet: full graceful span
    return bx0, bx1, False


def _build_single_bridge(world: SparseWorld, span0: int, span1: int) -> None:
    """Build a crisp 5-wide (Z=94..98) arched oak-and-stone bridge with external spruce railings."""
    width = span1 - span0 + 1
    post_xs = {span0 + 1, span1 - 1} if width >= 4 else {span0, span1}

    for x in range(span0, span1 + 1):
        is_end = x in (span0, span1)
        is_abutment = (x == span0 + 1 or x == span1 - 1) and width >= 5

        for z in range(_BRIDGE_WALK_Z[0], _BRIDGE_WALK_Z[1] + 1):
            if is_end:
                # Smooth 0.5-block oak_slab sprint ramp transition from Y=64 trail onto Y=65 deck
                world.set(x, 64, z, "minecraft:oak_planks")
                world.set(x, 65, z, "minecraft:oak_slab[type=bottom]")
            else:
                # Subtle arched stone underside where clear over water; solid plank deck at Y=65
                if is_abutment:
                    # Keep flowing brook water clear underneath the oak deck wherever carved
                    if not _is_water(world.get(x, 64, z)):
                        world.set(x, 64, z, "minecraft:stone_bricks")
                    # Ground abutment piers on outer corners only so brook stays open underneath center
                    if z in (_BRIDGE_WALK_Z[0], _BRIDGE_WALK_Z[1]) and not _is_water(world.get(x, 64, z)):
                        world.set(x, 63, z, "minecraft:cobblestone")
                        world.set(x, 62, z, "minecraft:stone")
                elif _is_water(world.get(x, 64, z)):
                    # Keep flowing brook water cleanly underneath the center arch!
                    pass
                else:
                    if world.get(x, 64, z) == AIR:
                        world.set(x, 64, z, "minecraft:spruce_planks")
                n = blob_noise_3d_hash(x, 65, z, scale=3.8, seed=971)
                deck = "minecraft:oak_planks" if n < 0.72 else "minecraft:stripped_oak_log[axis=x]"
                world.set(x, 65, z, deck)
            # Crisp unobstructed sprint headroom across the entire 5-wide deck
            for cy in range(66, 70):
                world.set(x, cy, z, AIR)

        # Spruce timber railings & corner lantern posts strictly OUTSIDE at Z=93, 99
        for rz in _BRIDGE_RAIL_Z:
            if is_end:
                # Grounded low stone abutment cheek blocks framing the entrance
                _ground_column(world, x, rz, 64, "minecraft:stone_bricks", sub_mat="minecraft:cobblestone", min_y=62)
                world.set(x, 65, rz, "minecraft:stone_brick_wall")
                for cy in range(66, 70):
                    world.set(x, cy, rz, AIR)
            elif x in post_xs:
                for py in range(62, 66):
                    world.set(x, py, rz, "minecraft:spruce_log[axis=y]")
                world.set(x, 66, rz, "minecraft:spruce_fence")
                world.set(x, 67, rz, "minecraft:lantern[hanging=false]")
                for cy in range(68, 70):
                    world.set(x, cy, rz, AIR)
            else:
                if _is_water(world.get(x, 64, rz)):
                    pass
                elif world.get(x, 64, rz) == AIR:
                    world.set(x, 64, rz, "minecraft:stone_bricks")
                world.set(x, 65, rz, "minecraft:spruce_log[axis=x]")
                world.set(x, 66, rz, "minecraft:spruce_fence")
                for cy in range(67, 70):
                    world.set(x, cy, rz, AIR)


def _build_bridges(world: SparseWorld) -> List[Dict[str, object]]:
    """Build 2 symmetrical 5-wide arched oak-and-stone bridges on East & West flanks."""
    e0, e1, e_found = _detect_bridge_span(world, _EAST_BRIDGE_X)
    w0, w1, w_found = _detect_bridge_span(world, _WEST_BRIDGE_X)

    # Mirror spans cleanly if both detected asymmetrically or neither found
    if e_found and w_found:
        # Mirror each span length to match relative distance from center symmetrically
        e_min_d = min(e0 - KOTH_CX, KOTH_CX - w1)
        e_max_d = max(e1 - KOTH_CX, KOTH_CX - w0)
        e0, e1 = max(_EAST_BRIDGE_X[0], KOTH_CX + e_min_d), min(_EAST_BRIDGE_X[1], KOTH_CX + e_max_d)
        w0, w1 = max(_WEST_BRIDGE_X[0], KOTH_CX - e_max_d), min(_WEST_BRIDGE_X[1], KOTH_CX - e_min_d)
    elif e_found and not w_found:
        d0, d1 = e0 - KOTH_CX, e1 - KOTH_CX
        w0, w1 = max(_WEST_BRIDGE_X[0], KOTH_CX - d1), min(_WEST_BRIDGE_X[1], KOTH_CX - d0)
    elif w_found and not e_found:
        d0, d1 = KOTH_CX - w1, KOTH_CX - w0
        e0, e1 = max(_EAST_BRIDGE_X[0], KOTH_CX + d0), min(_EAST_BRIDGE_X[1], KOTH_CX + d1)

    _build_single_bridge(world, e0, e1)
    _build_single_bridge(world, w0, w1)
    return [
        {"side": "east", "x_range": [e0, e1], "z_range": list(_BRIDGE_WALK_Z), "brook_detected": e_found},
        {"side": "west", "x_range": [w0, w1], "z_range": list(_BRIDGE_WALK_Z), "brook_detected": w_found},
    ]


def _build_boulders_and_trees(world: SparseWorld, painter: MaterialPainter) -> Tuple[int, int, int]:
    """8 solid low mossy rock outcrops (clamped <= Y=67) + 10 light outer-perimeter custom trees."""
    # 4-fold symmetric outcrop coordinates in outer quadrants (far from trails, spawns, ruins, bridges)
    boulder_specs = [
        (KOTH_CX - 33, KOTH_CZ - 14, 1.9, 3001),
        (KOTH_CX - 14, KOTH_CZ - 33, 1.8, 3002),
        (KOTH_CX + 33, KOTH_CZ - 14, 1.9, 3003),
        (KOTH_CX + 14, KOTH_CZ - 33, 1.8, 3004),
        (KOTH_CX - 33, KOTH_CZ + 14, 1.9, 3005),
        (KOTH_CX - 14, KOTH_CZ + 33, 1.8, 3006),
        (KOTH_CX + 33, KOTH_CZ + 14, 1.9, 3007),
        (KOTH_CX + 14, KOTH_CZ + 33, 1.8, 3008),
    ]
    boulder_count = 0
    for bx, bz, rad, seed in boulder_specs:
        # Keep clear of water by nudging slightly if directly on a brook
        if _is_water(world.get(bx, BROOK_WATER_Y, bz)):
            for ox, oz in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                if not _is_water(world.get(bx + ox, BROOK_WATER_Y, bz + oz)):
                    bx, bz = bx + ox, bz + oz
                    break
        gy = world.find_ground(bx, bz, ignore_foliage=True) or KOTH_FLOOR_Y
        gy = min(gy, KOTH_FLOOR_Y + 1)
        place_boulder(world, (bx, gy, bz), radius=min(rad, 2.0), seed=seed, painter=painter)
        # Strictly clamp rock outcrop tops to <= Y=67
        ri = int(math.ceil(rad + 2.0))
        for wz in range(bz - ri, bz + ri + 1):
            for wx in range(bx - ri, bx + ri + 1):
                for wy in range(68, 75):
                    if world.get(wx, wy, wz) != AIR:
                        world.set(wx, wy, wz, AIR)
        boulder_count += 1

    # 10 light outer-perimeter battlefield custom trees (R=40..47, strictly on dry banks)
    tree_specs = [
        # (angle_deg, radius, species, scale, seed)
        (-148.0, 46.5, "spruce", 0.72, 4001),
        (-135.0, 47.0, "oak",    0.72, 4002),
        (-122.0, 46.5, "spruce", 0.70, 4003),
        (-63.0,  46.5, "oak",    0.72, 4004),  # Dry NE bank (clear of NE brook & splash pool)
        (-36.0,  40.0, "spruce", 0.70, 4005),  # Shifted inward away from East/NE brook bank
        (32.0,   46.5, "spruce", 0.72, 4006),
        (45.0,   47.0, "oak",    0.72, 4007),
        (58.0,   46.5, "spruce", 0.70, 4008),
        (117.0,  46.5, "oak",    0.72, 4009),  # Dry SW bank (clear of SW brook & splash pool)
        (144.0,  40.0, "spruce", 0.70, 4010),  # Shifted inward away from West/SW brook bank
    ]
    tree_count = 0
    for ang_deg, rad, sp, sc, seed in tree_specs:
        ang = math.radians(ang_deg)
        tx = int(round(KOTH_CX + rad * math.cos(ang)))
        tz = int(round(KOTH_CZ + rad * math.sin(ang)))
        # Ensure trunk doesn't land in brook water
        if _is_water(world.get(tx, BROOK_WATER_Y, tz)):
            for shift_deg in (-4.0, 4.0, -7.0, 7.0):
                a2 = math.radians(ang_deg + shift_deg)
                cx2, cz2 = int(round(KOTH_CX + rad * math.cos(a2))), int(round(KOTH_CZ + rad * math.sin(a2)))
                if not _is_water(world.get(cx2, BROOK_WATER_Y, cz2)):
                    tx, tz = cx2, cz2
                    break
        gy = world.find_ground(tx, tz, ignore_foliage=True) or KOTH_FLOOR_Y
        place_custom_tree(world, (tx, gy, tz), species=sp, scale=sc, seed=seed)
        tree_count += 1

    # Trim any overhanging tree blocks near walls, cardinal trails, spawns, or ruins
    # (Strictly preserve bridge decks/railings below Y=68 and bastion/gatehouse timber trim!)
    x0, _, z0, x1, _, z1 = KOTH_ZONE_BBOX
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            r = math.hypot(x - KOTH_CX, z - KOTH_CZ)
            on_bridge = _is_in_bridge_box(x, z, pad_x=0, pad_z=0)
            near_gate = (abs(x - KOTH_CX) <= 4 and abs(z - KOTH_CZ) >= 52) or (
                abs(z - KOTH_CZ) <= 4 and abs(x - KOTH_CX) >= 52
            )
            if near_gate:
                continue
            trim_col = (
                r >= WALL_INNER_R - 0.8
                or _is_cardinal_trail(x, z, half_w=4)
                or _is_near_spawn_pad(x, z, margin=4.5)
                or _is_in_ruin_footprint(x, z, pad=6)
            )
            if not trim_col:
                continue
            y_start = 68 if on_bridge else 65
            for y in range(y_start, 88):
                st = world.get(x, y, z)
                if "leaves" in st or st.endswith("_wood") or "_log" in st:
                    # Preserve bastion cantilevered timber lantern arms above Y=70
                    if y >= 71 and r >= WALL_INNER_R - 2.0 and not ("leaves" in st):
                        continue
                    world.set(x, y, z, AIR)

    # Remove any stray/detached leaf blocks left behind after trimming (BFS from wood/log blocks)
    pruned_leaves = _prune_detached_leaves(world, x0, z0, x1, z1)
    return boulder_count, tree_count, pruned_leaves


def _prune_detached_leaves(world: SparseWorld, x0: int, z0: int, x1: int, z1: int) -> int:
    """BFS from all wood/log blocks inside the arena interior; remove any disconnected leaf blocks."""
    seeds: deque[Tuple[int, int, int]] = deque()
    leaves: Set[Tuple[int, int, int]] = set()
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            if math.hypot(x - KOTH_CX, z - KOTH_CZ) > WALL_INNER_R:
                continue
            for y in range(65, 88):
                st = world.get(x, y, z)
                if st == AIR:
                    continue
                bn = _base_name(st)
                if bn.endswith("_leaves"):
                    leaves.add((x, y, z))
                elif bn.endswith("_wood") or bn.endswith("_log"):
                    seeds.append((x, y, z))

    if not leaves:
        return 0
    visited: Set[Tuple[int, int, int]] = set()
    queue = deque(seeds)
    # 6-neighbor flood fill (leaves connected directly or transitively to wood)
    while queue:
        cx, cy, cz = queue.popleft()
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in leaves and nb not in visited:
                visited.add(nb)
                queue.append(nb)

    removed = 0
    for pos in leaves:
        if pos not in visited:
            world.set(pos[0], pos[1], pos[2], AIR)
            removed += 1
    return removed


def _build_trail_lighting(world: SparseWorld) -> Tuple[int, int]:
    """Symmetric battle braziers (R=24) & slim lantern posts (R=38) flanking all 4 trails at ±4."""
    braziers = 0
    posts = 0
    for _, ox, oz, _, _ in _GATE_SPECS:
        px, pz = -oz, ox
        if px < 0 or pz < 0:
            px, pz = -px, -pz
        for side in (-4, 4):
            # R=24: Unmistakably warm glowing brazier (polished_deepslate + stone_brick_wall + ochre_froglight + lantern)
            bx = KOTH_CX + ox * 24 + px * side
            bz = KOTH_CZ + oz * 24 + pz * side
            _ground_column(world, bx, bz, 64, "minecraft:polished_deepslate", sub_mat="minecraft:cobblestone", min_y=62)
            world.set(bx, 65, bz, "minecraft:polished_deepslate")
            world.set(bx, 66, bz, "minecraft:ochre_froglight")
            world.set(bx, 67, bz, "minecraft:lantern[hanging=false]")
            for cy in range(68, 72):
                world.set(bx, cy, bz, AIR)
            # Flanking low stone_brick_wall shoulders running parallel to the trail (zero corridor narrowing!)
            for step in (-1, 1):
                sx_w = bx + ox * step
                sz_w = bz + oz * step
                _ground_column(world, sx_w, sz_w, 64, "minecraft:polished_deepslate", sub_mat="minecraft:cobblestone", min_y=62)
                world.set(sx_w, 65, sz_w, "minecraft:stone_brick_wall")
                for cy in range(66, 70):
                    world.set(sx_w, cy, sz_w, AIR)
            braziers += 1

            # R=38: Slim lantern post
            lx = KOTH_CX + ox * 38 + px * side
            lz = KOTH_CZ + oz * 38 + pz * side
            _ground_column(world, lx, lz, 64, "minecraft:stone_bricks", sub_mat="minecraft:cobblestone", min_y=62)
            world.set(lx, 65, lz, "minecraft:stone_brick_wall")
            world.set(lx, 66, lz, "minecraft:spruce_fence")
            world.set(lx, 67, lz, "minecraft:spruce_fence")
            world.set(lx, 68, lz, "minecraft:lantern[hanging=false]")
            for cy in range(69, 72):
                world.set(lx, cy, lz, AIR)
            posts += 1
    return braziers, posts


def _build_ground_cover_and_froglights(world: SparseWorld) -> Tuple[int, int]:
    """Clustered wildflowers/ferns/short_grass strictly on valid grass/moss + ~28 buried froglights."""
    flora_placed = 0
    for z in range(KOTH_CZ - 54, KOTH_CZ + 55):
        for x in range(KOTH_CX - 54, KOTH_CX + 55):
            r = math.hypot(x - KOTH_CX, z - KOTH_CZ)
            if r < 17.0 or r > 53.5:
                continue
            if (
                _is_cardinal_trail(x, z, half_w=3)
                or _is_near_spawn_pad(x, z, margin=4.5)
                or _is_in_ruin_footprint(x, z, pad=6)
                or _is_in_bridge_box(x, z, pad_x=1, pad_z=1)
            ):
                continue
            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None or gy > 66:
                continue
            top = _base_name(world.get(x, gy, z))
            if top not in ("minecraft:grass_block", "minecraft:moss_block"):
                continue
            if world.get(x, gy + 1, z) != AIR:
                continue
            patch = blob_noise_3d_hash(x, 0, z, scale=6.2, seed=1201)
            detail = blob_noise_3d_hash(x, 1, z, scale=2.1, seed=1237)
            if patch > 0.62 and detail > 0.63:
                fi = int(blob_noise_3d_hash(x, 2, z, scale=8.5, seed=1297) * len(_FLOWERS)) % len(_FLOWERS)
                world.set(x, gy + 1, z, _FLOWERS[fi])
                flora_placed += 1
            elif patch > 0.49 and detail > 0.55:
                world.set(x, gy + 1, z, "minecraft:fern" if top == "minecraft:moss_block" else "minecraft:short_grass")
                flora_placed += 1

    # ~28 hidden ochre_froglight buried 1 block under moss_carpet for mob-free night combat
    hidden_lights = 0
    ring_plan = (
        (21.0, 8, 22.5),
        (31.5, 8, 11.25),
        (42.5, 12, 15.0),
    )
    for ring_r, count, offset_deg in ring_plan:
        for i in range(count):
            ang = math.radians(offset_deg + i * (360.0 / count))
            placed = False
            for r_try in (ring_r, ring_r + 1.5, ring_r - 1.5, ring_r + 3.0):
                lx = int(round(KOTH_CX + r_try * math.cos(ang)))
                lz = int(round(KOTH_CZ + r_try * math.sin(ang)))
                if (
                    _is_cardinal_trail(lx, lz, half_w=3)
                    or _is_near_spawn_pad(lx, lz, margin=4.5)
                    or _is_in_ruin_footprint(lx, lz, pad=6)
                    or _is_in_bridge_box(lx, lz, pad_x=1, pad_z=1)
                ):
                    continue
                if _is_water(world.get(lx, BROOK_WATER_Y, lz)):
                    continue
                gy = world.find_ground(lx, lz, ignore_foliage=True)
                if gy is None or gy > 66:
                    continue
                top = _base_name(world.get(lx, gy, lz))
                if top not in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:coarse_dirt"):
                    continue
                above = world.get(lx, gy + 1, lz)
                if above != AIR and _base_name(above) not in _FLOWERS and _base_name(above) not in ("minecraft:short_grass", "minecraft:fern"):
                    continue
                world.set(lx, gy, lz, "minecraft:ochre_froglight")
                world.set(lx, gy + 1, lz, "minecraft:moss_carpet")
                hidden_lights += 1
                placed = True
                break
            if not placed:
                continue
    return hidden_lights, flora_placed


# ---------------------------------------------------------------------------
# Public Entrypoint
# ---------------------------------------------------------------------------
def build_battlefield_and_walls(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build fortified caldera ramparts, 4 matching spawn archways, tactical ruins,
    2 symmetrical 5-wide bridges, outer trees, rocks & rich lighting for the 116x116 KOTH arena.
    """
    # 1. Fortified curtain wall (R=55.5..59.5, Y=58..71 w/ crenellations), 8 copper bastions & 360° barrier ring
    wall_blocks, bastions = _build_curtain_wall_and_bastions(world)

    # 1b. Twin arched mossy aqueduct waterfall spillways carved cleanly through the ring wall (NE & SW)
    aqueduct_spillways = _build_aqueduct_spillways(world)

    # 2. 4 matching grand cardinal spawn archways & flush 5x5 spawn pads
    gates = _build_cardinal_spawn_archways(world)

    # 3. 4 balanced open ruined stone-and-timber tactical structures (max height 3)
    ruins = _build_tactical_ruins(world, painter)

    # 4. 2 symmetrical 5-wide arched oak-and-stone bridges on East & West flanks
    bridges = _build_bridges(world)

    # 5. 8 low mossy rock outcrops (<= Y=67) + 10 light outer-perimeter custom trees
    boulders, trees, pruned_leaves = _build_boulders_and_trees(world, painter)

    # 6. Symmetric trail battle braziers (R=24) & slim lantern posts (R=38)
    braziers, lantern_posts = _build_trail_lighting(world)

    # 7. Clustered wildflowers/ferns + ~28 hidden froglights under moss_carpet
    hidden_froglights, flora_placed = _build_ground_cover_and_froglights(world)

    # 8. Solve connected/directional blockstates (stairs, walls, fences, bars, lanterns)
    solve_stats = solve_blockstates(world, KOTH_ZONE_BBOX, compact=False)

    barriers_placed = sum(
        1
        for _, _, _, st in world.iter_region_voxels(KOTH_ZONE_BBOX)
        if _base_name(st) == "minecraft:barrier"
    )

    # 9. Register arena zone & validated spawn markers
    world.add_zone(
        "KOTH_Arena",
        "koth_arena",
        KOTH_ZONE_BBOX,
        {
            "theme": "highland_caldera_fortress",
            "center": [KOTH_CX, KOTH_FLOOR_Y, KOTH_CZ],
            "radius": ARENA_INNER_R,
        },
    )

    marker_warnings: List[str] = []
    for sp_name, (sx, sy, sz, yaw) in KOTH_SPAWNS.items():
        res_sp = world.add_marker(
            Marker(
                name=sp_name,
                kind="spawn",
                pos=(sx, sy, sz),
                anchor_mode="standing_air",
                facing_yaw=yaw,
                metadata={"arena": "KOTH_Arena"},
            ),
            validate=True,
        )
        marker_warnings.extend(res_sp.get("warnings", []))

    return {
        "zone": "KOTH_Arena",
        "wall_blocks": wall_blocks,
        "bastions": bastions,
        "aqueduct_spillways": aqueduct_spillways,
        "gates": gates,
        "ruins": ruins,
        "bridges": bridges,
        "boulders": boulders,
        "trees": trees,
        "pruned_detached_leaves": pruned_leaves,
        "braziers": braziers,
        "lantern_posts": lantern_posts,
        "hidden_froglights": hidden_froglights,
        "flora_placed": flora_placed,
        "barriers_placed": barriers_placed,
        "markers": len(KOTH_SPAWNS),
        "marker_warnings": marker_warnings,
        "blockstate_updates": solve_stats.get("updated", 0),
    }
