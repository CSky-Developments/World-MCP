"""Central Highland Citadel Hill (31x31, R<=15.5, Y=64->71) for Highland Caldera KOTH Arena.

Builds:
  1. Smooth sculpted organic central mound (grass_block + soft moss_block slopes, solid
     foundation down to Y=58, mossy rock outcrops tucked against the staircase wing walls,
     upper retaining collar, and embedded flush in the 4 grass mound wedges with fern and
     short_grass tufts — zero scattered floating stone slabs).
  2. Flat 13x13 chamfered royal citadel capture platform at Y=71 (X=90..102, Z=90..102):
     - polished_deepslate combat field
     - alternating red_terracotta + weathered_cut_copper outer capture border ring (max(|dx|,|dz|)==5)
     - chiseled_stone_bricks + yellow_concrete / yellow_terracotta flush compass cross at (96, 71, 96)
     - 4 flush ochre_froglight[axis=y] corner lights at (+-3, +-3) framed by weathered_cut_copper
       corner brackets at (+-4, +-3) and (+-3, +-4)
     - 4 sleek waist/chest-high corner battle braziers at (+-7, +-7) outside the capture box
     - KOTH_CAPTURE_BOUNDS (X=90..102, Y=72..76, Z=90..102) strictly 100% open air
  3. 4 balanced 5-wide sprintable cardinal approaches (Y=64->71, 2-deep mid-hill landing at Y=68):
     - North & South (X=94..98, Z=79..90 / Z=102..113): monumental carved stone_brick_stairs
       + polished_andesite landings flanked by stepped mossy stone wing walls & foot lantern bollards
     - East & West (Z=94..98, X=79..90 / X=102..113): wide highland battle ramps blending
       cobblestone/mossy_cobblestone/andesite stairs with coarse_dirt/dirt_path landings,
       framed by solid mossy shoulder boulders & matching foot lantern bollards
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import Marker, SparseWorld

from showcases.koth_arena.config import (
    HILL_RADIUS,
    KOTH_CAPTURE_BOUNDS,
    KOTH_CAPTURE_CENTER,
    KOTH_CAPTURE_HALF,
    KOTH_CX,
    KOTH_CZ,
    KOTH_FLOOR_Y,
    KOTH_HILL_TOP_Y,
)

FOUNDATION_Y = 58
PLATFORM_CHAMFER_SUM = 10  # |dx| + |dz| <= 10 trims (6,6), (6,5), (5,6) on each corner
APPROACH_MAX_D = 17        # Z/X = 79 and 113 (floor apron transition into hill at d=15)
APPROACH_HALF_W = 2        # 5-wide sprintable corridor (perp in -2..+2)
CLEAR_TOP_Y = 80

# Exact height & step profile from d=17 (arena floor Y=64) to d=6 (platform edge Y=71):
#   full block Y=64 has top surface at 65.0; bottom stair at Y=65 steps 65.0 -> 66.0;
#   7 risers (Y=65..71) reach full platform block Y=71 (top surface 72.0, player feet Y=72).
# Format: d -> (block_y, kind) where kind in {"apron", "stair", "landing"}
_APPROACH_PROFILE: Dict[int, Tuple[int, str]] = {
    17: (64, "apron"),
    16: (64, "apron"),
    15: (65, "stair"),
    14: (66, "stair"),
    13: (67, "stair"),
    12: (68, "stair"),
    11: (68, "landing"),
    10: (68, "landing"),
    9: (69, "stair"),
    8: (70, "stair"),
    7: (71, "stair"),
}

# North/South stepped stone wing wall height profile at |perp| == 3:
# d -> (solid_top_y, cap_kind) where cap_kind in {"none", "slab", "bollard", "sconce"}
_NS_WING_PROFILE: Dict[int, Tuple[int, str]] = {
    17: (64, "bollard"),
    16: (65, "slab"),
    15: (66, "slab"),
    14: (67, "slab"),
    13: (68, "none"),
    12: (69, "slab"),
    11: (69, "sconce"),
    10: (69, "slab"),
    9: (70, "none"),
    8: (71, "none"),
    7: (71, "slab"),
}

# East/West sculpted mossy shoulder boulder extra rise profile at |perp| == 3:
# d -> (solid_top_y, cap_kind) where cap_kind in {"none", "bollard", "sconce"}
_EW_SHOULDER_PROFILE: Dict[int, Tuple[int, str]] = {
    17: (64, "bollard"),
    16: (65, "none"),
    15: (66, "none"),
    14: (67, "none"),
    13: (68, "none"),
    12: (69, "none"),
    11: (69, "sconce"),
    10: (69, "none"),
    9: (70, "none"),
    8: (71, "none"),
    7: (71, "none"),
}


def _in_platform(dx: int, dz: int) -> bool:
    return (
        abs(dx) <= KOTH_CAPTURE_HALF
        and abs(dz) <= KOTH_CAPTURE_HALF
        and (abs(dx) + abs(dz)) <= PLATFORM_CHAMFER_SUM
    )


def _fill_solid_core(world: SparseWorld, x: int, z: int, y_top: int, stone_cap: bool = False) -> None:
    """Fill a guaranteed gap-free foundation column from FOUNDATION_Y up to y_top (inclusive)."""
    if y_top < FOUNDATION_Y:
        return
    if stone_cap:
        world.set_column(x, z, FOUNDATION_Y, y_top, "minecraft:stone")
    else:
        if y_top - 3 >= FOUNDATION_Y:
            world.set_column(x, z, FOUNDATION_Y, y_top - 3, "minecraft:stone")
        dirt_lo = max(FOUNDATION_Y, y_top - 2)
        if y_top - 1 >= dirt_lo:
            world.set_column(x, z, dirt_lo, y_top - 1, "minecraft:dirt")


def _mound_height(dx: int, dz: int) -> int:
    """Symmetric rounded highland bell-curve slope from Y=70 collar to Y=64 at R=15.5."""
    r = math.hypot(dx, dz)
    if r >= HILL_RADIUS:
        return KOTH_FLOOR_Y
    t = max(0.0, min(1.0, (r - 6.8) / (HILL_RADIUS - 6.8)))
    # Smooth Hermite S-curve for rounded lush crown and gentle meadow toe
    smooth = 1.0 - (t * t * (3.0 - 2.0 * t))
    # Subtle 4-fold symmetric organic contour (strictly fair across all 4 quadrants)
    theta = math.atan2(abs(dz), abs(dx))
    wave = 0.03 * math.cos(4.0 * theta) * math.sin(math.pi * t)
    h = KOTH_FLOOR_Y + (KOTH_HILL_TOP_Y - 1 - KOTH_FLOOR_Y) * max(0.0, min(1.0, smooth + wave))
    return max(KOTH_FLOOR_Y, min(KOTH_HILL_TOP_Y - 1, int(round(h))))


def _flank_turf_block(x: int, y: int, z: int, seed: int) -> str:
    """Smooth coherent lush grass_block + soft moss_block patches (zero gray stone scatter!)."""
    n = blob_noise_3d_hash(x, y, z, scale=4.8, seed=seed + 211)
    if n > 0.62:
        return "minecraft:moss_block"
    return "minecraft:grass_block"


def _mossy_masonry_block(x: int, y: int, z: int, y_base: int, y_top: int, seed: int) -> str:
    """Cohesive carved stone wing-wall masonry with mossy damp base."""
    span = max(1, y_top - y_base)
    frac = (y - y_base) / span
    n = blob_noise_3d_hash(x, y, z, scale=3.6, seed=seed + 307)
    if frac < 0.35:
        if n < 0.52:
            return "minecraft:mossy_stone_bricks"
        return "minecraft:deepslate_bricks" if n > 0.80 else "minecraft:stone_bricks"
    if frac < 0.72:
        if n < 0.28:
            return "minecraft:mossy_stone_bricks"
        if n < 0.44:
            return "minecraft:cracked_stone_bricks"
        return "minecraft:stone_bricks"
    return "minecraft:stone_bricks" if n < 0.78 else "minecraft:mossy_stone_bricks"


def _boulder_block(x: int, y: int, z: int, y_base: int, y_top: int, seed: int) -> str:
    """Natural weathered mossy highland boulder palette (solid full blocks only)."""
    span = max(1, y_top - y_base)
    frac = (y - y_base) / span
    n = blob_noise_3d_hash(x, y, z, scale=3.2, seed=seed + 419)
    if frac < 0.45:
        if n < 0.48:
            return "minecraft:mossy_cobblestone"
        if n < 0.72:
            return "minecraft:cobblestone"
        return "minecraft:tuff"
    if n < 0.26:
        return "minecraft:mossy_cobblestone"
    if n < 0.62:
        return "minecraft:andesite"
    return "minecraft:cobblestone"


def _platform_floor_block(dx: int, dz: int) -> str:
    """High-contrast royal 13x13 chamfered citadel floor block at Y=71."""
    adx, adz = abs(dx), abs(dz)
    cheb = max(adx, adz)

    # Outer chamfered coping rim (max(|dx|,|dz|) == 6, |dx|+|dz| <= 10)
    if cheb == KOTH_CAPTURE_HALF:
        if min(adx, adz) <= 2:
            return "minecraft:polished_andesite"
        return "minecraft:stone_bricks"

    # Outer capture border ring (max(|dx|,|dz|) == 5): crisp alternating copper + muted terracotta
    if cheb == KOTH_CAPTURE_HALF - 1:
        if (adx + adz) % 2 == 0:
            return "minecraft:weathered_cut_copper"
        return "minecraft:red_terracotta"

    # Flush weathered copper corner brackets cradling the ochre_froglight corners at (+-3, +-3)
    if (adx == 4 and adz == 3) or (adx == 3 and adz == 4):
        return "minecraft:weathered_cut_copper"

    # Royal flush compass cross centered at (0, 0) — non-ore yellow blocks (no gold_block!)
    if adx == 0 and adz == 0:
        return "minecraft:yellow_concrete"
    if (adx == 0 and adz <= 4) or (adz == 0 and adx <= 4):
        dist = max(adx, adz)
        if dist == 1:
            return "minecraft:yellow_concrete"
        if dist == 3:
            return "minecraft:yellow_terracotta"
        return "minecraft:chiseled_stone_bricks"
    if adx == 1 and adz == 1:
        return "minecraft:chiseled_stone_bricks"

    # Inner combat field (100% flat dark slate for high visual contrast)
    return "minecraft:polished_deepslate"


def _clear_above(world: SparseWorld, x: int, z: int, y_from: int, y_to: int = CLEAR_TOP_Y) -> None:
    if y_from <= y_to:
        world.fill_box(x, y_from, z, x, y_to, z, "minecraft:air")


def _build_mound_and_collar(world: SparseWorld, seed: int) -> Tuple[int, Set[Tuple[int, int]]]:
    """Build the sculpted lush R<=15.5 mound and Y=69..70 masonry retaining collar."""
    mound_cols = 0
    collar_cells: Set[Tuple[int, int]] = set()
    r_lim = int(math.ceil(HILL_RADIUS))

    for dx in range(-r_lim, r_lim + 1):
        for dz in range(-r_lim, r_lim + 1):
            r = math.hypot(dx, dz)
            if r > HILL_RADIUS:
                continue
            if _in_platform(dx, dz):
                continue

            wx, wz = KOTH_CX + dx, KOTH_CZ + dz
            adx, adz = abs(dx), abs(dz)

            # Check if this cell hugs the chamfered 13x13 platform edge (upper retaining collar)
            is_collar = False
            for ox, oz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                if _in_platform(dx + ox, dz + oz):
                    is_collar = True
                    break
            # Include chamfer pocket diagonals (+-6, +-6) for clean rounded shoulder support
            if not is_collar and adx == 6 and adz == 6:
                is_collar = True

            y_top = _mound_height(dx, dz)
            if is_collar:
                collar_y = KOTH_HILL_TOP_Y - 1 if (adx + adz) <= 11 else KOTH_HILL_TOP_Y - 2
                y_top = max(y_top, collar_y)
                collar_cells.add((dx, dz))
                _fill_solid_core(world, wx, wz, y_top, stone_cap=True)
                for yy in range(max(FOUNDATION_Y, y_top - 2), y_top + 1):
                    blk = _mossy_masonry_block(wx, yy, wz, KOTH_HILL_TOP_Y - 3, KOTH_HILL_TOP_Y, seed)
                    if yy == y_top and blob_noise_3d_hash(wx, yy, wz, scale=3.4, seed=seed + 53) > 0.68:
                        blk = "minecraft:mossy_cobblestone"
                    world.set(wx, yy, wz, blk)
            else:
                _fill_solid_core(world, wx, wz, y_top, stone_cap=False)
                world.set(wx, y_top, wz, _flank_turf_block(wx, y_top, wz, seed))

            _clear_above(world, wx, wz, y_top + 1, CLEAR_TOP_Y)
            mound_cols += 1

    # Add solid mossy rock outcrops tucked strictly against the upper retaining collar diagonals
    outcrop_offsets: List[Tuple[int, int, int]] = [
        (5, 7, 70), (7, 5, 70), (6, 6, 70),
        (7, 6, 69), (6, 7, 69),
    ]
    for sx in (-1, 1):
        for sz in (-1, 1):
            for ox, oz, target_y in outcrop_offsets:
                dx, dz = sx * ox, sz * oz
                wx, wz = KOTH_CX + dx, KOTH_CZ + dz
                _fill_solid_core(world, wx, wz, target_y, stone_cap=True)
                for yy in range(max(FOUNDATION_Y, target_y - 2), target_y + 1):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, target_y - 3, target_y, seed))
                _clear_above(world, wx, wz, target_y + 1, CLEAR_TOP_Y)

    return mound_cols, collar_cells


def _build_capture_platform(world: SparseWorld) -> int:
    """Build the flat 13x13 chamfered capture platform at Y=71 and 4 corner battle braziers."""
    platform_blocks = 0
    for dx in range(-KOTH_CAPTURE_HALF, KOTH_CAPTURE_HALF + 1):
        for dz in range(-KOTH_CAPTURE_HALF, KOTH_CAPTURE_HALF + 1):
            if not _in_platform(dx, dz):
                continue
            wx, wz = KOTH_CX + dx, KOTH_CZ + dz
            # Solid foundation straight down to Y=58 with deepslate_bricks structural sub-collar at Y=70
            _fill_solid_core(world, wx, wz, KOTH_HILL_TOP_Y - 1, stone_cap=True)
            world.set(wx, KOTH_HILL_TOP_Y - 1, wz, "minecraft:deepslate_bricks")

            # 4 flush ochre_froglight corner accents at (+-3, +-3), framed by weathered_cut_copper
            if abs(dx) == 3 and abs(dz) == 3:
                world.set(wx, KOTH_HILL_TOP_Y, wz, "minecraft:ochre_froglight[axis=y]")
            else:
                world.set(wx, KOTH_HILL_TOP_Y, wz, _platform_floor_block(dx, dz))

            # Strictly clear headroom (guarantees KOTH_CAPTURE_BOUNDS Y=72..76 is 100% open air)
            _clear_above(world, wx, wz, KOTH_HILL_TOP_Y + 1, CLEAR_TOP_Y)
            platform_blocks += 1

    # 4 sleek waist/chest-high corner battle braziers at (+-7, +-7) outside the capture box
    for sx in (-1, 1):
        for sz in (-1, 1):
            bx = KOTH_CX + sx * 7
            bz = KOTH_CZ + sz * 7
            _fill_solid_core(world, bx, bz, KOTH_HILL_TOP_Y, stone_cap=True)
            world.set(bx, KOTH_HILL_TOP_Y - 1, bz, "minecraft:deepslate_bricks")
            world.set(bx, KOTH_HILL_TOP_Y, bz, "minecraft:stone_bricks")
            world.set(bx, KOTH_HILL_TOP_Y + 1, bz, "minecraft:polished_deepslate_wall")
            world.set(bx, KOTH_HILL_TOP_Y + 2, bz, "minecraft:lantern[hanging=false]")
            _clear_above(world, bx, bz, KOTH_HILL_TOP_Y + 3, CLEAR_TOP_Y)

    return platform_blocks


def _build_ns_approach(world: SparseWorld, sign_z: int, seed: int) -> Tuple[int, int]:
    """Build monumental North (sign_z=-1) or South (sign_z=+1) 5-wide carved stone staircase."""
    facing = "south" if sign_z == -1 else "north"
    steps_built = 0
    bollards = 0

    for d in range(7, APPROACH_MAX_D + 1):
        wz = KOTH_CZ + sign_z * d
        top_y, kind = _APPROACH_PROFILE[d]

        # 5-wide sprintable stair/landing corridor (perp in -2..+2)
        for perp in range(-APPROACH_HALF_W, APPROACH_HALF_W + 1):
            wx = KOTH_CX + perp
            _fill_solid_core(world, wx, wz, top_y - 1, stone_cap=True)
            if kind == "stair":
                if abs(perp) == 2 and d >= 12:
                    blk = f"minecraft:mossy_stone_brick_stairs[facing={facing},half=bottom]"
                else:
                    blk = f"minecraft:stone_brick_stairs[facing={facing},half=bottom]"
            elif kind == "landing":
                blk = "minecraft:polished_andesite" if abs(perp) <= 1 else "minecraft:stone_bricks"
            else:
                # Foot apron at Y=64
                if abs(perp) <= 1:
                    blk = "minecraft:polished_andesite"
                else:
                    blk = "minecraft:mossy_stone_bricks" if d == 16 else "minecraft:stone_bricks"

            world.set(wx, top_y, wz, blk)
            # Clear generous 5+ block headroom above every step
            _clear_above(world, wx, wz, top_y + 1, CLEAR_TOP_Y)
            steps_built += 1

        # Flanking stepped mossy stone wing walls & low lantern bollards at |perp| == 3
        wall_top, cap_kind = _NS_WING_PROFILE[d]
        for side in (-1, 1):
            wx = KOTH_CX + side * 3
            _fill_solid_core(world, wx, wz, wall_top, stone_cap=True)
            for yy in range(max(FOUNDATION_Y, wall_top - 4), wall_top + 1):
                world.set(wx, yy, wz, _mossy_masonry_block(wx, yy, wz, 63, wall_top, seed))

            if cap_kind == "slab":
                world.set(wx, wall_top + 1, wz, "minecraft:stone_brick_slab[type=bottom]")
                _clear_above(world, wx, wz, wall_top + 2, CLEAR_TOP_Y)
            elif cap_kind == "bollard":
                world.set(wx, wall_top + 1, wz, "minecraft:chiseled_stone_bricks")
                world.set(wx, wall_top + 2, wz, "minecraft:stone_brick_wall")
                world.set(wx, wall_top + 3, wz, "minecraft:lantern[hanging=false]")
                _clear_above(world, wx, wz, wall_top + 4, CLEAR_TOP_Y)
                bollards += 1
            elif cap_kind == "sconce":
                world.set(wx, wall_top, wz, "minecraft:chiseled_stone_bricks")
                world.set(wx, wall_top + 1, wz, "minecraft:stone_brick_wall")
                world.set(wx, wall_top + 2, wz, "minecraft:lantern[hanging=false]")
                _clear_above(world, wx, wz, wall_top + 3, CLEAR_TOP_Y)
            else:
                _clear_above(world, wx, wz, wall_top + 1, CLEAR_TOP_Y)

        # Solid mossy rock outcrops tucked cleanly against the outer wing wall face (|perp| == 4)
        if 8 <= d <= 14:
            rock_top = max(KOTH_FLOOR_Y, _mound_height(4, d) + (1 if 9 <= d <= 12 else 0))
            for side in (-1, 1):
                wx = KOTH_CX + side * 4
                _fill_solid_core(world, wx, wz, rock_top, stone_cap=True)
                for yy in range(max(FOUNDATION_Y, rock_top - 2), rock_top + 1):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, rock_top - 3, rock_top, seed))
                _clear_above(world, wx, wz, rock_top + 1, CLEAR_TOP_Y)

    return steps_built, bollards


def _build_ew_approach(world: SparseWorld, sign_x: int, seed: int) -> Tuple[int, int]:
    """Build natural West (sign_x=-1) or East (sign_x=+1) 5-wide highland battle ramp."""
    facing = "east" if sign_x == -1 else "west"
    steps_built = 0
    bollards = 0

    for d in range(7, APPROACH_MAX_D + 1):
        wx = KOTH_CX + sign_x * d
        top_y, kind = _APPROACH_PROFILE[d]

        # 5-wide sprintable battle ramp corridor (perp in -2..+2)
        for perp in range(-APPROACH_HALF_W, APPROACH_HALF_W + 1):
            wz = KOTH_CZ + perp
            _fill_solid_core(world, wx, wz, top_y - 1, stone_cap=True)
            n = blob_noise_3d_hash(wx, top_y, wz, scale=2.9, seed=seed + 613)
            if kind == "stair":
                if abs(perp) == 2 and n < 0.58:
                    mat = "mossy_cobblestone_stairs"
                elif n < 0.34:
                    mat = "andesite_stairs"
                elif n < 0.68:
                    mat = "cobblestone_stairs"
                else:
                    mat = "mossy_cobblestone_stairs"
                blk = f"minecraft:{mat}[facing={facing},half=bottom]"
            elif kind == "landing":
                if abs(perp) <= 1:
                    blk = "minecraft:dirt_path" if n < 0.72 else "minecraft:coarse_dirt"
                else:
                    blk = "minecraft:coarse_dirt" if n < 0.65 else "minecraft:cobblestone"
            else:
                # Foot apron at Y=64 blending naturally into the arena meadow/road
                if abs(perp) <= 1:
                    blk = "minecraft:dirt_path" if (d == 16 or n < 0.65) else "minecraft:coarse_dirt"
                else:
                    blk = "minecraft:coarse_dirt" if n < 0.72 else "minecraft:mossy_cobblestone"

            world.set(wx, top_y, wz, blk)
            # Clear generous 5+ block headroom above every step
            _clear_above(world, wx, wz, top_y + 1, CLEAR_TOP_Y)
            steps_built += 1

        # Flanking solid mossy shoulder boulders & matching lantern bollards at |perp| == 3
        shoulder_top, cap_kind = _EW_SHOULDER_PROFILE[d]
        for side in (-1, 1):
            wz = KOTH_CZ + side * 3
            _fill_solid_core(world, wx, wz, shoulder_top, stone_cap=True)
            if cap_kind == "bollard":
                for yy in range(max(FOUNDATION_Y, shoulder_top - 2), shoulder_top + 1):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, 62, shoulder_top, seed))
                world.set(wx, shoulder_top + 1, wz, "minecraft:stone_bricks")
                world.set(wx, shoulder_top + 2, wz, "minecraft:stone_brick_wall")
                world.set(wx, shoulder_top + 3, wz, "minecraft:lantern[hanging=false]")
                _clear_above(world, wx, wz, shoulder_top + 4, CLEAR_TOP_Y)
                bollards += 1
            elif cap_kind == "sconce":
                for yy in range(max(FOUNDATION_Y, shoulder_top - 3), shoulder_top):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, 63, shoulder_top, seed))
                world.set(wx, shoulder_top, wz, "minecraft:mossy_stone_bricks")
                world.set(wx, shoulder_top + 1, wz, "minecraft:stone_brick_wall")
                world.set(wx, shoulder_top + 2, wz, "minecraft:lantern[hanging=false]")
                _clear_above(world, wx, wz, shoulder_top + 3, CLEAR_TOP_Y)
            else:
                for yy in range(max(FOUNDATION_Y, shoulder_top - 3), shoulder_top + 1):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, 63, shoulder_top, seed))
                _clear_above(world, wx, wz, shoulder_top + 1, CLEAR_TOP_Y)

        # Solid mossy shoulder boulder buttresses tucked against |perp| == 4
        if 8 <= d <= 14:
            rock_top = max(KOTH_FLOOR_Y, _mound_height(d, 4) + (1 if 9 <= d <= 12 else 0))
            for side in (-1, 1):
                wz = KOTH_CZ + side * 4
                _fill_solid_core(world, wx, wz, rock_top, stone_cap=True)
                for yy in range(max(FOUNDATION_Y, rock_top - 2), rock_top + 1):
                    world.set(wx, yy, wz, _boulder_block(wx, yy, wz, rock_top - 3, rock_top, seed))
                _clear_above(world, wx, wz, rock_top + 1, CLEAR_TOP_Y)

    return steps_built, bollards


_WEDGE_TURF_BLOCKS = frozenset({"minecraft:grass_block", "minecraft:moss_block"})

# Embedded flush mossy stone outcrop seams inside each of the 4 grass mound wedges (adx>=5, adz>=5).
# Coordinates stay strictly clear of approaches (|perp|<=4), retaining collar, upper outcrops, and braziers (+-7, +-7).
_WEDGE_OUTCROP_SEAMS: Tuple[Tuple[int, int, str], ...] = (
    # Upper-east flank seam (Y=67..68)
    (8, 6, "minecraft:mossy_cobblestone"),
    (9, 6, "minecraft:andesite"),
    (8, 7, "minecraft:moss_block"),
    (9, 7, "minecraft:mossy_cobblestone"),
    # Upper-south flank seam (Y=67..68)
    (6, 8, "minecraft:mossy_cobblestone"),
    (6, 9, "minecraft:andesite"),
    (7, 8, "minecraft:moss_block"),
    (7, 9, "minecraft:mossy_cobblestone"),
    # Lower-mid contour ledge breaking up the wide grass apron (Y=65)
    (10, 8, "minecraft:moss_block"),
    (9, 9, "minecraft:mossy_cobblestone"),
    (10, 9, "minecraft:andesite"),
    (8, 10, "minecraft:mossy_cobblestone"),
    (9, 10, "minecraft:moss_block"),
)

# Subtle fern and short_grass tufts placed strictly on grass_block / moss_block wedge tiles.
_WEDGE_FLORA_TUFTS: Tuple[Tuple[int, int, str], ...] = (
    (8, 5, "minecraft:fern"),
    (5, 8, "minecraft:fern"),
    (8, 8, "minecraft:fern"),
    (10, 7, "minecraft:fern"),
    (7, 10, "minecraft:fern"),
    (11, 6, "minecraft:short_grass"),
    (6, 11, "minecraft:short_grass"),
    (11, 8, "minecraft:short_grass"),
    (8, 11, "minecraft:short_grass"),
    (12, 7, "minecraft:short_grass"),
    (7, 12, "minecraft:short_grass"),
)


def _enrich_mound_wedges(world: SparseWorld, collar_cells: Set[Tuple[int, int]]) -> Dict[str, int]:
    """Break up the 4 triangular grass mound wedges with flush mossy stone seams & light flora."""
    outcrop_blocks = 0
    flora_blocks = 0
    upper_outcrops = {(5, 7), (7, 5), (6, 6), (7, 6), (6, 7)}

    def _is_valid_wedge_cell(dx: int, dz: int) -> bool:
        adx, adz = abs(dx), abs(dz)
        if adx < 5 or adz < 5:
            return False
        if adx == 7 and adz == 7:  # corner brazier
            return False
        if (adx, adz) in upper_outcrops:
            return False
        if (dx, dz) in collar_cells or _in_platform(dx, dz):
            return False
        return math.hypot(dx, dz) <= HILL_RADIUS

    for sx in (-1, 1):
        for sz in (-1, 1):
            # 1. Embed solid mossy stone / andesite / moss seams flush into the slope
            for ox, oz, blk in _WEDGE_OUTCROP_SEAMS:
                dx, dz = sx * ox, sz * oz
                if not _is_valid_wedge_cell(dx, dz):
                    continue
                wx, wz = KOTH_CX + dx, KOTH_CZ + dz
                y_top = _mound_height(dx, dz)
                cur = world.get(wx, y_top, wz)
                if cur not in _WEDGE_TURF_BLOCKS:
                    continue
                _fill_solid_core(world, wx, wz, y_top, stone_cap=True)
                # Carry stone block one layer deeper so downhill riser faces look embedded & solid
                if blk != "minecraft:moss_block" and y_top - 1 >= FOUNDATION_Y:
                    world.set(wx, y_top - 1, wz, blk)
                elif blk == "minecraft:moss_block" and y_top - 1 >= FOUNDATION_Y:
                    world.set(wx, y_top - 1, wz, "minecraft:mossy_cobblestone")
                world.set(wx, y_top, wz, blk)
                outcrop_blocks += 1

            # 2. Place fern & short_grass tufts strictly on top of grass_block / moss_block
            for ox, oz, flora in _WEDGE_FLORA_TUFTS:
                dx, dz = sx * ox, sz * oz
                if not _is_valid_wedge_cell(dx, dz):
                    continue
                wx, wz = KOTH_CX + dx, KOTH_CZ + dz
                y_top = _mound_height(dx, dz)
                if world.get(wx, y_top, wz) in _WEDGE_TURF_BLOCKS and world.get(wx, y_top + 1, wz) == "minecraft:air":
                    world.set(wx, y_top + 1, wz, flora)
                    flora_blocks += 1

    return {"wedge_outcrops": outcrop_blocks, "wedge_flora": flora_blocks}


def build_citadel_hill(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the commanding 31x31 Central Highland Citadel Hill and register capture semantics."""
    seed = painter.seed

    # 1. Sculpted organic green mound + upper retaining collar (Y=64..70)
    mound_cols, collar_cells = _build_mound_and_collar(world, seed)

    # 2. Flat 13x13 chamfered royal citadel platform at Y=71 + 4 corner braziers
    platform_blocks = _build_capture_platform(world)

    # 3. 4 balanced 5-wide sprintable approaches (N/S stairs, E/W battle ramps)
    ns_n_steps, ns_n_bollards = _build_ns_approach(world, -1, seed)
    ns_s_steps, ns_s_bollards = _build_ns_approach(world, +1, seed)
    ew_w_steps, ew_w_bollards = _build_ew_approach(world, -1, seed)
    ew_e_steps, ew_e_bollards = _build_ew_approach(world, +1, seed)

    # 4. Enrich the 4 grass mound wedges with embedded mossy stone seams & light flora
    wedge_stats = _enrich_mound_wedges(world, collar_cells)

    # Hard guarantee: KOTH_CAPTURE_BOUNDS (X=90..102, Y=72..76, Z=90..102) is 100% open air
    bx0, by0, bz0, bx1, by1, bz1 = KOTH_CAPTURE_BOUNDS
    world.fill_box(bx0, by0, bz0, bx1, by1, bz1, "minecraft:air")

    # 5. Authoritative blockstate solver for stairs, walls, and lanterns
    solver_stats = solve_blockstates(world, (76, 56, 76, 116, 80, 116), compact=False)

    # 6. Semantic scene graph registration
    marker_res = world.add_marker(
        Marker(
            name="KOTH_Capture_Center",
            kind="koth_capture",
            pos=KOTH_CAPTURE_CENTER,
            anchor_mode="standing_air",
            bounds=KOTH_CAPTURE_BOUNDS,
            facing_yaw=0.0,
            metadata={"platform_y": KOTH_HILL_TOP_Y, "platform_size": "13x13_chamfered"},
        ),
        validate=True,
    )
    world.add_zone(
        "KOTH_Capture_Zone",
        "koth_capture",
        KOTH_CAPTURE_BOUNDS,
        metadata={"center": list(KOTH_CAPTURE_CENTER), "hill_top_y": KOTH_HILL_TOP_Y},
    )

    return {
        "mound_columns": mound_cols,
        "collar_cells": len(collar_cells),
        "platform_blocks": platform_blocks,
        "braziers": 4,
        "wedge_outcrops": wedge_stats["wedge_outcrops"],
        "wedge_flora": wedge_stats["wedge_flora"],
        "approach_blocks": {
            "north": ns_n_steps,
            "south": ns_s_steps,
            "west": ew_w_steps,
            "east": ew_e_steps,
        },
        "foot_bollards": ns_n_bollards + ns_s_bollards + ew_w_bollards + ew_e_bollards,
        "solver": solver_stats,
        "marker_warnings": marker_res["warnings"],
    }
