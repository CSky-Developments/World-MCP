"""Multipurpose PvP Arena (72x72, center=(368, 64, 96)) — supports 1v1, 2v2, and FFA.

Design pillars:
  - Warm Sandstone & Stone Colosseum palette (clean, crisp, high-visibility combat floor)
  - 54x54 strictly flat walkable fighting floor (R<=27.0, Y=64, solid foundation to Y=60)
  - Symmetrical 3x3 inlaid spawn pads flush at Y=64 supporting 1v1, 2v2 (Red West / Blue East),
    and 8-way rotated FFA (zero overlaps)
  - 4 sculpted stepped 3x3 cover monuments (R≈14.1, Y=65..66) with centered recessed lanterns
  - Medium-detail Colosseum retaining wall (R=27.2..29.8, Y=64..69), framed vertical team
    wall emblems (West Red / East Blue), 8 buttress columns with weathered_cut_copper caps &
    inward-cantilevered hanging lanterns, continuous barrier cap (Y=70..75), and clean stone
    embankment with framed exterior azalea planter boxes strictly outside the steps
  - Arched West Entrance Gatehouse (X=338..342, Z=94..98) with transparent iron_bars portcullis
    and escape-proof barrier seal, served by a lit 5-wide connector walkway from KOTH
  - Zero decorative entities, zero redstone, zero banned 1.21.11/26.3 blocks
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    PVP_1V1_SPAWNS,
    PVP_2V2_SPAWNS,
    PVP_ARENA_RADIUS,
    PVP_CENTER,
    PVP_CX,
    PVP_CZ,
    PVP_FFA_SPAWNS,
    PVP_FIGHT_RADIUS,
    PVP_FLOOR_Y,
    PVP_ZONE_BBOX,
)

# Structural radii
FOUNDATION_Y = 60
INNER_ARENA_R = 18.0
RING_BORDER_OUTER_R = 18.8
WALL_INNER_R = 27.2
WALL_OUTER_R = 29.8
BARRIER_OUTER_R = 29.5
TERRACE_INNER_STEP_R = 31.2
TERRACE_OUTER_R = 32.6
STEP_OUTER_R = 33.8
APRON_OUTER_R = 35.0

# Exact 8-way symmetric Colosseum buttress column offsets (R = hypot(27, 11) ≈ 29.15)
COLUMN_OFFSETS: Tuple[Tuple[int, int], ...] = (
    (27, 11),
    (27, -11),
    (-27, 11),
    (-27, -11),
    (11, 27),
    (11, -27),
    (-11, 27),
    (-11, -27),
)

# 4 diagonal symmetrical 3x3 sculpted cover monument centers (R = hypot(10, 10) ≈ 14.14)
COVER_MONUMENTS: Tuple[Tuple[int, int], ...] = (
    (358, 86),   # NW
    (378, 86),   # NE
    (358, 106),  # SW
    (378, 106),  # SE
)

# West connector walkway lantern bollard X positions (every 14 blocks along Z=93 & Z=99)
WEST_BOLLARD_XS: Tuple[int, ...] = (292, 306, 320, 334)

# Flush light-pocket coordinates at Y=64 (solid ochre_froglight[axis=y] = light level 15)
FLOOR_LIGHT_POINTS: Tuple[Tuple[int, int], ...] = (
    # 4 cardinal points on center duel circle (R=6)
    (PVP_CX + 6, PVP_CZ),
    (PVP_CX - 6, PVP_CZ),
    (PVP_CX, PVP_CZ + 6),
    (PVP_CX, PVP_CZ - 6),
    # 4 diagonal points on center duel circle (R≈5.66)
    (PVP_CX + 4, PVP_CZ + 4),
    (PVP_CX + 4, PVP_CZ - 4),
    (PVP_CX - 4, PVP_CZ + 4),
    (PVP_CX - 4, PVP_CZ - 4),
    # 4 cardinal axis midpoints (R=12)
    (PVP_CX + 12, PVP_CZ),
    (PVP_CX - 12, PVP_CZ),
    (PVP_CX, PVP_CZ + 12),
    (PVP_CX, PVP_CZ - 12),
    # 4 diagonal outer track lights (R≈17.0 -> dx,dz = ±12)
    (PVP_CX + 12, PVP_CZ + 12),
    (PVP_CX + 12, PVP_CZ - 12),
    (PVP_CX - 12, PVP_CZ + 12),
    (PVP_CX - 12, PVP_CZ - 12),
    # 8 outer track lights aligned at 22.5° intervals (R≈24.2 -> ±22, ±10 / ±10, ±22)
    (PVP_CX + 22, PVP_CZ + 10),
    (PVP_CX + 22, PVP_CZ - 10),
    (PVP_CX - 22, PVP_CZ + 10),
    (PVP_CX - 22, PVP_CZ - 10),
    (PVP_CX + 10, PVP_CZ + 22),
    (PVP_CX + 10, PVP_CZ - 22),
    (PVP_CX - 10, PVP_CZ + 22),
    (PVP_CX - 10, PVP_CZ - 22),
)

# Exterior framed 3x3 planter box centers strictly outside stepped embankment (inner R >= 35.0 > 33.8)
OUTER_PLANTERS: Tuple[Tuple[int, int, bool], ...] = (
    # (dx, dz, flowering)
    (36, 0, True),     # E bay
    (0, 36, True),     # S bay
    (0, -36, True),    # N bay
    (26, 26, False),   # SE bay
    (26, -26, False),  # NE bay
    (-26, 26, False),  # SW bay
    (-26, -26, False), # NW bay
    (-35, 11, True),   # W-SW bay (clear of Z=94..98 path & Z=99 bollards)
    (-35, -11, True),  # W-NW bay (clear of Z=94..98 path & Z=93 bollards)
)


def _clear_arena_air(world: SparseWorld) -> None:
    """Clear any stray blocks above ground inside the colosseum and outer planter envelope."""
    r_clear = int(math.ceil(PVP_ARENA_RADIUS)) + 2
    for dx in range(-r_clear, r_clear + 1):
        for dz in range(-r_clear, r_clear + 1):
            if math.hypot(dx, dz) <= PVP_ARENA_RADIUS + 2.0:
                wx, wz = PVP_CX + dx, PVP_CZ + dz
                world.fill_box(wx, PVP_FLOOR_Y + 1, wz, wx, 80, wz, AIR)


def _build_foundation_and_floor(world: SparseWorld, seed_offset: int) -> Dict[str, int]:
    """Build solid foundation (Y=60..63) and strictly flat 54x54 fighting floor (Y=64)."""
    r_int = int(math.ceil(PVP_ARENA_RADIUS))
    light_set: Set[Tuple[int, int]] = set(FLOOR_LIGHT_POINTS)
    floor_blocks = 0

    for dx in range(-r_int, r_int + 1):
        for dz in range(-r_int, r_int + 1):
            r = math.hypot(dx, dz)
            if r > PVP_ARENA_RADIUS:
                continue
            wx, wz = PVP_CX + dx, PVP_CZ + dz

            # Solid foundation underneath the entire colosseum
            world.fill_box(wx, FOUNDATION_Y, wz, wx, PVP_FLOOR_Y - 1, wz, "minecraft:stone")

            if r > PVP_FIGHT_RADIUS:
                # Outer floor under wall, embankment & clean apron filled solid at Y=64
                if r <= APRON_OUTER_R:
                    world.set(wx, PVP_FLOOR_Y, wz, "minecraft:stone_bricks")
                else:
                    world.set(wx, PVP_FLOOR_Y, wz, "minecraft:grass_block")
                continue

            floor_blocks += 1
            adx, adz = abs(dx), abs(dz)

            # 1) Center emblem & duel cross at (368, 64, 96)
            if dx == 0 and dz == 0:
                state = "minecraft:gold_block"
            elif (adx <= 2 and dz == 0) or (adz <= 2 and dx == 0):
                state = "minecraft:gold_block" if (adx == 1 or adz == 1) else "minecraft:chiseled_stone_bricks"
            elif adx == 1 and adz == 1:
                state = "minecraft:chiseled_sandstone"
            # 2) Crisp concentric center duel circle (R=5.5..6.5)
            elif 5.5 <= r <= 6.5:
                state = "minecraft:chiseled_sandstone"
            elif 4.8 <= r < 5.5:
                state = "minecraft:stone_bricks"
            # 3) Inner duel sand field (R <= 18.0) with crisp symmetrical cardinal sightlines
            elif r <= INNER_ARENA_R:
                if dz == 0 and adx > 6:
                    if dx < 0 and adx >= 13:
                        state = "minecraft:red_terracotta"
                    elif dx > 0 and adx >= 13:
                        state = "minecraft:blue_terracotta"
                    else:
                        state = "minecraft:polished_andesite"
                elif dx == 0 and adz > 6:
                    state = "minecraft:polished_andesite"
                elif adx == adz and r > 6.5:
                    state = "minecraft:chiseled_sandstone"
                else:
                    n = blob_noise_3d_hash(wx, PVP_FLOOR_Y, wz, scale=7.2, seed=seed_offset + 3)
                    state = "minecraft:sandstone" if n > 0.64 else "minecraft:smooth_sandstone"
            # 4) Crisp separating rim ring between inner duel sand and outer perimeter track
            elif r <= RING_BORDER_OUTER_R:
                if (dx == 0 or dz == 0) or (adx == adz):
                    state = "minecraft:chiseled_stone_bricks"
                else:
                    state = "minecraft:stone_bricks"
            # 5) Clean neutral outer perimeter track (18.8 < R <= 27.0)
            else:
                if r >= 26.2:
                    state = "minecraft:stone_bricks"
                elif dz == 0:
                    state = "minecraft:polished_andesite"
                elif dx == 0 or adx == adz:
                    state = "minecraft:chiseled_sandstone"
                else:
                    n = blob_noise_3d_hash(wx, PVP_FLOOR_Y, wz, scale=6.8, seed=seed_offset + 17)
                    state = "minecraft:andesite" if n > 0.66 else "minecraft:polished_andesite"

            # Embed clean flush solid ochre_froglight pockets for safe bright illumination
            if (wx, wz) in light_set:
                state = "minecraft:ochre_froglight[axis=y]"

            world.set(wx, PVP_FLOOR_Y, wz, state)

    return {"fighting_floor_blocks": floor_blocks}


def _paint_spawn_pads(world: SparseWorld) -> None:
    """Paint crisp, symmetrical, non-overlapping 3x3 inlaid pads for FFA, 2v2, and 1v1 at Y=64."""
    # 1) All 8 rotated FFA octagon pads (3x3 chiseled_sandstone + stone_bricks corners + chiseled center)
    for _name, (mx, _my, mz, _yaw) in PVP_FFA_SPAWNS.items():
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                if dx == 0 and dz == 0:
                    st = "minecraft:chiseled_stone_bricks"
                elif abs(dx) == 1 and abs(dz) == 1:
                    st = "minecraft:stone_bricks"
                else:
                    st = "minecraft:chiseled_sandstone"
                world.set(mx + dx, PVP_FLOOR_Y, mz + dz, st)

    # 2) All 4 2v2 team pads (3x3 framed red_terracotta / blue_terracotta + solid concrete center)
    for name, (mx, _my, mz, _yaw) in PVP_2V2_SPAWNS.items():
        is_red = "Red" in name
        border = "minecraft:red_terracotta" if is_red else "minecraft:blue_terracotta"
        core = "minecraft:red_concrete" if is_red else "minecraft:blue_concrete"
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                st = core if (dx == 0 and dz == 0) else border
                world.set(mx + dx, PVP_FLOOR_Y, mz + dz, st)

    # 3) Both 1v1 duel pads (3x3 red_terracotta / blue_terracotta + chiseled_stone_bricks center)
    for name, (mx, _my, mz, _yaw) in PVP_1V1_SPAWNS.items():
        is_red = name.endswith("_A")
        border = "minecraft:red_terracotta" if is_red else "minecraft:blue_terracotta"
        for dx in range(-1, 2):
            for dz in range(-1, 2):
                st = "minecraft:chiseled_stone_bricks" if (dx == 0 and dz == 0) else border
                world.set(mx + dx, PVP_FLOOR_Y, mz + dz, st)


def _build_cover_plinths(world: SparseWorld) -> int:
    """Place 4 symmetrical sculpted stepped 3x3 cover monuments with recessed center lanterns."""
    placed = 0
    for mx, mz in COVER_MONUMENTS:
        for ox in range(-1, 2):
            for oz in range(-1, 2):
                wx, wz = mx + ox, mz + oz
                is_center = (ox == 0 and oz == 0)
                is_corner = (abs(ox) == 1 and abs(oz) == 1)

                # Y=64: crisp flush stone_bricks base inlay
                world.set(
                    wx,
                    PVP_FLOOR_Y,
                    wz,
                    "minecraft:chiseled_stone_bricks" if is_center else "minecraft:stone_bricks",
                )
                # Y=65: stone_bricks cross & core, sculpted chiseled_sandstone corners
                if is_corner or is_center:
                    world.set(wx, PVP_FLOOR_Y + 1, wz, "minecraft:chiseled_sandstone")
                else:
                    world.set(wx, PVP_FLOOR_Y + 1, wz, "minecraft:stone_bricks")

                # Y=66: centered recessed lantern, smooth_sandstone_slab cardinal caps, stepped open corners
                if is_center:
                    world.set(wx, PVP_FLOOR_Y + 2, wz, "minecraft:lantern[hanging=false]")
                elif not is_corner:
                    world.set(wx, PVP_FLOOR_Y + 2, wz, "minecraft:smooth_sandstone_slab[type=bottom]")
                else:
                    world.set(wx, PVP_FLOOR_Y + 2, wz, AIR)
                placed += 1
    return placed


def _build_perimeter_wall_and_embankment(world: SparseWorld, seed_offset: int) -> None:
    """Build escape-proof retaining wall (R=27.2..29.8), framed team wall emblems, and clean stone steps."""
    r_int = int(math.ceil(PVP_ARENA_RADIUS))

    for dx in range(-r_int, r_int + 1):
        for dz in range(-r_int, r_int + 1):
            r = math.hypot(dx, dz)
            if r < WALL_INNER_R or r > PVP_ARENA_RADIUS:
                continue
            wx, wz = PVP_CX + dx, PVP_CZ + dz
            adz = abs(dz)
            adx = abs(dx)

            if r <= WALL_OUTER_R:
                # Subtle architectural weathering near outer lower face only
                n = blob_noise_3d_hash(wx, 65, wz, scale=5.5, seed=seed_offset + 31)
                dado = "minecraft:mossy_stone_bricks" if (r >= 29.0 and n > 0.72) else (
                    "minecraft:cracked_stone_bricks" if (r >= 28.6 and n < 0.20) else "minecraft:stone_bricks"
                )
                world.set(wx, 65, wz, dado)
                world.set(wx, 66, wz, "minecraft:stone_bricks")

                is_inner_face = r <= WALL_INNER_R + 1.35
                n2 = blob_noise_3d_hash(wx, 67, wz, scale=6.0, seed=seed_offset + 43)
                sandstone = "minecraft:sandstone" if n2 > 0.66 else "minecraft:smooth_sandstone"

                # Default sandstone frieze (Y=67..68) + coping slab (Y=69)
                world.set(wx, 67, wz, sandstone)
                world.set(wx, 68, wz, "minecraft:smooth_sandstone")
                world.set(wx, 69, wz, "minecraft:stone_brick_slab[type=bottom]")

                if is_inner_face:
                    if adz <= 7 and dx < 0 and adz >= 3:
                        # Framed West Red vertical banner bays flanking the arched West gatehouse (Z=94..98)
                        terracotta = "minecraft:red_terracotta"
                        concrete = "minecraft:red_concrete"
                        if adz == 7:
                            for y in range(65, 69):
                                world.set(wx, y, wz, "minecraft:stone_bricks")
                        elif adz in (3, 6):
                            world.set(wx, 65, wz, "minecraft:stone_bricks")
                            for y in range(66, 69):
                                world.set(wx, y, wz, "minecraft:stripped_oak_log[axis=y]")
                        else:
                            # Clean vertical terracotta / concrete banner stripes (adz 4, 5)
                            world.set(wx, 65, wz, "minecraft:chiseled_stone_bricks")
                            stripe = concrete if adz == 4 else terracotta
                            for y in range(66, 69):
                                world.set(wx, y, wz, stripe)
                    elif adz <= 7 and dx > 0:
                        # Framed East Blue vertical banner bays + framed Blue central shield crest
                        terracotta = "minecraft:blue_terracotta"
                        concrete = "minecraft:blue_concrete"
                        if adz == 7:
                            for y in range(65, 69):
                                world.set(wx, y, wz, "minecraft:stone_bricks")
                        elif adz in (2, 3, 6):
                            world.set(wx, 65, wz, "minecraft:stone_bricks")
                            for y in range(66, 69):
                                world.set(wx, y, wz, "minecraft:stripped_oak_log[axis=y]")
                        elif adz in (4, 5):
                            world.set(wx, 65, wz, "minecraft:chiseled_stone_bricks")
                            stripe = concrete if adz == 4 else terracotta
                            for y in range(66, 69):
                                world.set(wx, y, wz, stripe)
                        else:
                            # Center shield crest (adz 0, 1)
                            world.set(wx, 65, wz, "minecraft:chiseled_stone_bricks")
                            stripe = concrete if dz == 0 else terracotta
                            for y in range(66, 69):
                                world.set(wx, y, wz, stripe)
                    elif adx <= 1:
                        world.set(wx, 67, wz, "minecraft:chiseled_stone_bricks")
                        if dx == 0:
                            world.set(wx, 66, wz, "minecraft:chiseled_stone_bricks")
                    elif adz == adx:
                        world.set(wx, 67, wz, "minecraft:chiseled_sandstone")

            elif r <= TERRACE_OUTER_R:
                # Crisp clean stone_bricks embankment terrace — zero grass/moss poking through steps
                world.set(wx, 65, wz, "minecraft:stone_bricks")
                if r <= TERRACE_INNER_STEP_R:
                    world.set(wx, 66, wz, "minecraft:stone_brick_slab[type=bottom]")
                else:
                    world.set(wx, 66, wz, AIR)
            elif r <= STEP_OUTER_R:
                # Crisp stepped stone apron descending evenly to meadow Y=64
                world.set(wx, 65, wz, "minecraft:stone_brick_slab[type=bottom]")
                world.set(wx, 66, wz, AIR)
            else:
                # Keep outer apron strictly clear above Y=64
                world.set(wx, 65, wz, AIR)


def _build_buttress_columns_and_lanterns(world: SparseWorld) -> int:
    """Build 8 symmetric Colosseum buttress columns with copper caps and hanging lanterns."""
    for cdx, cdz in COLUMN_OFFSETS:
        cx, cz = PVP_CX + cdx, PVP_CZ + cdz
        sx = 1 if cdx > 0 else -1
        sz = 1 if cdz > 0 else -1

        # 3x3 sturdy stone & sandstone buttress shaft (Y=64..71)
        for ox in range(-1, 2):
            for oz in range(-1, 2):
                wx, wz = cx + ox, cz + oz
                is_corner = abs(ox) == 1 and abs(oz) == 1
                is_center = ox == 0 and oz == 0

                world.set(wx, 64, wz, "minecraft:stone_bricks")
                world.set(wx, 65, wz, "minecraft:stone_bricks")
                world.set(wx, 66, wz, "minecraft:chiseled_stone_bricks" if not is_corner else "minecraft:stone_bricks")

                if is_center:
                    for y in range(67, 72):
                        world.set(wx, y, wz, "minecraft:stripped_oak_log[axis=y]")
                elif not is_corner:
                    for y in range(67, 71):
                        world.set(wx, y, wz, "minecraft:smooth_sandstone")
                    world.set(wx, 71, wz, "minecraft:chiseled_sandstone")
                else:
                    # Compatible sandstone_wall ribs (never smooth_sandstone_wall)
                    for y in range(67, 71):
                        world.set(wx, y, wz, "minecraft:sandstone_wall")
                    world.set(wx, 71, wz, "minecraft:chiseled_sandstone")

        # Stepped weathered_cut_copper roof cap (Y=72..74)
        for ox in range(-1, 2):
            for oz in range(-1, 2):
                wx, wz = cx + ox, cz + oz
                if ox == 0 and oz == 0:
                    world.set(wx, 72, wz, "minecraft:weathered_cut_copper")
                    world.set(wx, 73, wz, "minecraft:weathered_cut_copper")
                    world.set(wx, 74, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")
                else:
                    world.set(wx, 72, wz, "minecraft:weathered_cut_copper_slab[type=bottom]")

        # Outer radial buttress spur stepping cleanly onto the terraced embankment
        if abs(cdx) > abs(cdz):
            spur_dx, spur_dz = sx, 0
        else:
            spur_dx, spur_dz = 0, sz

        for dist, top_y in ((2, 67), (3, 66), (4, 65)):
            px, pz = cx + spur_dx * dist, cz + spur_dz * dist
            for y in range(64, top_y + 1):
                world.set(px, y, pz, "minecraft:stone_bricks" if y < top_y else "minecraft:stone_brick_slab[type=bottom]")

        # Inward cantilevered bracket holding hanging lantern via iron_chain[axis=y]
        # Attach straight into the inner-corner row/column of the 3x3 buttress for zero gap
        if abs(cdx) > abs(cdz):
            arm_base_x, arm_base_z = cx - sx, cz - sz
            step_x, step_z = -sx, 0
        else:
            arm_base_x, arm_base_z = cx - sx, cz - sz
            step_x, step_z = 0, -sz

        # Ensure solid attachment at Y=71 on the column face, then extend 2 blocks inward
        world.set(arm_base_x, 71, arm_base_z, "minecraft:smooth_sandstone")
        arm1_x, arm1_z = arm_base_x + step_x, arm_base_z + step_z
        arm2_x, arm2_z = arm_base_x + step_x * 2, arm_base_z + step_z * 2
        world.set(arm1_x, 71, arm1_z, "minecraft:stone_bricks")
        world.set(arm2_x, 71, arm2_z, "minecraft:stone_bricks")
        world.set(arm2_x, 70, arm2_z, "minecraft:iron_chain[axis=y]")
        world.set(arm2_x, 69, arm2_z, "minecraft:lantern[hanging=true]")

    return len(COLUMN_OFFSETS)


def _build_west_gatehouse(world: SparseWorld) -> None:
    """Carve a framed arched West Entrance Gatehouse (X=338..342, Z=94..98) with iron_bars portcullis."""
    # 1) Open sightline throat through embankment and retaining wall (Z=95..97, X=334..342)
    for wx in range(334, 343):
        for wz in range(95, 98):
            world.set(
                wx,
                PVP_FLOOR_Y,
                wz,
                "minecraft:chiseled_stone_bricks" if wx == 340 else (
                    "minecraft:stone_bricks" if (wx in (339, 341)) else "minecraft:polished_andesite"
                ),
            )
            world.fill_box(wx, 65, wz, wx, 68, wz, AIR)

    # Clear walkway curbs directly up to the outer stepped pier toes (X=334..337, Z=94 & 98)
    for wx in range(334, 338):
        for wz in (94, 98):
            world.set(wx, PVP_FLOOR_Y, wz, "minecraft:smooth_sandstone" if (wx % 6 == 0) else "minecraft:stone_bricks")
            world.fill_box(wx, 65, wz, wx, 70, wz, AIR)

    # 2) Tall stepped sandstone/stone-brick piers flanking the opening (Z=94 & Z=98, X=338..342)
    for pz in (94, 98):
        # Core gatehouse pier (X=340)
        world.set(340, 64, pz, "minecraft:stone_bricks")
        world.set(340, 65, pz, "minecraft:stone_bricks")
        world.set(340, 66, pz, "minecraft:stone_bricks")
        world.set(340, 67, pz, "minecraft:chiseled_sandstone")
        world.set(340, 68, pz, "minecraft:smooth_sandstone")
        world.set(340, 69, pz, "minecraft:smooth_sandstone")
        world.set(340, 70, pz, "minecraft:smooth_sandstone")
        world.set(340, 71, pz, "minecraft:chiseled_sandstone")
        world.set(340, 72, pz, "minecraft:weathered_cut_copper")
        world.set(340, 73, pz, "minecraft:weathered_cut_copper_slab[type=bottom]")

        # Outer & inner framed pier shafts (X=339 & X=341)
        for px in (339, 341):
            world.set(px, 64, pz, "minecraft:stone_bricks")
            world.set(px, 65, pz, "minecraft:stone_bricks")
            world.set(px, 66, pz, "minecraft:chiseled_stone_bricks")
            world.set(px, 67, pz, "minecraft:smooth_sandstone")
            world.set(px, 68, pz, "minecraft:smooth_sandstone")
            world.set(px, 69, pz, "minecraft:smooth_sandstone")
            world.set(px, 70, pz, "minecraft:chiseled_sandstone")
            world.set(px, 71, pz, "minecraft:stone_brick_slab[type=bottom]")

        # Stepped outer & inner pier toes + hanging lantern corbels (X=338 outside, X=342 inside)
        for px in (338, 342):
            world.set(px, 64, pz, "minecraft:stone_bricks")
            world.set(px, 65, pz, "minecraft:stone_bricks")
            world.set(px, 66, pz, "minecraft:stone_brick_slab[type=bottom]")
            world.set(px, 67, pz, AIR)
            world.set(px, 68, pz, "minecraft:lantern[hanging=true]")
            world.set(px, 69, pz, "minecraft:stone_bricks")
            world.set(px, 70, pz, "minecraft:stone_brick_slab[type=bottom]")

    # 3) Clean transparent iron_bars portcullis gate at X=340, Z=95..97, Y=65..67 (+ arch peak at Z=96, Y=68)
    for pz in (95, 96, 97):
        for py in (65, 66, 67):
            world.set(340, py, pz, "minecraft:iron_bars")
    world.set(340, 68, 96, "minecraft:iron_bars")

    # 4) Framed arch haunches & lintel spanning X=339..341, Z=95..97 (Y=68..72)
    for px in (339, 340, 341):
        # Upside-down stair arch haunches: solid back hugs pier at Z=94 (north) / Z=98 (south)
        world.set(px, 68, 95, "minecraft:smooth_sandstone_stairs[facing=north,half=top]")
        world.set(px, 68, 97, "minecraft:smooth_sandstone_stairs[facing=south,half=top]")

        # Lintel course at Y=69 with chiseled stone keystone
        world.set(px, 69, 95, "minecraft:smooth_sandstone")
        world.set(px, 69, 96, "minecraft:chiseled_stone_bricks")
        world.set(px, 69, 97, "minecraft:smooth_sandstone")

        if px == 340:
            # Subtle Team Red crest centered above gatehouse arch
            world.set(px, 70, 95, "minecraft:red_terracotta")
            world.set(px, 70, 96, "minecraft:red_concrete")
            world.set(px, 70, 97, "minecraft:red_terracotta")
            world.set(px, 71, 95, "minecraft:stone_bricks")
            world.set(px, 71, 96, "minecraft:chiseled_sandstone")
            world.set(px, 71, 97, "minecraft:stone_bricks")
            world.set(px, 72, 95, "minecraft:stone_brick_slab[type=bottom]")
            world.set(px, 72, 96, "minecraft:weathered_cut_copper_slab[type=bottom]")
            world.set(px, 72, 97, "minecraft:stone_brick_slab[type=bottom]")
        else:
            # Stepped cornice ledges flanking center parapet
            world.set(px, 70, 95, "minecraft:stone_brick_slab[type=bottom]")
            world.set(px, 70, 96, "minecraft:chiseled_sandstone")
            world.set(px, 70, 97, "minecraft:stone_brick_slab[type=bottom]")
            world.fill_box(px, 71, 95, px, 72, 97, AIR)


def _add_barrier_cap(world: SparseWorld) -> int:
    """Seal perimeter above wall (Y=70..75, R=27.2..29.5) and gatehouse header (Y=65..74) with barriers."""
    r_int = int(math.ceil(BARRIER_OUTER_R))
    placed = 0
    for dx in range(-r_int, r_int + 1):
        for dz in range(-r_int, r_int + 1):
            r = math.hypot(dx, dz)
            if WALL_INNER_R <= r <= BARRIER_OUTER_R:
                wx, wz = PVP_CX + dx, PVP_CZ + dz
                for y in range(70, 76):
                    if world.get(wx, y, wz) == AIR:
                        world.set(wx, y, wz, "minecraft:barrier")
                        placed += 1

    # Explicitly verify zero open air cells in the West gatehouse vertical plane (X=340, Z=95..97, Y=65..74)
    for wz in (95, 96, 97):
        for y in range(65, 75):
            if world.get(340, y, wz) == AIR:
                world.set(340, y, wz, "minecraft:barrier")
                placed += 1
    return placed


def _build_outer_planters(world: SparseWorld) -> int:
    """Add neat framed 3x3 stone_bricks curb boxes with azalea shrubs strictly outside stone steps."""
    count = 0
    for dx, dz, flowering in OUTER_PLANTERS:
        px, pz = PVP_CX + dx, PVP_CZ + dz
        for ox in range(-1, 2):
            for oz in range(-1, 2):
                wx, wz = px + ox, pz + oz
                if ox == 0 and oz == 0:
                    world.set(wx, 64, wz, "minecraft:moss_block")
                    world.set(wx, 65, wz, "minecraft:flowering_azalea" if flowering else "minecraft:azalea")
                else:
                    world.set(wx, 64, wz, "minecraft:stone_bricks")
                    world.set(wx, 65, wz, "minecraft:stone_brick_slab[type=bottom]")
        count += 1
    return count


def _build_west_connector_path(world: SparseWorld, seed_offset: int) -> None:
    """Build clean 5-wide connector walkway from KOTH East edge (X=290) to West gatehouse (X=338)."""
    for wx in range(290, 338):
        for wz in range(94, 99):
            # Clear headroom along the full walkway straight up to the arched gatehouse
            world.fill_box(wx, PVP_FLOOR_Y + 1, wz, wx, PVP_FLOOR_Y + 4, wz, AIR)
            is_curb = wz in (94, 98)
            if is_curb:
                st = "minecraft:smooth_sandstone" if (wx % 6 == 0) else "minecraft:stone_bricks"
            else:
                n = blob_noise_3d_hash(wx, PVP_FLOOR_Y, wz, scale=5.5, seed=seed_offset + 73)
                st = "minecraft:stone_bricks" if n > 0.63 else "minecraft:polished_andesite"
            world.set(wx, PVP_FLOOR_Y, wz, st)

    # Slim lantern bollards every 14 blocks flanking the walkway (X=292, 306, 320, 334, Z=93/99)
    for bx in WEST_BOLLARD_XS:
        for bz in (93, 99):
            world.set(bx, 64, bz, "minecraft:stone_bricks")
            world.set(bx, 65, bz, "minecraft:stone_brick_wall")
            world.set(bx, 66, bz, "minecraft:lantern[hanging=false]")


def _register_zone_and_markers(world: SparseWorld) -> List[str]:
    """Register Multipurpose_PvP_Arena zone and all 15 validated markers."""
    world.add_zone(
        name="Multipurpose_PvP_Arena",
        kind="pvp_arena",
        bbox=PVP_ZONE_BBOX,
        metadata={
            "center": list(PVP_CENTER),
            "arena_radius": PVP_ARENA_RADIUS,
            "fight_radius": PVP_FIGHT_RADIUS,
            "floor_y": PVP_FLOOR_Y,
            "modes": ["1v1", "2v2", "FFA"],
        },
    )

    warnings: List[str] = []

    def _add(m: Marker) -> None:
        res = world.add_marker(m, validate=True)
        warnings.extend(res.get("warnings", []))

    _add(Marker(
        name="PvP_Center",
        kind="pvp_center",
        pos=PVP_CENTER,
        anchor_mode="standing_air",
        facing_yaw=0.0,
        min_clearance_radius=0.0,
        metadata={"role": "arena_center"},
    ))

    for name, (x, y, z, yaw) in PVP_1V1_SPAWNS.items():
        _add(Marker(
            name=name,
            kind="pvp_1v1",
            pos=(x, y, z),
            anchor_mode="standing_air",
            facing_yaw=yaw,
            min_clearance_radius=0.0,
            metadata={"mode": "1v1", "team": "red" if name.endswith("_A") else "blue"},
        ))

    for name, (x, y, z, yaw) in PVP_2V2_SPAWNS.items():
        _add(Marker(
            name=name,
            kind="pvp_2v2",
            pos=(x, y, z),
            anchor_mode="standing_air",
            facing_yaw=yaw,
            min_clearance_radius=0.0,
            metadata={"mode": "2v2", "team": "red" if "Red" in name else "blue"},
        ))

    for name, (x, y, z, yaw) in PVP_FFA_SPAWNS.items():
        _add(Marker(
            name=name,
            kind="pvp_ffa",
            pos=(x, y, z),
            anchor_mode="standing_air",
            facing_yaw=yaw,
            min_clearance_radius=0.0,
            metadata={"mode": "FFA"},
        ))

    return warnings


def build_pvp_arena(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build ONE shared 72x72 Multipurpose PvP Arena supporting 1v1, 2v2, and FFA."""
    seed_offset = int(getattr(painter, "seed", 7331))

    _clear_arena_air(world)
    floor_info = _build_foundation_and_floor(world, seed_offset)
    _paint_spawn_pads(world)
    plinth_columns = _build_cover_plinths(world)
    _build_perimeter_wall_and_embankment(world, seed_offset)
    _build_buttress_columns_and_lanterns(world)
    buttresses = len(COLUMN_OFFSETS)
    _build_west_connector_path(world, seed_offset)
    _build_west_gatehouse(world)
    barriers = _add_barrier_cap(world)
    planters = _build_outer_planters(world)

    # Solve wall/slab/lantern connections strictly inside the PvP zone
    solve_stats = solve_blockstates(world, PVP_ZONE_BBOX, compact=False)

    # Register zone & all 15 markers with validation
    marker_warnings = _register_zone_and_markers(world)

    return {
        "zone": "Multipurpose_PvP_Arena",
        "center": list(PVP_CENTER),
        "fighting_floor_blocks": floor_info["fighting_floor_blocks"],
        "cover_plinth_blocks": plinth_columns,
        "buttress_columns": buttresses,
        "barriers_placed": barriers,
        "outer_planters": planters,
        "floor_lights": len(FLOOR_LIGHT_POINTS),
        "markers": 1 + len(PVP_1V1_SPAWNS) + len(PVP_2V2_SPAWNS) + len(PVP_FFA_SPAWNS),
        "marker_warnings": marker_warnings,
        "solver": solve_stats,
    }
