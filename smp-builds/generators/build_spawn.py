"""Generator for 1. MAIN SMP SPAWN — clean, open, medium-detail private SMP spawn."""
from __future__ import annotations

import math
import os
import random
import sys
from typing import Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from world_mcp_engine import WorldBuilder

SX, SY, SZ = 60, 22, 58
CENTER_X, CENTER_Z = 30, 29
AFK_MIN_X, AFK_MAX_X = 36, 52
AFK_MIN_Z, AFK_MAX_Z = 36, 52


def _in_plaza(x: int, z: int) -> bool:
    """Return True if (x, z) lies inside the ~39x39 rounded-octagonal main plaza."""
    dx = abs(x - CENTER_X)
    dz = abs(z - CENTER_Z)
    return max(dx, dz) <= 19 and (dx + dz) <= 28


def _in_afk_interior(x: int, z: int) -> bool:
    """Return True if (x, z) lies inside the 17x17 lowered AFK pit interior."""
    return AFK_MIN_X <= x <= AFK_MAX_X and AFK_MIN_Z <= z <= AFK_MAX_Z


def _is_path_tile(x: int, z: int) -> bool:
    """Return True if (x, z) belongs to one of the main radiating pathways outside the plaza."""
    # North path to NPC pavilion (x=28..32, z=16..29)
    if 28 <= x <= 32 and 16 <= z <= CENTER_Z:
        return True
    # South path to survival exit gate (x=28..32, z=29..57)
    if 28 <= x <= 32 and CENTER_Z <= z < SZ:
        return True
    # West path to survival exit gate (z=27..31, x=0..30)
    if 27 <= z <= 31 and 0 <= x <= CENTER_X:
        return True
    # SE path to AFK pit stairs (leading smoothly to x=38..42, z=35)
    if 30 <= x <= 42 and 29 <= z <= 35:
        # Diagonal band connecting (30, 29) -> (40, 35)
        target_z = 29 + (x - 30) * 0.6
        if abs(z - target_z) <= 2.2:
            return True
    return False


def _stone_mix(x: int, z: int, rng_seed: int = 17) -> str:
    """Deterministic stone-brick & mossy-stone-brick palette variation."""
    h = (x * 73856093 ^ z * 19349663 ^ rng_seed * 83492791) & 0xFF
    if h < 26:
        return "minecraft:mossy_stone_bricks"
    if h < 64:
        return "minecraft:polished_andesite"
    return "minecraft:stone_bricks"


def _build_foundation(wb: WorldBuilder) -> None:
    """Lay solid ground layers y=0..3 so y=0 is 100% solid for 6-connected BFS."""
    wb.fill(0, 0, 0, SX - 1, 0, SZ - 1, "minecraft:stone")
    wb.fill(0, 1, 0, SX - 1, 1, SZ - 1, "minecraft:stone")
    wb.fill(0, 2, 0, SX - 1, 2, SZ - 1, "minecraft:dirt")
    wb.fill(0, 3, 0, SX - 1, 3, SZ - 1, "minecraft:grass_block[snowy=false]")

    # Gentle outer landscaping berms (y=4) in quiet grass corners away from paths/structures
    for x in range(1, SX - 1):
        for z in range(1, SZ - 1):
            if _in_plaza(x, z) or _is_path_tile(x, z):
                continue
            if 20 <= x <= 39 and 4 <= z <= 18:
                continue  # NPC area + margin
            if AFK_MIN_X - 3 <= x <= AFK_MAX_X + 3 and AFK_MIN_Z - 3 <= z <= AFK_MAX_Z + 3:
                continue  # AFK pit + margin
            near_edge = min(x, SX - 1 - x, z, SZ - 1 - z)
            if 2 <= near_edge <= 6 and ((x * 31 + z * 17) % 19 < 4):
                wb.set(x, 3, z, "minecraft:dirt")
                wb.set(x, 4, z, "minecraft:grass_block[snowy=false]")


def _build_plaza_and_fountain(wb: WorldBuilder) -> None:
    """Build the ~39x39 rounded-octagonal plaza at y=4 with compass-rose inlay & low fountain."""
    for x in range(SX):
        for z in range(SZ):
            if not _in_plaza(x, z):
                continue
            wb.set(x, 3, z, "minecraft:stone")
            dx = abs(x - CENTER_X)
            dz = abs(z - CENTER_Z)

            # Outer border trim, inner calcite ring, walkway inlays, or stone/andesite base
            if max(dx, dz) == 19 or (dx + dz) == 28:
                block = "minecraft:polished_deepslate"
            elif max(dx, dz) == 17 or (dx + dz) == 26:
                block = "minecraft:calcite"
            elif (dx <= 1 and dz >= 4) or (dz <= 1 and dx >= 4):
                # Cardinal oak plank walkway inlays
                block = "minecraft:oak_planks"
            elif abs(dx - dz) <= 1 and 5 <= dx <= 11:
                # Subtle diagonal walkway accent toward SE AFK pit & corners
                block = "minecraft:polished_andesite"
            elif (dx % 4 == 0 and dz % 4 == 0) and max(dx, dz) >= 8:
                block = "minecraft:polished_andesite"
            else:
                block = _stone_mix(x, z)
            wb.set(x, 4, z, block)

    # Flush lighting inlays at plaza quadrant points so spawn is brightly lit without clutter
    for lx, lz in [
        (20, 19), (40, 19), (20, 39),
        (30, 18), (30, 40), (19, 29), (41, 29),
    ]:
        wb.set(lx, 4, lz, "minecraft:sea_lantern")

    # Compass-rose floor inlay around (30, 4, 29)
    for x in range(CENTER_X - 6, CENTER_X + 7):
        for z in range(CENTER_Z - 6, CENTER_Z + 7):
            dx = abs(x - CENTER_X)
            dz = abs(z - CENTER_Z)
            dist = math.hypot(dx, dz)
            if 5.2 <= dist <= 6.2:
                wb.set(x, 4, z, "minecraft:polished_deepslate")
            elif (dx == 0 and dz <= 5) or (dz == 0 and dx <= 5):
                wb.set(x, 4, z, "minecraft:calcite")
            elif dx == dz and dx <= 4:
                wb.set(x, 4, z, "minecraft:polished_deepslate")
            elif dist <= 4.5:
                wb.set(x, 4, z, "minecraft:polished_andesite")

    # Center 1-block gold pip at (30, 4, 29)
    wb.set(CENTER_X, 4, CENTER_Z, "minecraft:gold_block")

    # Clean low stone & water fountain (radius 3, height 4 above plaza -> y=5..8, max sightlines)
    for x in range(CENTER_X - 3, CENTER_X + 4):
        for z in range(CENTER_Z - 3, CENTER_Z + 4):
            dx = x - CENTER_X
            dz = z - CENTER_Z
            d = math.hypot(dx, dz)
            if 2.3 <= d <= 3.35:
                if abs(dx) == 0:
                    facing = "north" if dz < 0 else "south"
                    wb.set(x, 5, z, f"minecraft:stone_brick_stairs[facing={facing},half=bottom,shape=straight,waterlogged=false]")
                elif abs(dz) == 0:
                    facing = "west" if dx < 0 else "east"
                    wb.set(x, 5, z, f"minecraft:stone_brick_stairs[facing={facing},half=bottom,shape=straight,waterlogged=false]")
                elif abs(dx) == 2 and abs(dz) == 2:
                    wb.set(x, 5, z, "minecraft:polished_andesite")
                else:
                    wb.set(x, 5, z, "minecraft:stone_bricks")
            elif 0.5 <= d < 2.3:
                wb.set(x, 5, z, "minecraft:water[level=0]")

    # Underwater basin glow under the water
    for bx, bz in [(CENTER_X - 1, CENTER_Z), (CENTER_X + 1, CENTER_Z), (CENTER_X, CENTER_Z - 1), (CENTER_X, CENTER_Z + 1)]:
        wb.set(bx, 4, bz, "minecraft:sea_lantern")

    # Slender central fountain column topped by warm lantern (y=5..8)
    wb.set(CENTER_X, 5, CENTER_Z, "minecraft:polished_andesite")
    wb.set(CENTER_X, 6, CENTER_Z, "minecraft:stone_brick_wall")
    wb.set(CENTER_X, 7, CENTER_Z, "minecraft:stone_brick_wall")
    wb.place_lantern(CENTER_X, 8, CENTER_Z, hanging=False)


def _build_npc_pavilion(wb: WorldBuilder) -> None:
    """Build dedicated ~15x11 North NPC pergola/pavilion (x=22..37, z=6..16) with 5 NPC slots."""
    x1, x2 = 22, 37
    z1, z2 = 6, 16

    # Solid pavilion floor at y=4 (with y=3 stone support)
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            wb.set(x, 3, z, "minecraft:stone")
            if x in (x1, x2) or z == z1:
                wb.set(x, 4, z, "minecraft:polished_deepslate")
            elif 11 <= z <= 15:
                # Wide open promenade in front of the NPCs
                wb.set(x, 4, z, "minecraft:oak_planks" if (28 <= x <= 31 or z == 13) else _stone_mix(x, z, 23))
            else:
                wb.set(x, 4, z, "minecraft:polished_andesite" if z == 10 else _stone_mix(x, z, 29))

    # Recessed stone_bricks back wall at z=6 (y=5..8)
    for x in range(x1 + 1, x2):
        wb.set(x, 5, z1, "minecraft:polished_andesite")
        wb.set(x, 6, z1, _stone_mix(x, z1, 31))
        wb.set(x, 7, z1, _stone_mix(x, z1, 37))
        wb.set(x, 8, z1, "minecraft:stone_bricks")

    # Side low dwarf walls along x=22 and x=37 (keeping sides open and airy)
    for x in (x1, x2):
        for z in range(z1 + 1, z2):
            if z not in (11,):
                wb.set(x, 5, z, "minecraft:stone_brick_wall")

    # Corner & bay spruce_log posts (symmetric framing, wide open center entrance at z=16)
    post_xs = (22, 26, 33, 37)
    post_zs = (6, 11, 16)
    for px in post_xs:
        for pz in post_zs:
            # Keep promenade interior z=11 free except at outer side posts x=22, 37
            if pz == 11 and px not in (22, 37):
                continue
            for y in range(5, 10):
                wb.set(px, y, pz, "minecraft:spruce_log[axis=y]")

    # Airy pergola roof beams at y=9 and slats at y=10
    for x in range(x1, x2 + 1):
        for pz in (6, 11, 16):
            wb.set(x, 9, pz, "minecraft:spruce_log[axis=x]")
    for px in post_xs:
        for z in range(z1, z2 + 1):
            wb.set(px, 9, z, "minecraft:spruce_log[axis=z]")

    # Transverse oak_planks rafters & spruce_slab airy slats across pergola
    for x in range(x1, x2 + 1):
        if x % 2 == 0:
            for z in range(z1, z2 + 1):
                if wb.get(x, 9, z) == "minecraft:air":
                    wb.set(x, 9, z, "minecraft:oak_planks")
                wb.set(x, 10, z, "minecraft:spruce_slab[type=bottom,waterlogged=false]")

    # Warm hanging lanterns under pergola beam intersections
    for lx, lz in [(26, 16), (33, 16), (26, 6), (33, 6)]:
        wb.place_lantern(lx, 8, lz, hanging=True)
    for lx, lz in [(22, 11), (37, 11)]:
        wb.set(lx, 8, lz + 1, "minecraft:spruce_fence")
        wb.place_lantern(lx, 7, lz + 1, hanging=True)

    # 5 neatly spaced individual NPC platforms at x = 24, 27, 30, 33, 36, z = 9 (raised 1 block at y=5)
    npc_xs = [24, 27, 30, 33, 36]
    for i, nx in enumerate(npc_xs):
        # Backlight inlay behind each pedestal at z=7
        wb.set(nx, 4, 7, "minecraft:sea_lantern")
        # Raised y=5 pad: calcite back accent at z=8, polished_andesite pad at z=9
        wb.set(nx, 5, 8, "minecraft:calcite")
        wb.set(nx, 5, 9, "minecraft:polished_andesite")
        # Calcite trim inlay on floor in front & around each pad at y=4
        wb.set(nx, 4, 10, "minecraft:calcite")
        if nx - 1 > x1:
            wb.set(nx - 1, 4, 9, "minecraft:calcite")
        if nx + 1 < x2:
            wb.set(nx + 1, 4, 9, "minecraft:calcite")

        wb.add_marker("npc_slot", f"NPC_{i + 1}", (nx, 5, 9), {"facing": "south"})


def _build_afk_pit(wb: WorldBuilder) -> None:
    """Build dedicated 17x17 lowered AFK pit (x=36..52, z=36..52, floor y=1) with NW stairs & railings."""
    # Solid sub-floor at y=0 across pit + retaining perimeter (35..53)
    wb.fill(AFK_MIN_X - 1, 0, AFK_MIN_Z - 1, AFK_MAX_X + 1, 0, AFK_MAX_Z + 1, "minecraft:polished_deepslate")

    # Carve pit interior (y=2..12 -> air) and lay lowered floor at y=1
    wb.fill(AFK_MIN_X, 2, AFK_MIN_Z, AFK_MAX_X, 12, AFK_MAX_Z, "minecraft:air")
    for x in range(AFK_MIN_X, AFK_MAX_X + 1):
        for z in range(AFK_MIN_Z, AFK_MAX_Z + 1):
            on_border = x in (AFK_MIN_X, AFK_MAX_X) or z in (AFK_MIN_Z, AFK_MAX_Z)
            on_inner_frame = x in (AFK_MIN_X + 1, AFK_MAX_X - 1) or z in (AFK_MIN_Z + 1, AFK_MAX_Z - 1)
            if on_border:
                block = "minecraft:moss_block"
            elif on_inner_frame:
                block = "minecraft:polished_andesite"
            else:
                # 2x2 checkered polished_deepslate & stone_bricks
                cx_idx = (x - AFK_MIN_X) // 2
                cz_idx = (z - AFK_MIN_Z) // 2
                block = "minecraft:polished_deepslate" if (cx_idx + cz_idx) % 2 == 0 else "minecraft:stone_bricks"
            wb.set(x, 1, z, block)

    # Flush sea_lantern light inlays so zero mobs can spawn inside the 17x17 pit
    for lx in (37, 44, 51):
        for lz in (37, 44, 51):
            wb.set(lx, 1, lz, "minecraft:sea_lantern")

    # Perimeter retaining walls (y=1..4) and safety railings (y=5) at x=35/53, z=35/53
    # Leave 5-block stair opening on North-West inner edge: z=35, x=38..42
    p_min_x, p_max_x = AFK_MIN_X - 1, AFK_MAX_X + 1
    p_min_z, p_max_z = AFK_MIN_Z - 1, AFK_MAX_Z + 1
    for x in range(p_min_x, p_max_x + 1):
        for z in range(p_min_z, p_max_z + 1):
            is_edge = x in (p_min_x, p_max_x) or z in (p_min_z, p_max_z)
            if not is_edge:
                continue
            # 5-block stair entrance opening along North edge (x=38..42, z=35)
            if z == p_min_z and 38 <= x <= 42:
                wb.set(x, 4, z, "minecraft:polished_andesite")
                wb.set(x, 5, z, "minecraft:air")
                continue

            for y in range(1, 4):
                wb.set(x, y, z, "minecraft:stone_bricks")
            wb.set(x, 4, z, "minecraft:polished_deepslate")

            is_corner = x in (p_min_x, p_max_x) and z in (p_min_z, p_max_z)
            is_gate_post = z == p_min_z and x in (37, 43)
            if is_corner or is_gate_post:
                wb.set(x, 5, z, "minecraft:stone_bricks")
                wb.place_lantern(x, 6, z, hanging=False)
            elif (x + z) % 4 == 0:
                wb.set(x, 5, z, "minecraft:spruce_fence")
            else:
                wb.set(x, 5, z, "minecraft:stone_brick_wall")

    # Wide 5-block descending stone-brick entrance/exit stairs along North-West inner edge
    # Ascends North (dz=-1) from z=38 (y=2) -> z=37 (y=3) -> z=36 (y=4) onto plaza at z=35 (y=4)
    wb.stairs_run(
        x_start=40,
        y_start=2,
        z_start=38,
        dx=0,
        dz=-1,
        steps=3,
        width=5,
        stair_block="minecraft:stone_brick_stairs",
        fill_block="minecraft:stone_bricks",
        base_y=0,
    )

    # Stepped cheek-walls along both sides of the stairs (x=37 and x=43, z=36..38) to prevent side falls
    for sx in (37, 43):
        wb.fill(sx, 1, 36, sx, 4, 36, "minecraft:stone_bricks")
        wb.set(sx, 5, 36, "minecraft:stone_brick_wall")
        wb.fill(sx, 1, 37, sx, 3, 37, "minecraft:stone_bricks")
        wb.set(sx, 4, 37, "minecraft:stone_brick_wall")
        wb.fill(sx, 1, 38, sx, 2, 38, "minecraft:stone_bricks")
        wb.set(sx, 3, 38, "minecraft:stone_brick_wall")

    wb.add_marker("afk_pit_region", "AFK_Pit", (36, 1, 36), {"local_max": [52, 6, 52]})


def _build_paths_and_gates(wb: WorldBuilder) -> None:
    """Build radiating main stone-brick pathways and open South & West survival exit gates."""
    for x in range(SX):
        for z in range(SZ):
            if _in_plaza(x, z) or _in_afk_interior(x, z):
                continue
            if 22 <= x <= 37 and 6 <= z <= 16:
                continue  # NPC pavilion handled separately
            if AFK_MIN_X - 1 <= x <= AFK_MAX_X + 1 and AFK_MIN_Z - 1 <= z <= AFK_MAX_Z + 1:
                continue  # AFK perimeter wall handled separately
            if _is_path_tile(x, z):
                wb.set(x, 3, z, "minecraft:stone")
                is_edge = (
                    (x in (28, 32) and z >= CENTER_Z)
                    or (z in (27, 31) and x <= CENTER_X)
                )
                wb.set(x, 4, z, "minecraft:polished_andesite" if is_edge else _stone_mix(x, z, 41))

    # Ensure smooth plaza-to-AFK stair apron at (38..42, 4, 32..35)
    for x in range(38, 43):
        for z in range(32, 36):
            wb.set(x, 3, z, "minecraft:stone")
            wb.set(x, 4, z, "minecraft:polished_andesite" if x in (38, 42) else "minecraft:stone_bricks")

    # Open South survival exit gate pillars (x=27 & 33, z=51) — wide open center!
    for gx in (27, 33):
        wb.set(gx, 4, 51, "minecraft:polished_deepslate")
        wb.set(gx, 5, 51, "minecraft:spruce_log[axis=y]")
        wb.set(gx, 6, 51, "minecraft:spruce_log[axis=y]")
        wb.set(gx, 7, 51, "minecraft:stone_brick_wall")
        wb.place_lantern(gx, 8, 51, hanging=False)

    # Open West survival exit gate pillars (x=7, z=26 & 32)
    for gz in (26, 32):
        wb.set(7, 4, gz, "minecraft:polished_deepslate")
        wb.set(7, 5, gz, "minecraft:spruce_log[axis=y]")
        wb.set(7, 6, gz, "minecraft:spruce_log[axis=y]")
        wb.set(7, 7, gz, "minecraft:stone_brick_wall")
        wb.place_lantern(7, 8, gz, hanging=False)


def _place_lamp_post(wb: WorldBuilder, x: int, z: int) -> None:
    """Place a warm wooden-and-stone lamp post grounded cleanly at y=4."""
    base_y = 4 if wb.get(x, 4, z) != "minecraft:air" else 3
    if base_y == 3:
        wb.set(x, 4, z, "minecraft:stone_bricks")
    wb.set(x, 5, z, "minecraft:spruce_fence")
    wb.set(x, 6, z, "minecraft:spruce_fence")
    wb.place_lantern(x, 7, z, hanging=False)


def _place_bench(wb: WorldBuilder, x1: int, z1: int, dx: int, dz: int, length: int, facing: str) -> None:
    """Place a cozy oak_stairs bench with spruce_fence end armrests on the y=4 plaza."""
    for i in range(length):
        bx = x1 + dx * i
        bz = z1 + dz * i
        if i == 0 or i == length - 1:
            wb.set(bx, 5, bz, "minecraft:spruce_fence")
        else:
            wb.set(bx, 5, bz, f"minecraft:oak_stairs[facing={facing},half=bottom,shape=straight,waterlogged=false]")


def _build_landscaping_and_details(wb: WorldBuilder) -> None:
    """Add 4 outer corner oak trees, low leaf bushes, flowers, benches, and warm lantern posts."""
    # 4 tasteful small custom oak trees around the outer corners (sightlines kept wide open)
    tree_spots = [
        (8, 4, 8, 101, 5),    # NW corner
        (51, 4, 8, 202, 5),   # NE corner
        (8, 4, 49, 303, 5),   # SW corner
        (55, 4, 53, 404, 5),  # SE corner outside AFK pit
    ]
    for tx, ty, tz, seed, h in tree_spots:
        # Ensure tree trunk sits on dirt/grass at y=3
        wb.set(tx, 3, tz, "minecraft:dirt")
        wb.place_tree(tx, ty, tz, style="oak", seed=seed, height=h)

    # Cozy oak_stairs benches around plaza edges facing inward
    _place_bench(wb, 16, 22, 0, 1, 4, "east")
    _place_bench(wb, 16, 33, 0, 1, 4, "east")
    _place_bench(wb, 44, 22, 0, 1, 4, "west")
    _place_bench(wb, 23, 43, 1, 0, 4, "north")

    # Warm lantern posts along main paths & plaza perimeter
    lamp_coords = [
        (27, 20), (33, 20),   # North path toward NPCs
        (27, 45), (33, 45),   # South path
        (14, 26), (14, 32),   # West path
        (45, 26), (45, 32),   # East plaza overlook
    ]
    for lx, lz in lamp_coords:
        _place_lamp_post(wb, lx, lz)

    # Low leaf bushes (oak_leaves[persistent=true]) & scattered flowers on grounded grass
    rng = random.Random(2026)
    flowers = [
        "minecraft:poppy",
        "minecraft:dandelion",
        "minecraft:cornflower",
        "minecraft:oxeye_daisy",
    ]

    bush_centers = [
        (13, 13), (47, 13), (13, 44), (21, 51), (40, 13),
        (53, 22), (5, 19), (5, 39), (19, 6), (43, 6),
    ]
    for bx, bz in bush_centers:
        for ox, oz in [(0, 0), (1, 0), (0, 1)]:
            px, pz = bx + ox, bz + oz
            if not (1 <= px < SX - 1 and 1 <= pz < SZ - 1):
                continue
            if wb.get(px, 3, pz) == "minecraft:grass_block[snowy=false]" and wb.get(px, 4, pz) == "minecraft:air":
                wb.set(px, 4, pz, "minecraft:oak_leaves[persistent=true]")
                if ox == 0 and oz == 0 and rng.random() < 0.5:
                    wb.set(px, 5, pz, "minecraft:oak_leaves[persistent=true]")

    for x in range(2, SX - 2):
        for z in range(2, SZ - 2):
            if wb.get(x, 3, z) == "minecraft:grass_block[snowy=false]" and wb.get(x, 4, z) == "minecraft:air":
                if rng.random() < 0.055:
                    wb.set(x, 4, z, rng.choice(flowers))


def build() -> WorldBuilder:
    """Build and return the SMP Main Spawn WorldBuilder."""
    wb = WorldBuilder(sx=SX, sy=SY, sz=SZ, name="smp_main_spawn", world_origin=(0, 64, 0))
    _build_foundation(wb)
    _build_plaza_and_fountain(wb)
    _build_npc_pavilion(wb)
    _build_afk_pit(wb)
    _build_paths_and_gates(wb)
    _build_landscaping_and_details(wb)

    # Clear open spawn point looking North toward the fountain and NPC pavilion
    wb.add_marker("spawn_point", "Main_Spawn", (30, 5, 35), {"yaw": 180, "pitch": 0})
    wb.solve_blockstates()
    return wb


if __name__ == "__main__":
    builder = build()
    report = builder.lint_smp_build()
    print(report)
