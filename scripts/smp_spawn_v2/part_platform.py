"""Main Spawn Courtyard & 2-Tier Flowing Fountain builder for Private SMP Spawn v2.

Shared coordinate contract (imported from scripts.smp_spawn_v2.config):
  - Center: (PLAZA_CX=80, PLAZA_CZ=80), PLAZA_Y=64 (walkable floor top; players stand at Y=65).
  - Footprint: chamfered octagon X in [61..99], Z in [61..99] (~39x39), dx+dz <= 29.
  - Solid stone foundation down to Y=59 (Y=59..63).
  - Cardinal openings kept strictly open and flush at Y=64:
      * North (NPC Hall):       X in [70..90], Z <= 61
      * West (AFK Sanctuary):   Z in [77..83], X <= 63
      * South (Arrival/Trail):  X in [77..83], Z >= 97
      * East (Wilderness):      Z in [77..83], X >= 97
  - Main_Spawn marker at (80, 65, 95), facing_yaw=180.0 (North toward fountain & NPC Hall).
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from scripts.smp_spawn_v2.config import (
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    PLAZA_CX,
    PLAZA_CZ,
    PLAZA_HALF,
    PLAZA_OCT,
    PLAZA_Y,
)
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, Marker, SparseWorld

CX = PLAZA_CX
CZ = PLAZA_CZ
FOUNDATION_MIN_Y = 59
CLEAR_TOP_Y = 78
HALF_EXTENT = PLAZA_HALF
OCT_MANHATTAN = PLAZA_OCT

PLATFORM_BBOX = (
    CX - HALF_EXTENT,
    FOUNDATION_MIN_Y,
    CZ - HALF_EXTENT,
    CX + HALF_EXTENT,
    CLEAR_TOP_Y,
    CZ + HALF_EXTENT,
)
ZONE_BBOX = PLATFORM_BBOX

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

# 12 flush warm slatted floor grates (ochre_froglight at Y=63, oak_trapdoor top at Y=64)
_FLOOR_GRATES: Tuple[Tuple[int, int], ...] = (
    # North approach
    (75, 65), (85, 65),
    (75, 71), (85, 71),
    # South approach
    (75, 89), (85, 89),
    (75, 93), (85, 93),
    # West approach
    (69, 75), (69, 85),
    # East approach
    (91, 75), (91, 85),
)

# 8 spruce-fence hanging-lantern lamp posts framing the 4 approaches (kept clear of NPC Hall sightline)
_LAMP_SPECS: Tuple[Tuple[int, int, int, int], ...] = (
    # North (flanking wide NPC Hall opening without crowding facade)
    (70, 66, 1, 0),
    (90, 66, -1, 0),
    # South (Arrival / Wilderness)
    (76, 96, 1, 0),
    (84, 96, -1, 0),
    # East (Wilderness)
    (96, 76, 0, 1),
    (96, 84, 0, -1),
    # West (AFK Sanctuary stairs opening Z=77..83)
    (65, 76, 0, 1),
    (65, 84, 0, -1),
)

# 4 corner pedestal lanterns diagonally beside the raised planters
_PEDESTAL_LANTERNS: Tuple[Tuple[int, int], ...] = (
    (71, 71),
    (89, 71),
    (71, 89),
    (89, 89),
)


def _in_plaza(x: int, z: int) -> bool:
    dx = abs(x - CX)
    dz = abs(z - CZ)
    return dx <= HALF_EXTENT and dz <= HALF_EXTENT and (dx + dz) <= OCT_MANHATTAN


def _is_walkway_opening(x: int, z: int) -> bool:
    """True for perimeter/threshold slots that must remain flush and open."""
    if 70 <= x <= 90 and z <= 61:
        return True  # Full-width North NPC Hall opening
    if 77 <= z <= 83 and x <= 63:
        return True  # Dead-center West AFK Sanctuary opening
    if 77 <= x <= 83 and z >= 97:
        return True  # South arrival / wilderness trail opening
    if 77 <= z <= 83 and x >= 97:
        return True  # East wilderness trail opening
    return False


def _is_on_main_walkway_core(x: int, z: int) -> bool:
    if 78 <= x <= 82 and 61 <= z <= 74:
        return True  # North runner
    if 78 <= x <= 82 and 86 <= z <= 99:
        return True  # South runner
    if 86 <= x <= 99 and 78 <= z <= 82:
        return True  # East runner
    if 61 <= x <= 74 and 78 <= z <= 82:
        return True  # West runner
    return False


def _is_on_walkway_curb(x: int, z: int) -> bool:
    if x in (77, 83) and 61 <= z <= 74:
        return True
    if x in (77, 83) and 86 <= z <= 99:
        return True
    if z in (77, 83) and 86 <= x <= 99:
        return True
    if z in (77, 83) and 61 <= x <= 74:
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
    adx = abs(dx)
    adz = abs(dz)
    dist = math.hypot(dx, dz)
    oct_d = max(adx, adz, (adx + adz) * 0.71)
    n1 = blob_noise_3d_hash(x, PLAZA_Y, z, scale=5.2, seed=painter.seed + 19)
    n2 = blob_noise_3d_hash(x, PLAZA_Y + 3, z, scale=3.3, seed=painter.seed + 53)
    n_moss = blob_noise_3d_hash(x, PLAZA_Y + 7, z, scale=4.1, seed=painter.seed + 91)

    # Outer 1-block coping border
    if _is_plaza_edge(x, z):
        if _is_walkway_opening(x, z) and _is_on_main_walkway_core(x, z):
            return "minecraft:polished_andesite" if n1 > 0.32 else "minecraft:stone_bricks"
        if n_moss > 0.74:
            return "minecraft:mossy_stone_bricks"
        return "minecraft:stone_bricks" if n1 > 0.30 else "minecraft:tuff_bricks"

    # Subtle vertical stripped_spruce_log accents framing the 4 walkway thresholds
    if (
        (z in (62, 97) and x in (76, 84))
        or (x in (63, 97) and z in (76, 84))
    ):
        return "minecraft:stripped_spruce_log[axis=y]"

    # Warm continuous spruce compass diamond corner accents (deliberate geometric ring, zero L-smudges)
    if adx == 8 and adz == 8:
        return "minecraft:chiseled_stone_bricks"
    if 8.1 <= oct_d <= 9.15 and (adx == 0 or adz == 0):
        return "minecraft:stripped_spruce_log[axis=y]"

    # Subtle center-line compass spine stone accents on cardinal runners
    if (dx == 0 and (62 <= z <= 73 or 87 <= z <= 98)) or (dz == 0 and (62 <= x <= 73 or 87 <= x <= 98)):
        return "minecraft:polished_andesite" if n1 > 0.25 else "minecraft:stone_bricks"

    # Guiding cardinal runners (cohesive polished andesite + stone brick clusters)
    if _is_on_main_walkway_core(x, z):
        if n_moss > 0.80:
            return "minecraft:mossy_stone_bricks"
        return painter.pick_gradient(
            _WALKWAY_RAMP,
            0.35 + (n1 - 0.5) * 0.65,
            x,
            PLAZA_Y,
            z,
            blob_scale=4.6,
            jitter=0.22,
        )

    # Tuff brick walkway curbs
    if _is_on_walkway_curb(x, z):
        if n_moss > 0.78:
            return "minecraft:mossy_stone_bricks"
        return "minecraft:tuff_bricks" if n2 < 0.64 else "minecraft:stone_bricks"

    # Subtle diagonal radial compass rays between the fountain and quadrants
    if adx == adz and 6 <= adx <= 12:
        return "minecraft:polished_andesite" if n1 > 0.30 else "minecraft:stone_bricks"

    # Crisp continuous dark_oak/spruce wood border band framing the octagonal fountain ring
    if 8.1 <= oct_d <= 9.15 and dist >= 7.2:
        if adx == adz:
            return "minecraft:chiseled_stone_bricks"
        return "minecraft:tuff_bricks" if n1 < 0.50 else "minecraft:polished_andesite"
    if 9.15 < oct_d <= 10.0 and dist >= 7.2:
        return "minecraft:spruce_planks" if (adx % 2 == 0 or adz % 2 == 0) else "minecraft:stripped_spruce_log[axis=y]"

    # Inner apron right around the fountain basin
    if oct_d < 8.1:
        t = max(0.0, min(1.0, (dist - 3.5) / 5.2))
        if n_moss > 0.76 and dist >= 4.2:
            return "minecraft:mossy_stone_bricks"
        return painter.pick_gradient(
            ("minecraft:polished_andesite", "minecraft:stone_bricks", "minecraft:andesite", "minecraft:stone"),
            t,
            x,
            PLAZA_Y,
            z,
            blob_scale=4.4,
            jitter=0.24,
        )

    # Warm weathered outer plaza stone blend (zero checkerboard)
    t_out = max(0.0, min(1.0, (dist - 9.2) / 11.5))
    if n_moss > 0.79:
        return "minecraft:mossy_stone_bricks"
    if n1 > 0.72 and n2 > 0.56:
        return "minecraft:tuff_bricks"
    return painter.pick_gradient(
        _FLOOR_BASE_RAMP,
        0.22 + t_out * 0.52,
        x,
        PLAZA_Y,
        z,
        blob_scale=5.6,
        jitter=0.28,
    )


def _build_foundation_and_surface(world: SparseWorld, painter: MaterialPainter) -> Set[Tuple[int, int]]:
    plaza_cols: Set[Tuple[int, int]] = set()
    for z in range(CZ - HALF_EXTENT, CZ + HALF_EXTENT + 1):
        for x in range(CX - HALF_EXTENT, CX + HALF_EXTENT + 1):
            if not _in_plaza(x, z):
                continue
            plaza_cols.add((x, z))
            world.set_biome_column(x, z, "minecraft:meadow")

            # Solid stone foundation down to Y=59 (Y=59..63)
            for y in range(FOUNDATION_MIN_Y, PLAZA_Y):
                t = (y - FOUNDATION_MIN_Y) / max(1, PLAZA_Y - FOUNDATION_MIN_Y)
                mat = painter.pick_gradient(
                    _FOUNDATION_RAMP,
                    t,
                    x,
                    y,
                    z,
                    blob_scale=4.6,
                    jitter=0.26,
                )
                world.set(x, y, z, mat)

            # Rich warm flat plaza surface at Y=64
            world.set(x, PLAZA_Y, z, _pick_floor_block(x, z, painter))

            # Generous clear open air above courtyard (Y=65..78)
            for y in range(PLAZA_Y + 1, CLEAR_TOP_Y + 1):
                world.set(x, y, z, AIR)

    # Flush warm spruce threshold inlays near the 4 openings
    for x in (76, 84):
        for z in (63, 96):
            if (x, z) in plaza_cols:
                world.set(x, PLAZA_Y, z, "minecraft:spruce_planks")
    for z in (76, 84):
        for x in (64, 96):
            if (x, z) in plaza_cols:
                world.set(x, PLAZA_Y, z, "minecraft:spruce_planks")

    # 12 flush warm slatted floor grates: ochre_froglight at Y=63 under oak_trapdoor at Y=64
    for gx, gz in _FLOOR_GRATES:
        if (gx, gz) in plaza_cols:
            world.set(gx, PLAZA_Y - 1, gz, "minecraft:ochre_froglight")
            world.set(gx, PLAZA_Y, gz, "minecraft:oak_trapdoor[facing=north,half=top,open=false]")

    return plaza_cols


def _build_fountain(world: SparseWorld, painter: MaterialPainter) -> None:
    """2-tier flowing stone-and-moss fountain centered at (80, 65, 80), max Y=68 (<=69).

    Lower basin water fills 37 octagonal cells (max<=3, abs(dx)+abs(dz)<=4) at Y=65,
    sealed completely by a carved stone rim at Y=65 with coping slabs at Y=66 and
    4 corner lantern bollards at (+/-3, +/-3). Central spout pours cleanly over a
    flared carved stone upper tier directly into the wide pool with zero escape.
    """
    water_offsets: Set[Tuple[int, int]] = set()
    for dz in range(-3, 4):
        for dx in range(-3, 4):
            if max(abs(dx), abs(dz)) <= 3 and (abs(dx) + abs(dz)) <= 4:
                water_offsets.add((dx, dz))

    rim_offsets: Set[Tuple[int, int]] = set()
    bollard_offsets: Set[Tuple[int, int]] = {(-3, -3), (3, -3), (-3, 3), (3, 3)}
    for dz in range(-4, 5):
        for dx in range(-4, 5):
            if (dx, dz) in water_offsets:
                continue
            adx, adz = abs(dx), abs(dz)
            if (adx == 4 and adz <= 1) or (adz == 4 and adx <= 1):
                rim_offsets.add((dx, dz))
            elif (adx == 3 and adz == 2) or (adx == 2 and adz == 3):
                rim_offsets.add((dx, dz))
            elif (dx, dz) in bollard_offsets:
                rim_offsets.add((dx, dz))

    # Subtle outer apron ring flush at Y=64 framing the octagonal rim
    for dz in range(-5, 6):
        for dx in range(-5, 6):
            if (dx, dz) in water_offsets or (dx, dz) in rim_offsets:
                continue
            if any((dx + ox, dz + oz) in rim_offsets for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                n = blob_noise_3d_hash(CX + dx, PLAZA_Y, CZ + dz, scale=3.1, seed=painter.seed + 7)
                world.set(
                    CX + dx,
                    PLAZA_Y,
                    CZ + dz,
                    "minecraft:polished_andesite" if n > 0.42 else "minecraft:tuff_bricks",
                )

    # Basin floor (Y=64): hidden sea_lanterns under crystal water + mossy stone accents
    glow_offsets = {(0, 0), (2, 0), (-2, 0), (0, 2), (0, -2), (2, 2), (-2, 2), (2, -2), (-2, -2)}
    for dx, dz in water_offsets:
        wx, wz = CX + dx, CZ + dz
        if (dx, dz) in glow_offsets:
            world.set(wx, PLAZA_Y, wz, "minecraft:sea_lantern")
        else:
            n = blob_noise_3d_hash(wx, PLAZA_Y, wz, scale=2.7, seed=painter.seed + 31)
            if n < 0.38:
                world.set(wx, PLAZA_Y, wz, "minecraft:mossy_stone_bricks")
            elif n < 0.72:
                world.set(wx, PLAZA_Y, wz, "minecraft:polished_andesite")
            else:
                world.set(wx, PLAZA_Y, wz, "minecraft:tuff_bricks")
        world.set(wx, PLAZA_Y + 1, wz, "minecraft:water[level=0]")

    # Carved basin rim (Y=65) + coping slabs (Y=66) + 4 corner lantern bollards
    for dx, dz in rim_offsets:
        wx, wz = CX + dx, CZ + dz
        is_bollard = (dx, dz) in bollard_offsets
        n = blob_noise_3d_hash(wx, PLAZA_Y + 1, wz, scale=2.5, seed=painter.seed + 43)
        if is_bollard:
            world.set(wx, PLAZA_Y + 1, wz, "minecraft:chiseled_stone_bricks")
            world.set(wx, PLAZA_Y + 2, wz, "minecraft:stone_brick_wall")
            world.set(wx, PLAZA_Y + 3, wz, "minecraft:lantern[hanging=false]")
        else:
            if n < 0.30:
                world.set(wx, PLAZA_Y + 1, wz, "minecraft:mossy_stone_bricks")
            elif n < 0.65:
                world.set(wx, PLAZA_Y + 1, wz, "minecraft:stone_bricks")
            else:
                world.set(wx, PLAZA_Y + 1, wz, "minecraft:polished_andesite")
            world.set(wx, PLAZA_Y + 2, wz, "minecraft:stone_brick_slab[type=bottom]")

    # Central 2-tier carved stone pillar (slim vertical silhouette up to Y=68, clear NPC sightline)
    world.set(CX, PLAZA_Y + 1, CZ, "minecraft:chiseled_stone_bricks")
    world.set(CX, PLAZA_Y + 2, CZ, "minecraft:mossy_stone_bricks")
    # Flared upper stone bowl chalice at Y=66 (upside-down stairs with thick spine inward)
    world.set(CX + 1, PLAZA_Y + 2, CZ, "minecraft:stone_brick_stairs[facing=west,half=top]")
    world.set(CX - 1, PLAZA_Y + 2, CZ, "minecraft:stone_brick_stairs[facing=east,half=top]")
    world.set(CX, PLAZA_Y + 2, CZ + 1, "minecraft:stone_brick_stairs[facing=north,half=top]")
    world.set(CX, PLAZA_Y + 2, CZ - 1, "minecraft:stone_brick_stairs[facing=south,half=top]")

    # Upper pedestal cap (Y=67) & crown water spout (Y=68)
    world.set(CX, PLAZA_Y + 3, CZ, "minecraft:chiseled_stone_bricks")
    world.set(CX, PLAZA_Y + 4, CZ, "minecraft:water[level=0]")

    # Deterministic 2-tier cascading water sheets pouring strictly inside the r=3 basin (ends at +/-2)
    for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        # Top lip overflow from Y=68 spout onto Y=67 falling curtain above flared bowl
        world.set(CX + ox, PLAZA_Y + 4, CZ + oz, "minecraft:water[level=1]")
        world.set(CX + ox, PLAZA_Y + 3, CZ + oz, "minecraft:water[level=8]")
        # Second-tier overflow from flared bowl edge out to +/-2 and straight down into Y=65 basin
        world.set(CX + ox * 2, PLAZA_Y + 3, CZ + oz * 2, "minecraft:water[level=1]")
        world.set(CX + ox * 2, PLAZA_Y + 2, CZ + oz * 2, "minecraft:water[level=8]")


def _build_perimeter_trim(world: SparseWorld, plaza_cols: Set[Tuple[int, int]], painter: MaterialPainter) -> None:
    """Continuous solid low coping on diagonals; connected walls on straight cardinal edge runs."""
    # Octagon corners excluding the 2 North corners kept flush inside the NPC Hall opening (X=70..90, Z<=61)
    octagon_corners = {
        (99, 70), (99, 90),
        (90, 99), (70, 99),
        (61, 90), (61, 70),
    }
    # Solid gate jamb piers framing the South, East, and West openings
    opening_jambs = {
        (76, 99), (84, 99),
        (99, 76), (99, 84),
        (61, 76), (61, 84),
    }

    for x, z in sorted(plaza_cols):
        if not _is_plaza_edge(x, z):
            continue
        if _is_walkway_opening(x, z):
            continue
        if (x, z) in octagon_corners or (x, z) in opening_jambs:
            world.set(x, PLAZA_Y + 1, z, "minecraft:chiseled_stone_bricks")
            world.set(x, PLAZA_Y + 2, z, "minecraft:stone_brick_slab[type=bottom]")
            continue

        adx, adz = abs(x - CX), abs(z - CZ)
        is_diagonal = (adx + adz == OCT_MANHATTAN) and adx < HALF_EXTENT and adz < HALF_EXTENT
        n = blob_noise_3d_hash(x, PLAZA_Y + 1, z, scale=3.8, seed=painter.seed + 77)
        if is_diagonal:
            # Continuous solid low coping (walls do not connect diagonally -> zero spiky gaps)
            if n > 0.72:
                mat = "minecraft:mossy_stone_bricks"
            elif n < 0.62:
                mat = "minecraft:stone_bricks"
            else:
                mat = "minecraft:polished_andesite"
            world.set(x, PLAZA_Y + 1, z, mat)
            world.set(x, PLAZA_Y + 2, z, "minecraft:stone_brick_slab[type=bottom]")
        elif n < 0.30:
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
    """Raised spruce-trapdoor planter box with flowering azalea leaves & wildflowers."""
    soil_set = set(soil_cells.keys())
    for (x, z), (ground_mat, plant_mat) in soil_cells.items():
        world.set(x, PLAZA_Y, z, "minecraft:stripped_spruce_log[axis=y]")
        world.set(x, PLAZA_Y + 1, z, ground_mat)
        if plant_mat == "tall_azalea":
            world.set(x, PLAZA_Y + 2, z, "minecraft:azalea_leaves[persistent=true]")
            world.set(x, PLAZA_Y + 3, z, "minecraft:flowering_azalea_leaves[persistent=true]")
        elif plant_mat:
            world.set(x, PLAZA_Y + 2, z, plant_mat)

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


def _build_planters_and_lights(world: SparseWorld, plaza_cols: Set[Tuple[int, int]]) -> None:
    # 4 lush asymmetric diagonal corner planters (ample clearance from West AFK & North NPC openings)
    nw_planter = {
        (68, 69): ("minecraft:moss_block", "tall_azalea"),
        (69, 69): ("minecraft:grass_block", "minecraft:cornflower"),
        (70, 69): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (68, 70): ("minecraft:moss_block", "minecraft:flowering_azalea_leaves[persistent=true]"),
        (69, 70): ("minecraft:grass_block", "minecraft:dandelion"),
        (70, 70): ("minecraft:moss_block", "minecraft:poppy"),
        (69, 68): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
    }
    ne_planter = {
        (90, 69): ("minecraft:grass_block", "minecraft:poppy"),
        (91, 69): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (92, 69): ("minecraft:moss_block", "tall_azalea"),
        (90, 70): ("minecraft:grass_block", "minecraft:cornflower"),
        (91, 70): ("minecraft:grass_block", "minecraft:dandelion"),
        (92, 70): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (91, 68): ("minecraft:moss_block", "minecraft:flowering_azalea_leaves[persistent=true]"),
    }
    sw_planter = {
        (68, 90): ("minecraft:moss_block", "tall_azalea"),
        (69, 90): ("minecraft:grass_block", "minecraft:dandelion"),
        (70, 90): ("minecraft:grass_block", "minecraft:cornflower"),
        (68, 91): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (69, 91): ("minecraft:grass_block", "minecraft:poppy"),
        (70, 91): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (69, 92): ("minecraft:grass_block", "minecraft:dandelion"),
    }
    se_planter = {
        (90, 90): ("minecraft:grass_block", "minecraft:oxeye_daisy"),
        (91, 90): ("minecraft:moss_block", "minecraft:azalea_leaves[persistent=true]"),
        (92, 90): ("minecraft:moss_block", "tall_azalea"),
        (90, 91): ("minecraft:grass_block", "minecraft:cornflower"),
        (91, 91): ("minecraft:grass_block", "minecraft:dandelion"),
        (92, 91): ("minecraft:grass_block", "minecraft:poppy"),
        (91, 92): ("minecraft:moss_block", "minecraft:flowering_azalea_leaves[persistent=true]"),
    }
    for planter in (nw_planter, ne_planter, sw_planter, se_planter):
        _build_planter_box(world, planter, plaza_cols)

    # 4 corner pedestal lanterns diagonally beside the raised planters
    for px, pz in _PEDESTAL_LANTERNS:
        world.set(px, PLAZA_Y + 1, pz, "minecraft:stone_brick_wall")
        world.set(px, PLAZA_Y + 2, pz, "minecraft:lantern[hanging=false]")

    # 8 spruce-fence hanging-lantern lamp posts framing the 4 approaches
    for lx, lz, adx, adz in _LAMP_SPECS:
        _build_lamp_post(world, lx, lz, adx, adz)


def _build_benches(world: SparseWorld) -> None:
    """Cozy spruce stair benches along East, SE, SW, and West-North perimeter walls."""
    benches: List[Tuple[List[Tuple[int, int]], str]] = [
        ([(98, 72), (98, 73), (98, 74)], "east"),   # East-North facing West
        ([(98, 86), (98, 87), (98, 88)], "east"),   # East-South facing West
        ([(85, 98), (86, 98), (87, 98)], "south"),  # SE facing North
        ([(73, 98), (74, 98)], "south"),            # SW 2-seat facing North
        ([(62, 72), (62, 73), (62, 74)], "west"),   # West-North facing East (clear of AFK opening)
    ]
    for seats, facing in benches:
        for bx, bz in seats:
            world.set(bx, PLAZA_Y, bz, "minecraft:spruce_planks")
            world.set(bx, PLAZA_Y + 1, bz, f"minecraft:spruce_stairs[facing={facing},half=bottom]")

    # Tucked lived-in barrels (with real BlockEntities) & potted oxeye daisies
    barrel_spots = ((98, 75), (72, 98))
    for bx, bz in barrel_spots:
        world.set(bx, PLAZA_Y, bz, "minecraft:stripped_spruce_log[axis=y]")
        world.set(bx, PLAZA_Y + 1, bz, "minecraft:barrel[facing=up]")
        world.set_block_entity(bx, PLAZA_Y + 1, bz, {"id": "minecraft:barrel", "Items": []})

    daisy_spots = ((98, 85), (88, 98))
    for dx, dz in daisy_spots:
        world.set(dx, PLAZA_Y, dz, "minecraft:stripped_spruce_log[axis=y]")
        world.set(dx, PLAZA_Y + 1, dz, "minecraft:spruce_planks")
        world.set(dx, PLAZA_Y + 2, dz, "minecraft:potted_oxeye_daisy")


def _build_welcome_sign(world: SparseWorld) -> None:
    """Place a subtle, non-colliding low welcome plaque tucked neatly beside the SE arrival bench."""
    sx, sz = 86, 94
    world.set(sx, PLAZA_Y, sz, "minecraft:stripped_spruce_log[axis=y]")
    world.set(sx, PLAZA_Y + 1, sz, "minecraft:oak_sign[rotation=8]")
    world.set_block_entity(
        sx,
        PLAZA_Y + 1,
        sz,
        {
            "id": "minecraft:sign",
            "is_waxed": 1,
            "front_text": {
                "color": "black",
                "has_glowing_text": 0,
                "messages": [
                    '"Meadowcrest SMP"',
                    '"N: NPC Hall"',
                    '"W: AFK Sanctuary"',
                    '"E: Brook Bridge"',
                ],
            },
        },
    )


def build_main_platform(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build the warm ~39x39 Private SMP v2 courtyard plaza and 2-tier fountain."""
    plaza_cols = _build_foundation_and_surface(world, painter)
    _build_perimeter_trim(world, plaza_cols, painter)
    _build_benches(world)
    _build_planters_and_lights(world, plaza_cols)
    _build_welcome_sign(world)
    _build_fountain(world, painter)

    # Guarantee Main_Spawn and immediate arrival sightline are clean standing_air
    mx, my, mz = MAIN_SPAWN_POS
    for z in range(mz - 3, mz + 3):
        for x in range(mx - 2, mx + 3):
            for y in range(my, my + 4):
                world.set(x, y, z, AIR)

    # Guarantee West AFK Sanctuary opening (X<=63, Z=77..83) is completely flush & clear
    for z in range(77, 84):
        for x in range(61, 64):
            for y in range(PLAZA_Y + 1, PLAZA_Y + 5):
                world.set(x, y, z, AIR)

    world.add_marker(
        Marker(
            name="Main_Spawn",
            kind="spawn",
            pos=MAIN_SPAWN_POS,
            anchor_mode="standing_air",
            facing_yaw=MAIN_SPAWN_YAW,
            min_clearance_radius=2.0,
            metadata={
                "description": "Main SMP v2 arrival looking North across the 2-tier fountain to the NPC Hall"
            },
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
                "north_npc": [70, PLAZA_Y, 61, 90, PLAZA_Y, 65],
                "west_afk": [61, PLAZA_Y, 77, 63, PLAZA_Y, 83],
                "south_exit": [77, PLAZA_Y, 97, 83, PLAZA_Y, 99],
                "east_exit": [97, PLAZA_Y, 77, 99, PLAZA_Y, 83],
            },
        },
    )

    return {
        "bbox": list(PLATFORM_BBOX),
        "centerpiece_center": [CX, PLAZA_Y + 1, CZ],
        "plaza_lamps": 8,
    }
