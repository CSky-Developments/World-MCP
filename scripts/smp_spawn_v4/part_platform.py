"""Suncrest Sanctuary Deluxe — Courtyard, Archways & Heritage Cherry-Blossom Tree (v4).

Builds a sunlit circular sandstone sanctuary courtyard (R=19, floor Y=66, foundation Y=60)
centered on a sculptural Heritage Cherry-Blossom Sanctuary Tree (Y=67..86) standing in a
glowing circular sandstone water basin with a gnarled tapering trunk for open sightlines
from Main_Spawn toward the NPC Cloister.

Includes:
- Calm regal radial sanctuary mandala: warm smooth_sandstone field, clean chiseled_sandstone
  concentric rings, crisp stone_bricks + polished_andesite N/S/E compass runners, smooth curved
  SW promenade to the AFK Spring Grotto, and a classy Main_Spawn arrival medallion
- Low smooth curved sandstone-and-stone perimeter wall with continuous slab coping
- Delicate copper-and-oak entry archways framing the South and East openings (2 lanterns each)
- 4 blooming octagonal cherry-blossom planter gardens in the outer quadrants
- 4 curved oak seating alcoves harmonizing with the sandstone mandala
- 8 sleek unified sandstone/oak/weathered-copper streetlamps matching part_landscape.py
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    PLAZA_CX,
    PLAZA_CZ,
    PLAZA_RADIUS,
    PLAZA_Y,
    TREE_BASIN_RADIUS,
)

# Courtyard geometry constants (exact 45x45: X=74..118, Z=74..118)
PLAZA_OUTER_R = 22.2
WALL_INNER_R = 21.0
FOUNDATION_Y = 60
BASIN_OUTER_R = TREE_BASIN_RADIUS  # 4.6
BASIN_WATER_OUTER_R = 3.5
BASIN_ISLAND_R = 1.7
CANOPY_MAX_Y = 86
CANOPY_MIN_Y = 74
CANOPY_MAX_R = 8.2
ZONE_BBOX: Tuple[int, int, int, int, int, int] = (74, 60, 74, 118, 88, 118)

# 8 sleek unified sandstone-and-oak streetlamps hugging the R=22 openings cleanly:
# (base_x, base_z, arm_dx, arm_dz) — arm at Y=70 holds lantern[hanging=true] at Y=69
STREETLAMPS: Tuple[Tuple[int, int, int, int], ...] = (
    # North sweeping Cloister opening (z < 81, 80 <= x <= 112)
    (81, 81, 1, 0),
    (111, 81, -1, 0),
    # South arrival framing avenue (clear of South arch at Z=117 and sightline X=94..98)
    (92, 114, 1, 0),
    (100, 114, -1, 0),
    # East trail framing avenue (clear of East arch at X=117)
    (114, 92, 0, 1),
    (114, 100, 0, -1),
    # SW AFK Spring Grotto opening (97 <= z <= 106, x <= 80)
    (78, 97, 0, 1),
    (79, 106, 0, -1),
)

# 4 lush blooming octagonal planter gardens in the 4 quadrants (r=9.90, clean in field band)
PLANTERS: Tuple[Tuple[int, int], ...] = (
    (103, 89),   # NE
    (89, 89),    # NW
    (103, 103),  # SE
    (89, 103),   # SW (cleanly clear of gentle SW promenade curving from z=96..102)
)

# 4 curved oak seating alcoves shifted +2 along diagonals inside the 45x45 courtyard
ALCOVES: Tuple[Dict[str, object], ...] = (
    {
        "name": "NE",
        "seats": [
            (107, 82, "north"),
            (108, 82, "north"),
            (109, 83, "east"),
            (110, 84, "east"),
        ],
        "pedestals": [
            (106, 82, "minecraft:lantern[hanging=false]"),
            (110, 85, "minecraft:potted_oxeye_daisy"),
        ],
        "mat_center": (108, 84),
    },
    {
        "name": "NW",
        "seats": [
            (85, 82, "north"),
            (84, 82, "north"),
            (83, 83, "west"),
            (82, 84, "west"),
        ],
        "pedestals": [
            (86, 82, "minecraft:potted_oxeye_daisy"),
            (82, 85, "minecraft:lantern[hanging=false]"),
        ],
        "mat_center": (84, 84),
    },
    {
        "name": "SE",
        "seats": [
            (110, 108, "east"),
            (109, 109, "east"),
            (108, 110, "south"),
            (107, 110, "south"),
        ],
        "pedestals": [
            (110, 107, "minecraft:lantern[hanging=false]"),
            (106, 110, "minecraft:potted_oxeye_daisy"),
        ],
        "mat_center": (108, 108),
    },
    {
        "name": "SW",
        "seats": [
            (82, 108, "west"),
            (83, 109, "west"),
            (84, 110, "south"),
            (85, 110, "south"),
        ],
        "pedestals": [
            (82, 107, "minecraft:potted_oxeye_daisy"),
            (86, 110, "minecraft:lantern[hanging=false]"),
        ],
        "mat_center": (84, 108),
    },
)


def _is_opening(x: int, z: int) -> bool:
    """Return True if (x, z) lies inside one of the 4 wide flush courtyard openings."""
    if z < 81 and 80 <= x <= 112:
        return True  # North sweeping opening to NPC Cloister stairs
    if 92 <= x <= 100 and z >= 114:
        return True  # South arrival opening
    if 92 <= z <= 100 and x >= 114:
        return True  # East opening
    if 97 <= z <= 106 and x <= 80:
        return True  # SW AFK Spring Grotto opening
    return False


def _sw_curve_z(x: int) -> float:
    """Smoothstep centerline Z curving gently from West runner (91, 96) to AFK mouth (80, 102)."""
    t = max(0.0, min(1.0, (91.0 - float(x)) / 11.0))
    t_s = t * t * (3.0 - 2.0 * t)
    return 96.0 + 6.0 * t_s


def _foundation_block(x: int, y: int, z: int, seed: int) -> str:
    """Solid masonry foundation extending smoothly down to Y=60."""
    n = blob_noise_3d_hash(x, y, z, scale=5.5, seed=seed + 19)
    if y <= FOUNDATION_Y + 1:
        if n < 0.28:
            return "minecraft:mossy_stone_bricks"
        if n < 0.64:
            return "minecraft:stone_bricks"
        return "minecraft:andesite"
    if y == PLAZA_Y - 1:
        return "minecraft:smooth_stone" if n < 0.70 else "minecraft:stone_bricks"
    if n < 0.56:
        return "minecraft:stone_bricks"
    if n < 0.86:
        return "minecraft:smooth_stone"
    return "minecraft:andesite"


def _field_paving_block(x: int, z: int, r: float, seed: int) -> str:
    """Calm warm sunlit sandstone primary field (subtle blend with sandstone only)."""
    n1 = blob_noise_3d_hash(x, 0, z, scale=6.2, seed=seed + 41)
    n2 = blob_noise_3d_hash(x, 2, z, scale=3.8, seed=seed + 73)
    v = n1 * 0.70 + n2 * 0.30
    return "minecraft:smooth_sandstone" if v < 0.57 else "minecraft:sandstone"


def _paving_surface(x: int, z: int, dx: int, dz: int, r: float, seed: int) -> str:
    """Regal radial sanctuary mandala: calm sandstone field, concentric rings & crisp runners."""
    # 1. Main_Spawn arrival medallion at (96, 66, 111)
    sp_dx = abs(x - MAIN_SPAWN_POS[0])
    sp_dz = abs(z - MAIN_SPAWN_POS[2])
    if sp_dx == 0 and sp_dz == 0:
        return "minecraft:chiseled_sandstone"
    if sp_dx <= 1 and sp_dz <= 1:
        return "minecraft:smooth_sandstone"
    if max(sp_dx, sp_dz) == 2:
        if sp_dx == 0:
            return "minecraft:polished_andesite" if z >= MAIN_SPAWN_POS[2] + 2 else "minecraft:stone_bricks"
        return "minecraft:stone_bricks"

    # 2. Smooth curved SW promenade connecting the West basin edge (91, 96) to AFK mouth (80, 102)
    if dx < 0 and r > BASIN_OUTER_R and x <= 91:
        cz = _sw_curve_z(x)
        sw_d = abs(float(z) - cz)
        if x <= 80 and 99 <= z <= 105:
            if sw_d <= 0.60:
                return "minecraft:polished_andesite"
            if sw_d <= 1.75:
                return "minecraft:stone_bricks"
            return "minecraft:smooth_sandstone"
        if sw_d <= 0.60:
            return "minecraft:polished_andesite"
        if sw_d <= 1.75:
            return "minecraft:stone_bricks"

    # 3. Crisp orthogonal N/S/E compass runners (+ inner West collar to basin rim)
    on_n_s = r > BASIN_OUTER_R and abs(dx) <= 1
    on_e = r > BASIN_OUTER_R and dx > 0 and abs(dz) <= 1
    if on_n_s or on_e:
        axis_dist = abs(dx) if on_n_s else abs(dz)
        if axis_dist == 0:
            return "minecraft:polished_andesite"
        return "minecraft:stone_bricks"

    # 4. Clean outer stone-brick coping band anchoring the perimeter wall (20.6 <= r <= 22.2)
    if 20.6 <= r <= PLAZA_OUTER_R:
        return "minecraft:stone_bricks"

    # 5. Clean outer concentric sandstone sanctuary ring around r=15 (14.2 <= r <= 15.8)
    if 14.2 <= r <= 15.8:
        if 14.55 <= r <= 15.45:
            return "minecraft:chiseled_sandstone"
        return "minecraft:smooth_sandstone"

    # 6. Clean inner concentric sandstone ring framing the tree basin (BASIN_OUTER_R < r <= 6.8)
    if BASIN_OUTER_R < r <= 6.8:
        if 5.45 <= r <= 6.50:
            return "minecraft:chiseled_sandstone"
        return "minecraft:smooth_sandstone"

    return _field_paving_block(x, z, r, seed)


def _wall_block(x: int, z: int, seed: int) -> str:
    """Low curved sandstone perimeter wall with subtle stone-brick base accents."""
    n = blob_noise_3d_hash(x, PLAZA_Y + 1, z, scale=5.2, seed=seed + 211)
    if n < 0.72:
        return "minecraft:smooth_sandstone"
    return "minecraft:stone_bricks"


def _place_basin(world: SparseWorld, seed: int) -> None:
    """Build the carved circular sandstone & glowing shrine basin (r <= 4.6)."""
    froglight_offsets: Set[Tuple[int, int]] = {
        (2, 0), (-2, 0), (0, 2), (0, -2),
        (2, 2), (-2, 2), (2, -2), (-2, -2),
    }
    lily_offsets: Set[Tuple[int, int]] = {(2, -1), (-2, 1), (1, 2), (-1, -2)}
    petal_rim_pockets: Dict[Tuple[int, int], str] = {
        (2, -3): "minecraft:pink_petals[facing=south,flower_amount=2]",
        (-2, 3): "minecraft:pink_petals[facing=north,flower_amount=2]",
        (3, 2): "minecraft:pink_petals[facing=west,flower_amount=2]",
        (-3, -2): "minecraft:pink_petals[facing=east,flower_amount=2]",
    }

    for dz in range(-5, 6):
        for dx in range(-5, 6):
            r = math.hypot(dx, dz)
            if r > BASIN_OUTER_R:
                continue
            x = PLAZA_CX + dx
            z = PLAZA_CZ + dz

            if r > BASIN_WATER_OUTER_R:
                # Carved sandstone rim (3.5 < r <= 4.6)
                rim_mat = "minecraft:smooth_sandstone"
                if (dx, dz) in petal_rim_pockets:
                    # Legal moss soil pocket hosting fallen cherry petals on the basin rim
                    world.set(x, PLAZA_Y, z, "minecraft:smooth_sandstone")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:moss_block")
                    world.set(x, PLAZA_Y + 2, z, petal_rim_pockets[(dx, dz)])
                    continue
                world.set(x, PLAZA_Y, z, rim_mat)
                is_bollard = abs(dx) == 3 and abs(dz) == 3
                if is_bollard:
                    world.set(x, PLAZA_Y + 1, z, "minecraft:chiseled_sandstone")
                    world.set(x, PLAZA_Y + 2, z, "minecraft:lantern[hanging=false]")
                elif abs(dx) <= 1 or abs(dz) <= 1:
                    # Low cardinal seating ledges keeping sightlines wide open
                    world.set(x, PLAZA_Y + 1, z, "minecraft:smooth_sandstone_slab[type=bottom]")
                else:
                    world.set(x, PLAZA_Y + 1, z, "minecraft:chiseled_sandstone" if (abs(dx) + abs(dz)) % 2 == 0 else rim_mat)
            elif r >= BASIN_ISLAND_R:
                # Shallow crystal glowing moat (1.7 <= r <= 3.5), bed Y=65, water Y=66
                if (dx, dz) in froglight_offsets:
                    world.set(x, PLAZA_Y - 1, z, "minecraft:ochre_froglight[axis=y]")
                else:
                    n = blob_noise_3d_hash(x, PLAZA_Y - 1, z, scale=2.8, seed=seed + 271)
                    bed = (
                        "minecraft:moss_block"
                        if n < 0.68
                        else ("minecraft:rooted_dirt" if n < 0.86 else "minecraft:smooth_stone")
                    )
                    world.set(x, PLAZA_Y - 1, z, bed)
                world.set(x, PLAZA_Y, z, "minecraft:water[level=0]")
                if (dx, dz) in lily_offsets:
                    world.set(x, PLAZA_Y + 1, z, "minecraft:lily_pad")
            else:
                # Central mossy mound island (r < 1.7), rising gently to Y=67
                world.set(x, PLAZA_Y - 1, z, "minecraft:rooted_dirt")
                if dx == 0 and dz == 0:
                    world.set(x, PLAZA_Y, z, "minecraft:rooted_dirt")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:rooted_dirt")
                elif abs(dx) + abs(dz) == 1:
                    world.set(x, PLAZA_Y, z, "minecraft:moss_block")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:moss_block")
                else:
                    world.set(x, PLAZA_Y, z, "minecraft:moss_block")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:rooted_dirt" if (dx, dz) == (-1, 1) else "minecraft:moss_block")


def _place_wood_segment(
    world: SparseWorld,
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    mat_primary: str,
    mat_accent: str,
    placed_wood: Set[Tuple[int, int, int]],
) -> List[Tuple[int, int, int]]:
    """Interpolate a slim continuous wood limb between two 3D points."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    dz = p1[2] - p0[2]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    steps = max(2, int(math.ceil(dist * 2.2)))
    axis = "y"
    if abs(dx) >= abs(dy) and abs(dx) >= abs(dz):
        axis = "x"
    elif abs(dz) >= abs(dy) and abs(dz) >= abs(dx):
        axis = "z"
    coords: List[Tuple[int, int, int]] = []
    for i in range(steps + 1):
        t = i / steps
        bx = int(round(p0[0] + dx * t))
        by = int(round(p0[1] + dy * t))
        bz = int(round(p0[2] + dz * t))
        if coords and coords[-1] == (bx, by, bz):
            continue
        mat = mat_primary if t < 0.65 else mat_accent
        world.set(bx, by, bz, f"{mat}[axis={axis}]")
        placed_wood.add((bx, by, bz))
        coords.append((bx, by, bz))
    return coords


def _place_heritage_tree(world: SparseWorld, seed: int) -> int:
    """Sculpt the living Heritage Cherry-Blossom Sanctuary Tree (Y=67..86, R~8.2).

    Features a gnarled flared 2x2-to-1x1 tapering cherry_wood/dark_oak_wood trunk with
    gripping roots, 6 sweeping asymmetrical curved boughs with secondary twigs, a 100% pure
    billowing pink cherry_leaves[persistent=true] canopy starting at Y>=74, fallen
    pink_petals on legal moss/dirt soil, and 6 warm lanterns on iron_chain[axis=y].
    """
    cx, cz = PLAZA_CX, PLAZA_CZ
    wood_blocks: Set[Tuple[int, int, int]] = set()

    def _set_wood(bx: int, by: int, bz: int, mat: str, axis: str = "y") -> None:
        world.set(bx, by, bz, f"{mat}[axis={axis}]")
        wood_blocks.add((bx, by, bz))

    # 1. Gripping organic root flares across the mossy island (Y=67..68)
    for rx, rz in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
        _set_wood(cx + rx, 67, cz + rz, "minecraft:cherry_wood", "y")
        _set_wood(cx + rx, 68, cz + rz, "minecraft:cherry_wood", "y")

    # Root toes gripping outward onto the Y=67 mossy mound (leaving 3 corners mossy for petals)
    root_toes = (
        (1, 0, "minecraft:cherry_wood", "x", True),
        (0, 1, "minecraft:cherry_wood", "z", True),
    )
    for rx, rz, rmat, axis, raised in root_toes:
        _set_wood(cx + rx, 67, cz + rz, rmat, axis)
        if raised:
            _set_wood(cx + rx, 68, cz + rz, "minecraft:cherry_wood", "y")

    # Scatter pink_petals strictly on legal moss_block island pockets (Y=68)
    island_flora = (
        (cx - 1, cz + 1, "minecraft:pink_petals[facing=north,flower_amount=4]"),
        (cx + 1, cz - 1, "minecraft:pink_petals[facing=south,flower_amount=3]"),
        (cx + 1, cz + 1, "minecraft:pink_petals[facing=west,flower_amount=4]"),
    )
    for fx, fz, fmat in island_flora:
        world.set(fx, 67, fz, "minecraft:moss_block")
        if (fx, 68, fz) not in wood_blocks:
            world.set(fx, 68, fz, fmat)

    # 2. Gnarled sculptural tapering trunk curving gently through Y=69..74
    trunk_layers: Tuple[Tuple[int, Tuple[Tuple[int, int, str], ...]], ...] = (
        (69, ((0, 0, "minecraft:cherry_wood"), (-1, 0, "minecraft:cherry_wood"), (0, -1, "minecraft:cherry_log"))),
        (70, ((0, 0, "minecraft:cherry_wood"), (-1, 0, "minecraft:cherry_wood"))),
        (71, ((-1, 0, "minecraft:cherry_wood"), (-1, -1, "minecraft:cherry_log"))),
        (72, ((-1, -1, "minecraft:cherry_wood"), (0, -1, "minecraft:cherry_wood"))),
        (73, ((0, -1, "minecraft:cherry_wood"), (0, 0, "minecraft:cherry_wood"))),
        (74, ((0, -1, "minecraft:cherry_wood"), (0, 0, "minecraft:cherry_wood"), (1, -1, "minecraft:cherry_log"))),
    )
    for ty, cells in trunk_layers:
        for tx, tz, tmat in cells:
            _set_wood(cx + tx, ty, cz + tz, tmat, "y")

    # Sinuous upper trunk spine climbing into the high crown fork (Y=74..81)
    upper_spine = (
        (float(cx), 74.0, float(cz) - 0.4),
        (float(cx) + 0.35, 76.2, float(cz) - 0.75),
        (float(cx) + 0.15, 78.6, float(cz) - 0.35),
        (float(cx) - 0.25, 80.8, float(cz) + 0.15),
    )
    for i in range(len(upper_spine) - 1):
        _place_wood_segment(
            world,
            upper_spine[i],
            upper_spine[i + 1],
            "minecraft:cherry_wood",
            "minecraft:cherry_log",
            wood_blocks,
        )

    # 3. 6 sweeping asymmetrical curved boughs + delicate secondary upward twigs
    # (angle_deg, reach, start_y, mid_y, end_y)
    branch_specs = (
        (18.0, 6.0, 74.2, 75.8, 78.4),    # East wide sweep
        (76.0, 5.4, 74.6, 76.6, 79.0),    # SSE lifted over arrival sightline
        (138.0, 6.1, 74.1, 75.6, 77.9),   # SW sweeping gracefully
        (196.0, 5.8, 74.3, 76.1, 78.3),   # WNW wide arm
        (262.0, 5.3, 74.8, 76.9, 79.5),   # N lifted framing Cloister cupola
        (322.0, 6.2, 74.2, 76.0, 78.7),   # NE dramatic crown arm
    )
    limb_paths: List[List[Tuple[int, int, int]]] = []
    lobes: List[Tuple[float, float, float, float, float, float]] = [
        # Central billowing fork clouds + windswept asymmetrical high domes
        (float(cx) + 0.1, 76.5, float(cz) - 0.2, 5.1, 2.7, 5.1),
        (float(cx) - 0.1, 80.7, float(cz) + 0.1, 5.4, 3.1, 5.2),
        (float(cx) - 1.3, 83.0, float(cz) + 0.6, 3.5, 2.5, 3.4),
        (float(cx) + 1.5, 82.4, float(cz) - 1.1, 3.4, 2.4, 3.3),
        (float(cx) + 0.2, 84.3, float(cz) - 0.2, 2.7, 1.9, 2.7),
    ]

    for b_idx, (ang_deg, reach, y0, ym, y1) in enumerate(branch_specs):
        ang = math.radians(ang_deg)
        # Subtle lateral curve so boughs feel sinuous and organically grown
        curve_ang = ang + math.radians(10.0 if b_idx % 2 == 0 else -10.0)
        mx = cx + math.cos(curve_ang) * (reach * 0.48)
        mz = cz + math.sin(curve_ang) * (reach * 0.48)
        tx = cx + math.cos(ang) * reach
        tz = cz + math.sin(ang) * reach

        q1 = (
            (float(cx) + mx) * 0.5,
            (y0 + ym) * 0.5 - 0.15,
            (float(cz) + mz) * 0.5,
        )
        seg1 = _place_wood_segment(world, (float(cx), y0, float(cz)), q1, "minecraft:cherry_wood", "minecraft:cherry_log", wood_blocks)
        seg2 = _place_wood_segment(world, q1, (mx, ym, mz), "minecraft:cherry_wood", "minecraft:cherry_wood", wood_blocks)
        seg3 = _place_wood_segment(world, (mx, ym, mz), (tx, y1, tz), "minecraft:cherry_wood", "minecraft:cherry_log", wood_blocks)
        limb_paths.append(seg1 + seg2 + seg3)

        # Delicate secondary upward twig branching outward for rich sakura layering
        twig_ang = ang + math.radians(28.0 if b_idx % 2 == 0 else -28.0)
        twx = mx + math.cos(twig_ang) * 2.5
        twz = mz + math.sin(twig_ang) * 2.5
        twy = ym + 2.6
        _place_wood_segment(world, (mx, ym, mz), (twx, twy, twz), "minecraft:cherry_wood", "minecraft:cherry_wood", wood_blocks)

        # Pure billowing blossom cloud lobes wrapping bough tip & secondary twig
        lobes.append((tx, y1 - 0.3, tz, 3.5, 2.6, 3.5))
        lobes.append((twx, twy + 0.4, twz, 3.0, 2.3, 3.0))
        # Mid-arm shoulder blossom cluster keeping canopy lush & connected
        lobes.append(((mx + tx) * 0.5, (ym + y1) * 0.5 + 0.4, (mz + tz) * 0.5, 3.0, 2.2, 3.0))

    # 4. 100% pure billowing PINK cherry-blossom canopy (Y=74..86, R<=8.2)
    ix0, ix1 = cx - 9, cx + 9
    iz0, iz1 = cz - 9, cz + 9
    for y in range(CANOPY_MIN_Y, CANOPY_MAX_Y + 1):
        for z in range(iz0, iz1 + 1):
            for x in range(ix0, ix1 + 1):
                if (x, y, z) in wood_blocks:
                    continue
                horiz_r = math.hypot(x - cx, z - cz)
                if horiz_r > CANOPY_MAX_R:
                    continue

                min_d = 999.0
                for lx, ly, lz, rx, ry, rz in lobes:
                    nx = (x - lx) / rx
                    ny = (y - ly) / ry
                    nz = (z - lz) / rz
                    d = nx * nx + ny * ny + nz * nz
                    if d < min_d:
                        min_d = d

                warp = (blob_noise_3d_hash(x, y, z, scale=3.1, seed=seed + 311) - 0.5) * 0.44
                d_eff = min_d + warp
                if d_eff > 1.0:
                    continue

                # Airy dappled pockets near outer fringe & underside for sunlit translucency
                fringe_n = blob_noise_3d_hash(x + 11, y + 5, z - 7, scale=2.2, seed=seed + 353)
                if d_eff > 0.74 and fringe_n < 0.28:
                    continue
                if y == CANOPY_MIN_Y and horiz_r < 3.6 and fringe_n < 0.48:
                    continue

                world.set(x, y, z, "minecraft:cherry_leaves[persistent=true]")

    # 5. Graceful drooping cherry-blossom tips hanging cleanly beneath outer canopy leaves
    for z in range(iz0, iz1 + 1):
        for x in range(ix0, ix1 + 1):
            horiz_r = math.hypot(x - cx, z - cz)
            if not (4.4 <= horiz_r <= 7.8):
                continue
            base_y = None
            for sy in (74, 75, 76):
                if "cherry_leaves" in world.get(x, sy, z):
                    base_y = sy
                    break
            if base_y is None or base_y <= 74 or world.get(x, base_y - 1, z) != AIR:
                continue
            drop_n = blob_noise_3d_hash(x, base_y - 1, z, scale=2.0, seed=seed + 457)
            if drop_n > 0.66:
                world.set(x, base_y - 1, z, "minecraft:cherry_leaves[persistent=true]")
                if base_y >= 76 and drop_n > 0.84 and world.get(x, base_y - 2, z) == AIR:
                    world.set(x, base_y - 2, z, "minecraft:cherry_leaves[persistent=true]")

    # 6. Exactly 6 warm hanging lanterns on iron_chain[axis=y] anchored beneath solid bough wood
    hanging_count = 0
    for idx, path in enumerate(limb_paths):
        candidates = [
            p for p in path
            if 2.6 <= math.hypot(p[0] - cx, p[2] - cz) <= 4.8
            and 74 <= p[1] <= 78
            and not (94 <= p[0] <= 98 and p[2] >= 101)
        ]
        if not candidates:
            candidates = [p for p in path if 2.0 <= math.hypot(p[0] - cx, p[2] - cz) <= 5.2 and 74 <= p[1] <= 79]
        if not candidates:
            continue
        bx, by, bz = candidates[len(candidates) // 2]
        anchor_y = by
        while anchor_y > 73 and (bx, anchor_y - 1, bz) in wood_blocks:
            anchor_y -= 1
        drop = 2 if (idx % 2 == 0 and anchor_y - 3 >= 71) else 1
        lantern_y = anchor_y - 1 - drop
        if lantern_y < 71:
            drop = 1
            lantern_y = max(71, anchor_y - 2)
        for cy in range(lantern_y, anchor_y):
            world.set(bx, cy, bz, "minecraft:iron_chain[axis=y]" if cy > lantern_y else "minecraft:lantern[hanging=true]")
        below_st = world.get(bx, lantern_y - 1, bz)
        if "leaves" in below_st:
            world.set(bx, lantern_y - 1, bz, AIR)
        hanging_count += 1

    return hanging_count


def _place_entry_archway(world: SparseWorld, orientation: str) -> None:
    """Build a delicate copper-and-oak entry archway framing the South or East courtyard opening.

    South: Z=114, X=92..100  (2 hanging warm lanterns at X=93, 99, Y=71)
    East:  X=114, Z=92..100  (2 hanging warm lanterns at Z=93, 99, Y=71)
    Leaves central 5-block span (Y=67..72) 100% open & unobstructed.
    """
    # Continuous half-block stepping parabolic profile across offset d in [-4..+4]
    # (offset, y, slab_state)
    arch_profile: Tuple[Tuple[int, int, str], ...] = (
        (-4, 73, "minecraft:weathered_cut_copper_slab[type=bottom]"),
        (-3, 73, "minecraft:weathered_cut_copper_slab[type=bottom]"),
        (-2, 73, "minecraft:oxidized_cut_copper_slab[type=top]"),
        (-1, 74, "minecraft:weathered_cut_copper_slab[type=bottom]"),
        (0, 74, "minecraft:oxidized_cut_copper_slab[type=top]"),
        (1, 74, "minecraft:weathered_cut_copper_slab[type=bottom]"),
        (2, 73, "minecraft:oxidized_cut_copper_slab[type=top]"),
        (3, 73, "minecraft:weathered_cut_copper_slab[type=bottom]"),
        (4, 73, "minecraft:weathered_cut_copper_slab[type=bottom]"),
    )

    def _to_world(span_off: int, depth_off: int) -> Tuple[int, int]:
        if orientation == "south":
            return PLAZA_CX + span_off, 117 + depth_off
        return 117 + depth_off, PLAZA_CZ + span_off

    # Ensure solid ground foundation directly beneath twin posts
    for side in (-4, 4):
        px, pz = _to_world(side, 0)
        for y in range(FOUNDATION_Y, PLAZA_Y):
            world.set(px, y, pz, "minecraft:stone_bricks")
        world.set(px, PLAZA_Y, pz, "minecraft:smooth_sandstone")
        world.set(px, PLAZA_Y + 1, pz, "minecraft:chiseled_sandstone")
        for y in range(PLAZA_Y + 2, 73):
            world.set(px, y, pz, "minecraft:stripped_oak_log[axis=y]")
        # Slim projecting oak fence brackets supporting the delicate 3-deep trellis ribs
        for depth in (-1, 1):
            bx, bz = _to_world(side, depth)
            world.set(bx, 72, bz, "minecraft:oak_fence")

    # Knee braces & 2 warm hanging lanterns strictly under oak fences
    for brace_off in (-3, 3):
        kx, kz = _to_world(brace_off, 0)
        world.set(kx, 72, kz, "minecraft:oak_fence")
        world.set(kx, 71, kz, "minecraft:lantern[hanging=true]")

    # Delicate 3-deep weathered/oxidized copper slab trellis curve overhead
    for span_off, ay, slab_st in arch_profile:
        for depth in (-1, 0, 1):
            ax, az = _to_world(span_off, depth)
            if depth == 0:
                world.set(ax, ay, az, slab_st)
            else:
                # Subtle oxidized/weathered alternation along outer trellis eaves
                eave_st = (
                    slab_st.replace("weathered_cut_copper", "oxidized_cut_copper")
                    if abs(span_off) in (1, 3)
                    else slab_st
                )
                world.set(ax, ay, az, eave_st)


def _place_streetlamp(world: SparseWorld, bx: int, bz: int, adx: int, adz: int) -> None:
    """Sleek unified streetlamp matching part_landscape.py (compact single slab hood)."""
    world.set(bx, PLAZA_Y, bz, "minecraft:smooth_sandstone")
    world.set(bx, PLAZA_Y + 1, bz, "minecraft:sandstone_wall")
    world.set(bx, PLAZA_Y + 2, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 3, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 4, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 5, bz, "minecraft:weathered_cut_copper_slab[type=bottom]")

    ax, az = bx + adx, bz + adz
    world.set(ax, PLAZA_Y + 4, az, "minecraft:oak_fence")
    world.set(ax, PLAZA_Y + 3, az, "minecraft:lantern[hanging=true]")


def _place_alcoves(world: SparseWorld) -> None:
    """Build 4 curved oak seating alcoves harmonizing with the sandstone mandala."""
    for alc in ALCOVES:
        seats = alc["seats"]
        pedestals = alc["pedestals"]
        for sx, sz, facing in seats:
            world.set(sx, PLAZA_Y, sz, "minecraft:smooth_sandstone")
            world.set(sx, PLAZA_Y + 1, sz, f"minecraft:oak_stairs[facing={facing},half=bottom,shape=straight]")
        mx, mz = alc["mat_center"]
        for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            px, pz = mx + dx, mz + dz
            if math.hypot(px - PLAZA_CX, pz - PLAZA_CZ) <= 19.8 and world.get(px, PLAZA_Y + 1, pz) == AIR:
                world.set(px, PLAZA_Y, pz, "minecraft:chiseled_sandstone" if (dx == 0 and dz == 0) else "minecraft:smooth_sandstone")
        for px, pz, top_block in pedestals:
            world.set(px, PLAZA_Y, pz, "minecraft:smooth_sandstone")
            world.set(px, PLAZA_Y + 1, pz, "minecraft:chiseled_sandstone")
            world.set(px, PLAZA_Y + 2, pz, top_block)


def _place_planters(world: SparseWorld) -> None:
    """Build 4 clean octagonal cherry-blossom planter gardens in the 4 outer quadrants."""
    wildflowers = (
        "minecraft:pink_petals[facing=north,flower_amount=3]",
        "minecraft:oxeye_daisy",
        "minecraft:pink_petals[facing=south,flower_amount=2]",
        "minecraft:azure_bluet",
    )
    for idx, (cx, cz) in enumerate(PLANTERS):
        # 5-block mossy center bed (+) rising gently to Y=67
        for ox, oz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            world.set(cx + ox, PLAZA_Y, cz + oz, "minecraft:moss_block")
            world.set(cx + ox, PLAZA_Y + 1, cz + oz, "minecraft:moss_block")
        # Clean chamfered octagonal sandstone curb corners
        for ox, oz in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            world.set(cx + ox, PLAZA_Y, cz + oz, "minecraft:smooth_sandstone")
            world.set(cx + ox, PLAZA_Y + 1, cz + oz, "minecraft:smooth_sandstone_slab[type=bottom]")
        # Pure cherry_leaves miniature blossom accent echoing the centerpiece tree
        world.set(cx, PLAZA_Y + 2, cz, "minecraft:cherry_leaves[persistent=true]")
        world.set(cx, PLAZA_Y + 3, cz, "minecraft:cherry_leaves[persistent=true]")
        for fi, (ox, oz) in enumerate(((1, 0), (-1, 0), (0, 1), (0, -1))):
            world.set(cx + ox, PLAZA_Y + 2, cz + oz, wildflowers[(fi + idx) % len(wildflowers)])


def build_main_platform(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the Suncrest Sanctuary Deluxe circular sunlit courtyard & cherry-blossom tree."""
    seed = painter.seed
    lamp_bases: Set[Tuple[int, int]] = {(lx, lz) for lx, lz, _, _ in STREETLAMPS}

    min_x = PLAZA_CX - PLAZA_RADIUS
    max_x = PLAZA_CX + PLAZA_RADIUS
    min_z = PLAZA_CZ - PLAZA_RADIUS
    max_z = PLAZA_CZ + PLAZA_RADIUS

    # 1. Clear courtyard bowl & build solid foundation + concentric radial paving
    for z in range(min_z, max_z + 1):
        dz = z - PLAZA_CZ
        for x in range(min_x, max_x + 1):
            dx = x - PLAZA_CX
            r = math.hypot(dx, dz)
            in_sw_apron = x <= 80 and 99 <= z <= 105
            in_s_apron = 93 <= x <= 99 and z == 118
            in_e_apron = 93 <= z <= 99 and x == 118
            if r > PLAZA_OUTER_R and not (in_sw_apron or in_s_apron or in_e_apron):
                continue

            for y in range(PLAZA_Y + 1, ZONE_BBOX[4] + 1):
                world.set(x, y, z, AIR)

            for y in range(FOUNDATION_Y, PLAZA_Y):
                world.set(x, y, z, _foundation_block(x, y, z, seed))

            world.set(x, PLAZA_Y, z, _paving_surface(x, z, dx, dz, r, seed))

    # 2. Low smooth curved sandstone-and-moss perimeter wall (18.0 <= r <= 19.2)
    for z in range(min_z, max_z + 1):
        dz = z - PLAZA_CZ
        for x in range(min_x, max_x + 1):
            dx = x - PLAZA_CX
            r = math.hypot(dx, dz)
            if not (WALL_INNER_R <= r <= PLAZA_OUTER_R):
                continue
            if _is_opening(x, z) or (x, z) in lamp_bases:
                continue
            world.set(x, PLAZA_Y + 1, z, _wall_block(x, z, seed))
            world.set(x, PLAZA_Y + 2, z, "minecraft:smooth_sandstone_slab[type=bottom]")

    # 3. Carved circular shrine basin & living Heritage Cherry-Blossom Sanctuary Tree
    _place_basin(world, seed)
    _place_heritage_tree(world, seed)

    # 4. Delicate copper-and-oak entry archways framing South & East openings
    _place_entry_archway(world, "south")
    _place_entry_archway(world, "east")

    # 5. 4 lush octagonal planter gardens, 4 curved oak seating alcoves & 8 streetlamps
    _place_planters(world)
    _place_alcoves(world)
    for lx, lz, adx, adz in STREETLAMPS:
        _place_streetlamp(world, lx, lz, adx, adz)

    # 6. Clear Main_Spawn and South arrival sightline (X=94..98, Z=100..118, Y=67..72)
    for y in range(67, 73):
        for z in range(100, 119):
            for x in range(94, 99):
                world.set(x, y, z, AIR)
    sx, sy, sz = MAIN_SPAWN_POS
    world.set(sx, sy - 1, sz, "minecraft:chiseled_sandstone")
    world.set(sx, sy, sz, AIR)
    world.set(sx, sy + 1, sz, AIR)

    # 7. Register zone & Main_Spawn marker
    world.add_zone(
        "Main_Spawn_Platform",
        "spawn_plaza",
        ZONE_BBOX,
        metadata={
            "style": "deluxe_circular_cherry_sanctuary",
            "radius": PLAZA_RADIUS,
            "floor_y": PLAZA_Y,
            "center": [PLAZA_CX, PLAZA_Y, PLAZA_CZ],
        },
    )
    world.add_marker(
        Marker(
            name="Main_Spawn",
            kind="spawn",
            pos=MAIN_SPAWN_POS,
            anchor_mode="standing_air",
            facing_yaw=MAIN_SPAWN_YAW,
            min_clearance_radius=2.0,
            metadata={"zone": "Main_Spawn_Platform"},
        ),
        validate=True,
    )

    return {
        "bbox": list(ZONE_BBOX),
        "centerpiece_center": [PLAZA_CX, PLAZA_Y + 1, PLAZA_CZ],
        "plaza_lamps": len(STREETLAMPS),
        "style": "deluxe_circular_cherry_sanctuary",
    }
