"""Main Spawn Platform & Survival Well Centerpiece builder for Private SMP Spawn.

Coordinate contract:
  - Center: (CX=64, CZ=64), PLAZA_Y=64 (walkable floor surface; players stand at Y=65).
  - Footprint: organic chamfered octagon X in [46..82], Z in [46..82] (~37x37).
  - Cardinal walkway connections kept strictly open and flush at Y=64:
      * North (NPC Area):       X in [61..67], Z in [46..58]
      * West (AFK Pit Entrance): X in [46..58], Z in [66..70] (X=49..50 flush for stairs)
      * South (Arrival/Exit):   X in [61..67], Z in [72..82]
      * East (Wilderness Exit): X in [72..82], Z in [61..67]
  - Main_Spawn marker at (64, 65, 76), facing_yaw=180.0 (North toward NPC Area).
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, Marker, SparseWorld

CX = 64
CZ = 64
PLAZA_Y = 64
FOUNDATION_MIN_Y = 60
CLEAR_TOP_Y = 78
HALF_EXTENT = 18
OCT_MANHATTAN = 27

PLATFORM_BBOX = (CX - HALF_EXTENT, FOUNDATION_MIN_Y, CZ - HALF_EXTENT, CX + HALF_EXTENT, CLEAR_TOP_Y, CZ + HALF_EXTENT)
ZONE_BBOX = (CX - HALF_EXTENT, FOUNDATION_MIN_Y, CZ - HALF_EXTENT, CX + HALF_EXTENT, CLEAR_TOP_Y, CZ + HALF_EXTENT)

_FLOOR_BASE_RAMP = (
    "minecraft:stone",
    "minecraft:andesite",
    "minecraft:stone_bricks",
    "minecraft:andesite",
    "minecraft:polished_andesite",
)
_WALKWAY_RAMP = (
    "minecraft:andesite",
    "minecraft:stone_bricks",
    "minecraft:polished_andesite",
    "minecraft:polished_andesite",
    "minecraft:stone_bricks",
)
_FOUNDATION_RAMP = (
    "minecraft:cobbled_deepslate",
    "minecraft:deepslate_bricks",
    "minecraft:cobblestone",
    "minecraft:andesite",
    "minecraft:stone_bricks",
)


def _in_plaza(x: int, z: int) -> bool:
    dx = abs(x - CX)
    dz = abs(z - CZ)
    return dx <= HALF_EXTENT and dz <= HALF_EXTENT and (dx + dz) <= OCT_MANHATTAN


def _is_walkway_opening(x: int, z: int) -> bool:
    """True for perimeter slots that must stay open for cardinal stairs/exits."""
    if 54 <= x <= 74 and z <= 47:
        return True  # Full-width North NPC Area opening
    if 60 <= x <= 68 and z >= 81:
        return True  # South (Arrival / Wilderness)
    if 60 <= z <= 68 and x >= 81:
        return True  # East (Wilderness)
    if 65 <= z <= 71 and x <= 50:
        return True  # West (AFK Pit stairs start at X=50 descending west)
    return False


def _is_on_main_walkway_core(x: int, z: int) -> bool:
    if 63 <= x <= 65 and 46 <= z <= 58:
        return True  # North runner
    if 63 <= x <= 65 and 72 <= z <= 82:
        return True  # South runner
    if 72 <= x <= 82 and 63 <= z <= 65:
        return True  # East runner
    if 46 <= x <= 58 and 67 <= z <= 69:
        return True  # West AFK runner
    return False


def _is_on_walkway_curb(x: int, z: int) -> bool:
    if x in (62, 66) and 46 <= z <= 58:
        return True
    if x in (62, 66) and 72 <= z <= 82:
        return True
    if z in (62, 66) and 72 <= x <= 82:
        return True
    if z in (66, 70) and 46 <= x <= 58:
        return True
    return False


def _is_plaza_edge(x: int, z: int) -> bool:
    if not _in_plaza(x, z):
        return False
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if not _in_plaza(x + dx, z + dz):
            return True
    return False


def _pick_floor_block(x: int, z: int, painter: MaterialPainter) -> str:
    dx = x - CX
    dz = z - CZ
    dist = math.hypot(dx, dz)
    oct_d = max(abs(dx), abs(dz), (abs(dx) + abs(dz)) * 0.71)
    n1 = blob_noise_3d_hash(x, PLAZA_Y, z, scale=5.4, seed=painter.seed + 19)
    n2 = blob_noise_3d_hash(x, PLAZA_Y + 3, z, scale=3.1, seed=painter.seed + 53)

    # Outer 1-block coping border
    if _is_plaza_edge(x, z):
        if _is_walkway_opening(x, z) and _is_on_main_walkway_core(x, z):
            return "minecraft:polished_andesite" if n1 > 0.35 else "minecraft:stone_bricks"
        return "minecraft:stone_bricks" if n1 > 0.3 else "minecraft:tuff_bricks"

    # Subtle threshold timber bands flanking the four walkway entries
    if (
        (z in (48, 80) and 61 <= x <= 67 and x in (61, 67))
        or (x == 80 and z in (61, 67))
        or (x == 51 and z in (65, 71))
    ):
        return "minecraft:stripped_spruce_log[axis=y]"

    # Guiding cardinal runners (cohesive polished andesite + stone brick clusters)
    if _is_on_main_walkway_core(x, z):
        return painter.pick_gradient(
            _WALKWAY_RAMP,
            0.35 + (n1 - 0.5) * 0.65,
            x,
            PLAZA_Y,
            z,
            blob_scale=4.8,
            jitter=0.25,
        )

    if _is_on_walkway_curb(x, z):
        return "minecraft:tuff_bricks" if n2 < 0.62 else "minecraft:stone_bricks"

    # Subtle octagonal courtyard ring framing the well centerpiece
    if 7.6 <= oct_d <= 8.55 and dist >= 7.0:
        return "minecraft:tuff_bricks" if n1 < 0.55 else "minecraft:polished_andesite"

    # Subtle inner courtyard apron
    if oct_d < 7.6:
        t = max(0.0, min(1.0, (dist - 2.5) / 6.0))
        return painter.pick_gradient(
            ("minecraft:polished_andesite", "minecraft:stone_bricks", "minecraft:andesite", "minecraft:stone"),
            t,
            x,
            PLAZA_Y,
            z,
            blob_scale=4.5,
            jitter=0.26,
        )

    # Outer plaza stone blend with soft organic weathering (zero checkerboard)
    t_out = max(0.0, min(1.0, (dist - 8.5) / 11.0))
    if n1 > 0.72 and n2 > 0.58 and not _is_on_main_walkway_core(x, z):
        return "minecraft:tuff_bricks"
    return painter.pick_gradient(
        _FLOOR_BASE_RAMP,
        0.2 + t_out * 0.55,
        x,
        PLAZA_Y,
        z,
        blob_scale=5.8,
        jitter=0.30,
    )


def _build_foundation_and_surface(world: SparseWorld, painter: MaterialPainter) -> Set[Tuple[int, int]]:
    plaza_cols: Set[Tuple[int, int]] = set()
    for z in range(CZ - HALF_EXTENT, CZ + HALF_EXTENT + 1):
        for x in range(CX - HALF_EXTENT, CX + HALF_EXTENT + 1):
            if not _in_plaza(x, z):
                continue
            plaza_cols.add((x, z))
            world.set_biome_column(x, z, "minecraft:meadow")

            # Grounded 4-block stone foundation (Y=60..63)
            for y in range(FOUNDATION_MIN_Y, PLAZA_Y):
                t = (y - FOUNDATION_MIN_Y) / max(1, PLAZA_Y - FOUNDATION_MIN_Y)
                mat = painter.pick_gradient(
                    _FOUNDATION_RAMP,
                    t,
                    x,
                    y,
                    z,
                    blob_scale=4.6,
                    jitter=0.28,
                )
                world.set(x, y, z, mat)

            # Flat comfortable plaza surface (Y=64)
            world.set(x, PLAZA_Y, z, _pick_floor_block(x, z, painter))

            # Clear generous open air above platform (Y=65..78)
            for y in range(PLAZA_Y + 1, CLEAR_TOP_Y + 1):
                world.set(x, y, z, AIR)

    # Flush warm entrance threshold spruce inlays near the 4 walkways
    for z in (49, 79):
        for x in (61, 67):
            world.set(x, PLAZA_Y, z, "minecraft:spruce_planks")
    for x in (79,):
        for z in (61, 67):
            world.set(x, PLAZA_Y, z, "minecraft:spruce_planks")

    # Solid flush cool-white sea_lantern courtyard lights (no yellow clash, no recessed pothole shadows!)
    glow_tiles = (
        (60, 54), (68, 54),
        (60, 77), (68, 77),
        (55, 65), (55, 71),
        (74, 60), (74, 68),
        (58, 58), (70, 58), (58, 70), (70, 70),
    )
    for gx, gz in glow_tiles:
        if (gx, gz) in plaza_cols:
            world.set(gx, PLAZA_Y, gz, "minecraft:sea_lantern")

    return plaza_cols


def _build_centerpiece_well(world: SparseWorld, painter: MaterialPainter) -> None:
    """Octagonal carved stone wishing well/fountain with glowing water & compact pitched canopy."""
    # Water cells at Y=65 (13-cell rounded cross inside solid stone rim -> 100% watertight)
    water_offsets: Set[Tuple[int, int]] = set()
    for dz in range(-2, 3):
        for dx in range(-2, 3):
            if abs(dx) + abs(dz) <= 3:
                water_offsets.add((dx, dz))

    # Solid basin rim at Y=65 (cardinal walls + 4 corner post plinths)
    rim_offsets: Set[Tuple[int, int]] = set()
    for dz in range(-3, 4):
        for dx in range(-3, 4):
            if (dx, dz) in water_offsets:
                continue
            if abs(dx) == 3 and abs(dz) <= 1:
                rim_offsets.add((dx, dz))
            elif abs(dz) == 3 and abs(dx) <= 1:
                rim_offsets.add((dx, dz))
            elif abs(dx) == 2 and abs(dz) == 2:
                rim_offsets.add((dx, dz))

    # Subtle outer apron ring at Y=64 framing the octagonal basin
    for dz in range(-4, 5):
        for dx in range(-4, 5):
            if max(abs(dx), abs(dz)) == 4 and abs(dx) + abs(dz) <= 5:
                n = blob_noise_3d_hash(CX + dx, PLAZA_Y, CZ + dz, scale=3.0, seed=painter.seed + 5)
                world.set(CX + dx, PLAZA_Y, CZ + dz, "minecraft:polished_andesite" if n > 0.45 else "minecraft:tuff_bricks")

    # Basin floor (Y=64): hidden sea_lanterns under water for soft aquatic glow
    glow_offsets = {(0, 0), (2, 0), (-2, 0), (0, 2), (0, -2)}
    for dx, dz in water_offsets:
        wx, wz = CX + dx, CZ + dz
        if (dx, dz) in glow_offsets:
            world.set(wx, PLAZA_Y, wz, "minecraft:sea_lantern")
        else:
            n = blob_noise_3d_hash(wx, PLAZA_Y, wz, scale=2.8, seed=painter.seed + 31)
            if n < 0.35:
                world.set(wx, PLAZA_Y, wz, "minecraft:mossy_stone_bricks")
            elif n < 0.7:
                world.set(wx, PLAZA_Y, wz, "minecraft:polished_andesite")
            else:
                world.set(wx, PLAZA_Y, wz, "minecraft:tuff_bricks")

        # Shallow water layer at Y=65
        world.set(wx, PLAZA_Y + 1, wz, "minecraft:water")

    # Rim stones (Y=65) + coping slabs (Y=66)
    for dx, dz in rim_offsets:
        wx, wz = CX + dx, CZ + dz
        is_post_corner = abs(dx) == 2 and abs(dz) == 2
        n = blob_noise_3d_hash(wx, PLAZA_Y + 1, wz, scale=2.6, seed=painter.seed + 43)
        if is_post_corner:
            world.set(wx, PLAZA_Y + 1, wz, "minecraft:chiseled_stone_bricks")
        elif n < 0.28:
            world.set(wx, PLAZA_Y + 1, wz, "minecraft:mossy_stone_bricks")
        elif n < 0.62:
            world.set(wx, PLAZA_Y + 1, wz, "minecraft:stone_bricks")
        else:
            world.set(wx, PLAZA_Y + 1, wz, "minecraft:polished_andesite")

        # Coping slab on cardinal rim; low glowing lantern bollard on diagonal corners (open sightline!)
        if is_post_corner:
            world.set(wx, PLAZA_Y + 2, wz, "minecraft:stone_brick_wall")
            world.set(wx, PLAZA_Y + 3, wz, "minecraft:lantern[hanging=false]")
        else:
            world.set(wx, PLAZA_Y + 2, wz, "minecraft:stone_brick_slab[type=bottom]")

    # Sleek open-air central stone fountain finial (max height Y=68 — keeps sightline into NPC Pavilion 100% open!)
    world.set(CX, PLAZA_Y, CZ, "minecraft:sea_lantern")
    world.set(CX, PLAZA_Y + 1, CZ, "minecraft:chiseled_stone_bricks")
    world.set(CX, PLAZA_Y + 2, CZ, "minecraft:stone_brick_wall")
    world.set(CX, PLAZA_Y + 3, CZ, "minecraft:stone_brick_wall")
    world.set(CX, PLAZA_Y + 4, CZ, "minecraft:lantern[hanging=false]")


def _build_perimeter_trim(world: SparseWorld, plaza_cols: Set[Tuple[int, int]], painter: MaterialPainter) -> None:
    """Clean low stone edge coping: continuous slabs on diagonal chamfers, connected walls on straight runs."""
    octagon_corners = {
        (55, 46), (73, 46),
        (82, 55), (82, 73),
        (73, 82), (55, 82),
        (46, 73), (46, 55),
    }
    for x, z in sorted(plaza_cols):
        if not _is_plaza_edge(x, z):
            continue
        if _is_walkway_opening(x, z):
            continue
        if (x, z) in octagon_corners:
            world.set(x, PLAZA_Y + 1, z, "minecraft:chiseled_stone_bricks")
            world.set(x, PLAZA_Y + 2, z, "minecraft:stone_brick_slab[type=bottom]")
            continue
        is_diagonal = (abs(x - CX) + abs(z - CZ) == OCT_MANHATTAN) and abs(x - CX) < HALF_EXTENT and abs(z - CZ) < HALF_EXTENT
        n = blob_noise_3d_hash(x, PLAZA_Y + 1, z, scale=3.8, seed=painter.seed + 77)
        if is_diagonal:
            # Continuous solid low stone coping (walls never connect diagonally -> zero spiky gaps!)
            world.set(x, PLAZA_Y + 1, z, "minecraft:stone_bricks" if n < 0.65 else "minecraft:polished_andesite")
            world.set(x, PLAZA_Y + 2, z, "minecraft:stone_brick_slab[type=bottom]")
        elif n < 0.28:
            world.set(x, PLAZA_Y + 1, z, "minecraft:andesite_wall")
        else:
            world.set(x, PLAZA_Y + 1, z, "minecraft:stone_brick_wall")


def _build_lamp_post(world: SparseWorld, x: int, z: int, arm_dx: int, arm_dz: int) -> None:
    """Warm spruce-fence lamp post on stone_brick_wall plinth with hanging lantern."""
    world.set(x, PLAZA_Y + 1, z, "minecraft:stone_brick_wall")
    for dy in (2, 3, 4, 5):
        world.set(x, PLAZA_Y + dy, z, "minecraft:spruce_fence")
    ax, az = x + arm_dx, z + arm_dz
    world.set(ax, PLAZA_Y + 5, az, "minecraft:spruce_fence")
    world.set(ax, PLAZA_Y + 4, az, "minecraft:lantern[hanging=true]")


def _build_planter_box(
    world: SparseWorld,
    soil_cells: Dict[Tuple[int, int], Tuple[str, str]],
    plaza_cols: Set[Tuple[int, int]],
) -> None:
    """Small raised timber planter box bordered by upright spruce_trapdoors.

    soil_cells maps (x, z) -> (ground_block, plant_block_or_empty).
    """
    soil_set = set(soil_cells.keys())
    for (x, z), (ground_mat, plant_mat) in soil_cells.items():
        # Sub-inlay on plaza floor so nothing visually bleeds underneath
        world.set(x, PLAZA_Y, z, "minecraft:stripped_spruce_log[axis=y]")
        world.set(x, PLAZA_Y + 1, z, ground_mat)
        if plant_mat:
            if plant_mat == "tall_azalea":
                world.set(x, PLAZA_Y + 2, z, "minecraft:azalea_leaves[persistent=true]")
                world.set(x, PLAZA_Y + 3, z, "minecraft:flowering_azalea_leaves[persistent=true]")
            else:
                world.set(x, PLAZA_Y + 2, z, plant_mat)

    # Surround exposed cardinal edges with spruce trapdoors (open upright)
    dirs = (
        (0, -1, "north"),
        (0, 1, "south"),
        (-1, 0, "west"),
        (1, 0, "east"),
    )
    for x, z in soil_set:
        for dx, dz, facing in dirs:
            nx, nz = x + dx, z + dz
            if (nx, nz) in soil_set or (nx, nz) not in plaza_cols:
                continue
            if world.get(nx, PLAZA_Y + 1, nz) == AIR:
                world.set(nx, PLAZA_Y + 1, nz, f"minecraft:spruce_trapdoor[facing={facing},half=bottom,open=true]")


def _build_benches(world: SparseWorld) -> None:
    """Tasteful recessed timber benches tucked strictly against E/S/W perimeter walls (North open for NPC stairs)."""
    benches: List[Tuple[List[Tuple[int, int]], str]] = [
        ([(81, 56), (81, 57), (81, 58)], "east"),   # East-North facing West
        ([(69, 81), (70, 81), (71, 81)], "south"),  # SE facing North
        ([(57, 81), (58, 81)], "south"),            # SW (shorter 2-seat for asymmetry)
        ([(47, 57), (47, 58), (47, 59)], "west"),   # West-North facing East (clear of AFK stairs)
    ]
    for seats, facing in benches:
        for bx, bz in seats:
            world.set(bx, PLAZA_Y, bz, "minecraft:spruce_planks")
            world.set(bx, PLAZA_Y + 1, bz, f"minecraft:spruce_stairs[facing={facing},half=bottom]")

    # Small lived-in bench companions (potted flowers & barrels with real BlockEntities)
    world.set(81, PLAZA_Y, 59, "minecraft:spruce_planks")
    world.set(81, PLAZA_Y + 1, 59, "minecraft:spruce_slab[type=bottom]")

    world.set(72, PLAZA_Y, 81, "minecraft:stripped_spruce_log[axis=y]")
    world.set(72, PLAZA_Y + 1, 81, "minecraft:spruce_planks")
    world.set(72, PLAZA_Y + 2, 81, "minecraft:potted_oxeye_daisy")

    world.set(47, PLAZA_Y, 56, "minecraft:spruce_planks")
    world.set(47, PLAZA_Y + 1, 56, "minecraft:barrel[facing=up]")
    world.set_block_entity(47, PLAZA_Y + 1, 56, {"id": "minecraft:barrel", "Items": []})


def _build_planters_and_lights(world: SparseWorld, plaza_cols: Set[Tuple[int, int]]) -> None:
    # 1. Four asymmetric diagonal perimeter planter boxes
    nw_planter = {
        (52, 52): ("minecraft:moss_block", "tall_azalea"),
        (53, 52): ("minecraft:grass_block", "minecraft:cornflower"),
        (54, 52): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (52, 53): ("minecraft:moss_block", "minecraft:flowering_azalea_leaves[persistent=true]"),
        (53, 53): ("minecraft:grass_block", "minecraft:dandelion"),
        (54, 53): ("minecraft:moss_block", "minecraft:poppy"),
        (52, 54): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
    }
    ne_planter = {
        (74, 51): ("minecraft:grass_block", "minecraft:poppy"),
        (75, 51): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (74, 52): ("minecraft:grass_block", "minecraft:dandelion"),
        (75, 52): ("minecraft:moss_block", "tall_azalea"),
        (74, 53): ("minecraft:grass_block", "minecraft:cornflower"),
        (75, 53): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (75, 54): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
    }
    # SW planter kept safely south of West AFK walkway (Z in [66..70])
    sw_planter = {
        (51, 74): ("minecraft:moss_block", "tall_azalea"),
        (52, 74): ("minecraft:grass_block", "minecraft:dandelion"),
        (53, 74): ("minecraft:grass_block", "minecraft:cornflower"),
        (51, 75): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (52, 75): ("minecraft:grass_block", "minecraft:poppy"),
        (53, 75): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (52, 76): ("minecraft:grass_block", "minecraft:dandelion"),
    }
    se_planter = {
        (75, 74): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (76, 74): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (74, 75): ("minecraft:grass_block", "minecraft:cornflower"),
        (75, 75): ("minecraft:grass_block", "minecraft:dandelion"),
        (76, 75): ("minecraft:moss_block", "tall_azalea"),
        (75, 76): ("minecraft:grass_block", "minecraft:poppy"),
        (76, 76): ("minecraft:moss_block", "minecraft:flowering_azalea_leaves[persistent=true]"),
    }
    for planter in (nw_planter, ne_planter, sw_planter, se_planter):
        _build_planter_box(world, planter, plaza_cols)

    # 2. Corner pedestal lanterns right beside planters (mob-proof inner ring lighting)
    for px, pz in ((55, 54), (73, 55), (55, 74), (73, 73)):
        world.set(px, PLAZA_Y + 1, pz, "minecraft:stone_brick_wall")
        world.set(px, PLAZA_Y + 2, pz, "minecraft:lantern[hanging=false]")

    # 3. Eight spruce-fence hanging-lantern lamp posts framing the plaza (North lamps stepped clear of NPC steps)
    lamp_specs = (
        # North (flanking wide approach without crowding NPC Pavilion facade)
        (55, 50, 1, 0),
        (73, 50, -1, 0),
        # South (Arrival / Wilderness)
        (60, 80, 1, 0),
        (68, 80, -1, 0),
        # East (Wilderness)
        (80, 60, 0, 1),
        (80, 68, 0, -1),
        # West (AFK Pit Entrance — flanks Z in [66..70])
        (51, 65, 0, 1),
        (51, 71, 0, -1),
    )
    for lx, lz, adx, adz in lamp_specs:
        _build_lamp_post(world, lx, lz, adx, adz)


def _build_arrival_props(world: SparseWorld) -> None:
    """Keep the Main_Spawn arrival corridor completely clean and unobstructed."""
    return


def build_main_platform(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build the clean, welcoming Private SMP Main Spawn Platform & centerpiece well."""
    plaza_cols = _build_foundation_and_surface(world, painter)
    _build_perimeter_trim(world, plaza_cols, painter)
    _build_benches(world)
    _build_planters_and_lights(world, plaza_cols)
    _build_arrival_props(world)
    _build_centerpiece_well(world, painter)

    # Guarantee Main_Spawn and immediate arrival strip are clean standing_air
    for z in range(73, 79):
        for x in range(62, 67):
            world.set(x, PLAZA_Y + 1, z, AIR)
            world.set(x, PLAZA_Y + 2, z, AIR)

    # Guarantee West AFK Pit stairs transition (X=49..50, Z in [66..70]) is flush & clear
    for z in range(66, 71):
        for x in range(46, 51):
            for y in range(PLAZA_Y + 1, PLAZA_Y + 5):
                world.set(x, y, z, AIR)

    world.add_marker(
        Marker(
            name="Main_Spawn",
            kind="spawn",
            pos=(64, 65, 76),
            anchor_mode="standing_air",
            facing_yaw=180.0,
            min_clearance_radius=1.5,
            metadata={"description": "Main SMP arrival looking North across the central stone fountain to the NPC Area"},
        )
    )
    world.add_zone(
        "Main_Spawn_Platform",
        "spawn",
        ZONE_BBOX,
        metadata={
            "plaza_y": PLAZA_Y,
            "center": [CX, PLAZA_Y, CZ],
            "centerpiece_center": [CX, PLAZA_Y + 1, CZ],
            "connections": {
                "north_npc": [55, PLAZA_Y, 46, 73, PLAZA_Y, 58],
                "west_afk": [49, PLAZA_Y, 66, 58, PLAZA_Y, 70],
                "south_exit": [61, PLAZA_Y, 72, 67, PLAZA_Y, 82],
                "east_exit": [72, PLAZA_Y, 61, 82, PLAZA_Y, 67],
            },
        },
    )

    return {
        "bbox": list(PLATFORM_BBOX),
        "centerpiece_center": [CX, PLAZA_Y + 1, CZ],
        "plaza_lamps": 8,
    }
