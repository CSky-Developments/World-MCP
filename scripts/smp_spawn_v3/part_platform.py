"""Suncrest Grove Courtyard & Heritage Sanctuary Tree (SMP Spawn v3).

Completely fresh circular sunlit courtyard (R=18, floor Y=66) built around a
living cherry-oak Heritage Sanctuary Tree set in a glowing carved garden basin,
framed by concentric sandstone/calcite/oak radial paving, crisp N/S/E cardinal
promenades, a sweeping curved SW promenade toward the AFK Spring Amphitheater,
a low curved sandstone-and-moss perimeter wall with 8 unified sandstone/oak
streetlamps, 4 curved oak seating alcoves, and 4 rounded wildflower planters.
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
)

# Courtyard geometry constants
PLAZA_OUTER_R = 18.2
FOUNDATION_Y = 60
BASIN_OUTER_R = 4.3
BASIN_WATER_OUTER_R = 3.2
BASIN_ISLAND_R = 1.5
CANOPY_MAX_Y = 80
ZONE_BBOX: Tuple[int, int, int, int, int, int] = (62, 60, 62, 98, 82, 98)

# 8 unified warm sandstone-and-oak streetlamps:
# (base_x, base_z, arm_dx, arm_dz) — arm extends 1 block inward at Y=71 holding lantern[hanging=true] at Y=70
STREETLAMPS: Tuple[Tuple[int, int, int, int], ...] = (
    # North sweeping Cloister opening
    (68, 68, 1, 0),
    (92, 68, -1, 0),
    # South arrival opening
    (76, 96, 1, 0),
    (84, 96, -1, 0),
    # East meadow/lake trail opening
    (96, 76, 0, 1),
    (96, 84, 0, -1),
    # South-West AFK Amphitheater opening (Z=82..88, X<=66)
    (64, 81, 0, 1),
    (66, 89, 0, -1),
)

# 4 compact rounded planter beds nestled symmetrically in the 4 outer quadrants
PLANTERS: Tuple[Tuple[int, int, str], ...] = (
    (87, 73, "minecraft:flowering_azalea"),  # NE
    (73, 73, "minecraft:azalea"),            # NW
    (87, 87, "minecraft:azalea"),            # SE
    (73, 87, "minecraft:flowering_azalea"),  # SW
)

# 4 curved oak seating alcoves tucked smoothly inside the perimeter arc
# Each alcove defines:
#   seats: list of (x, z, stair_facing) — stair back faces the outer wall
#   pedestals: list of (x, z, top_block) — sandstone plinths holding lantern or potted flower
ALCOVES: Tuple[Dict[str, object], ...] = (
    {
        "name": "NE",
        "seats": [
            (89, 69, "north"),
            (90, 69, "north"),
            (91, 70, "east"),
            (92, 71, "east"),
        ],
        "pedestals": [
            (88, 69, "minecraft:lantern[hanging=false]"),
            (92, 72, "minecraft:potted_oxeye_daisy"),
        ],
        "mat_center": (90, 71),
    },
    {
        "name": "NW",
        "seats": [
            (71, 69, "north"),
            (70, 69, "north"),
            (69, 70, "west"),
            (68, 71, "west"),
        ],
        "pedestals": [
            (72, 69, "minecraft:potted_oxeye_daisy"),
            (68, 72, "minecraft:lantern[hanging=false]"),
        ],
        "mat_center": (70, 71),
    },
    {
        "name": "SE",
        "seats": [
            (92, 88, "east"),
            (91, 89, "east"),
            (90, 90, "south"),
            (89, 91, "south"),
        ],
        "pedestals": [
            (92, 87, "minecraft:lantern[hanging=false]"),
            (88, 91, "minecraft:potted_oxeye_daisy"),
        ],
        "mat_center": (90, 89),
    },
    {
        "name": "S_EDGE",
        "seats": [
            (72, 93, "south"),
            (71, 93, "south"),
            (70, 92, "west"),
            (69, 91, "west"),
        ],
        "pedestals": [
            (73, 93, "minecraft:potted_oxeye_daisy"),
            (69, 90, "minecraft:lantern[hanging=false]"),
        ],
        "mat_center": (71, 91),
    },
)


def _is_opening(x: int, z: int) -> bool:
    """Return True if (x, z) lies inside one of the 4 flush courtyard rim openings."""
    if z < 68 and 67 <= x <= 93:
        return True  # North sweeping Cloister opening
    if 77 <= x <= 83 and z >= 95:
        return True  # South arrival opening
    if 77 <= z <= 83 and x >= 95:
        return True  # East meadow/lake trail opening
    if 82 <= z <= 88 and x <= 66:
        return True  # South-West AFK Amphitheater opening
    return False


def _sw_curve_z(x: int) -> float:
    """Smoothstep centerline Z for the gentle SW curved promenade to the AFK Spring."""
    t = max(0.0, min(1.0, (76.0 - float(x)) / 12.0))
    t_s = t * t * (3.0 - 2.0 * t)
    return 80.0 + 5.0 * t_s


def _foundation_block(x: int, y: int, z: int, seed: int) -> str:
    n = blob_noise_3d_hash(x, y, z, scale=5.5, seed=seed + 19)
    if y <= FOUNDATION_Y + 1:
        if n < 0.30:
            return "minecraft:mossy_stone_bricks"
        if n < 0.62:
            return "minecraft:stone_bricks"
        return "minecraft:andesite"
    if y == PLAZA_Y - 1:
        return "minecraft:smooth_stone" if n < 0.68 else "minecraft:stone_bricks"
    if n < 0.55:
        return "minecraft:stone_bricks"
    if n < 0.85:
        return "minecraft:smooth_stone"
    return "minecraft:andesite"


def _field_paving_block(x: int, z: int, r: float, seed: int) -> str:
    """Cohesive sunlit courtyard field paving (3-6 block smooth patches, zero confetti)."""
    n1 = blob_noise_3d_hash(x, 0, z, scale=5.8, seed=seed + 41)
    n2 = blob_noise_3d_hash(x, 2, z, scale=3.6, seed=seed + 73)
    v = n1 * 0.72 + n2 * 0.28
    # Subtle organic mossiness strictly hugging the outer rim or garden basin edge
    if (r > 15.6 or r < 5.3) and v > 0.72:
        return "minecraft:mossy_stone_bricks"
    if v < 0.48:
        return "minecraft:smooth_sandstone"
    if v < 0.72:
        return "minecraft:smooth_stone"
    if v < 0.90:
        return "minecraft:stone_bricks"
    return "minecraft:andesite"


def _paving_surface(x: int, z: int, dx: int, dz: int, r: float, seed: int) -> str:
    """Concentric radial paving + crisp N/S/E cardinal stripes + smooth SW curved path."""
    # Gentle SW curved path connecting the inner ring directly to Z=83..87, X<=65
    if dx < 0 and r > BASIN_OUTER_R and x <= 76:
        cz = _sw_curve_z(x)
        sw_d = abs(float(z) - cz)
        if sw_d <= 0.62:
            return "minecraft:calcite"
        if sw_d <= 1.68:
            return "minecraft:polished_andesite"
        if sw_d <= 2.25:
            return "minecraft:smooth_stone" if r > 12.2 else "minecraft:smooth_sandstone"

    # Main_Spawn arrival medallion (subtle compass focal point at (80, 66, 94))
    sp_dx = x - MAIN_SPAWN_POS[0]
    sp_dz = z - MAIN_SPAWN_POS[2]
    if sp_dx == 0 and sp_dz == 0:
        return "minecraft:calcite"
    if abs(sp_dx) + abs(sp_dz) == 1:
        return "minecraft:weathered_cut_copper"
    if abs(sp_dx) <= 1 and abs(sp_dz) <= 1:
        return "minecraft:smooth_sandstone"

    # Crisp N / S / E cardinal walkways guiding sightlines
    on_n = dz < 0 and r > BASIN_OUTER_R and abs(dx) <= 2
    on_s = dz > 0 and r > BASIN_OUTER_R and abs(dx) <= 2
    on_e = dx > 0 and r > BASIN_OUTER_R and abs(dz) <= 2
    if on_n or on_s:
        if dx == 0:
            # Subtle weathered copper compass ticks at ring intersections
            if 12.4 <= r <= 13.2 or 5.3 <= r <= 6.1:
                return "minecraft:weathered_cut_copper"
            return "minecraft:calcite"
        if abs(dx) == 1:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_stone" if (12.2 <= r <= 13.4 or r >= 16.8) else "minecraft:stone_bricks"
    if on_e:
        if dz == 0:
            if 12.4 <= r <= 13.2 or 5.3 <= r <= 6.1:
                return "minecraft:weathered_cut_copper"
            return "minecraft:calcite"
        if abs(dz) == 1:
            return "minecraft:polished_andesite"
        return "minecraft:smooth_stone" if (12.2 <= r <= 13.4 or r >= 16.8) else "minecraft:stone_bricks"

    # Outer perimeter ring (16.8 <= r <= 18.2): smooth_stone + stone_bricks coping
    if 16.8 <= r <= PLAZA_OUTER_R:
        n = blob_noise_3d_hash(x, 1, z, scale=4.8, seed=seed + 107)
        if r >= 17.65 and n > 0.72:
            return "minecraft:mossy_stone_bricks"
        return "minecraft:smooth_stone" if n < 0.56 else "minecraft:stone_bricks"

    # Crisp bright calcite + smooth_sandstone accent ring (12.2 <= r <= 13.4)
    if 12.2 <= r <= 13.4:
        if 12.30 <= r <= 13.30:
            return "minecraft:calcite"
        return "minecraft:smooth_sandstone"

    # Inner sanctuary ring (5.2 <= r <= 6.2): continuous warm oak_planks + birch highlights
    if 5.15 <= r <= 6.25:
        n = blob_noise_3d_hash(x, 0, z, scale=4.2, seed=seed + 151)
        return "minecraft:oak_planks" if n < 0.74 else "minecraft:birch_planks"

    # Soft sandstone collar directly hugging the basin rim
    if BASIN_OUTER_R < r < 5.2:
        n = blob_noise_3d_hash(x, 0, z, scale=3.8, seed=seed + 163)
        return "minecraft:smooth_sandstone" if n < 0.75 else "minecraft:stone_bricks"

    return _field_paving_block(x, z, r, seed)


def _wall_block(x: int, z: int, seed: int) -> str:
    n = blob_noise_3d_hash(x, PLAZA_Y + 1, z, scale=4.6, seed=seed + 211)
    if n < 0.48:
        return "minecraft:smooth_sandstone"
    if n < 0.78:
        return "minecraft:stone_bricks"
    return "minecraft:mossy_stone_bricks"


def _place_basin(world: SparseWorld, seed: int) -> None:
    """Build the carved circular stone-and-moss garden water basin (r <= 4.3)."""
    froglight_offsets: Set[Tuple[int, int]] = {
        (2, 0), (-2, 0), (0, 2), (0, -2),
        (2, 2), (-2, 2), (2, -2), (-2, -2),
    }
    lily_offsets: Set[Tuple[int, int]] = {(2, -1), (-2, 1), (1, 2)}

    for dz in range(-5, 6):
        for dx in range(-5, 6):
            r = math.hypot(dx, dz)
            if r > BASIN_OUTER_R:
                continue
            x = PLAZA_CX + dx
            z = PLAZA_CZ + dz

            if r > BASIN_WATER_OUTER_R:
                # Solid carved sandstone / mossy-stone rim
                n = blob_noise_3d_hash(x, PLAZA_Y, z, scale=3.4, seed=seed + 241)
                base_mat = (
                    "minecraft:smooth_sandstone"
                    if n < 0.52
                    else ("minecraft:stone_bricks" if n < 0.80 else "minecraft:mossy_stone_bricks")
                )
                world.set(x, PLAZA_Y, z, base_mat)
                is_pedestal = abs(dx) == 3 and abs(dz) == 3
                if is_pedestal:
                    world.set(x, PLAZA_Y + 1, z, "minecraft:chiseled_sandstone")
                    world.set(x, PLAZA_Y + 2, z, "minecraft:lantern[hanging=false]")
                elif abs(dx) <= 1 or abs(dz) <= 1:
                    # Smooth low curved seating ledges along the 4 cardinal sides
                    slab = (
                        "minecraft:smooth_sandstone_slab[type=bottom]"
                        if n < 0.65
                        else "minecraft:stone_brick_slab[type=bottom]"
                    )
                    world.set(x, PLAZA_Y + 1, z, slab)
                else:
                    world.set(x, PLAZA_Y + 1, z, base_mat)
                    if n > 0.78:
                        world.set(x, PLAZA_Y + 2, z, "minecraft:moss_carpet")
            elif r >= BASIN_ISLAND_R:
                # Shallow crystal water moat (recessed bed Y=65, calm source water Y=66)
                if (dx, dz) in froglight_offsets:
                    world.set(x, PLAZA_Y - 1, z, "minecraft:ochre_froglight[axis=y]")
                else:
                    n = blob_noise_3d_hash(x, PLAZA_Y - 1, z, scale=2.8, seed=seed + 271)
                    bed = (
                        "minecraft:moss_block"
                        if n < 0.55
                        else ("minecraft:rooted_dirt" if n < 0.78 else "minecraft:smooth_stone")
                    )
                    world.set(x, PLAZA_Y - 1, z, bed)
                world.set(x, PLAZA_Y, z, "minecraft:water[level=0]")
                if (dx, dz) in lily_offsets:
                    world.set(x, PLAZA_Y + 1, z, "minecraft:lily_pad")
            else:
                # Central mossy mound island (r < 1.5)
                world.set(x, PLAZA_Y - 1, z, "minecraft:rooted_dirt")
                is_cardinal_edge = (abs(dx) + abs(dz)) == 1
                if dx == 0 and dz == 0:
                    world.set(x, PLAZA_Y, z, "minecraft:rooted_dirt")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:oak_wood[axis=y]")
                elif is_cardinal_edge:
                    world.set(x, PLAZA_Y, z, "minecraft:moss_block")
                    world.set(x, PLAZA_Y + 1, z, "minecraft:grass_block[snowy=false]" if (dx + dz) > 0 else "minecraft:moss_block")
                else:
                    world.set(x, PLAZA_Y, z, "minecraft:moss_block")
                    if (dx, dz) == (-1, -1):
                        world.set(x, PLAZA_Y + 1, z, "minecraft:pink_petals[facing=south,flower_amount=3]")
                    elif (dx, dz) == (1, 1):
                        world.set(x, PLAZA_Y + 1, z, "minecraft:pink_petals[facing=north,flower_amount=3]")
                    elif (dx, dz) == (1, -1):
                        world.set(x, PLAZA_Y + 1, z, "minecraft:oxeye_daisy")
                    else:
                        world.set(x, PLAZA_Y + 1, z, "minecraft:azure_bluet")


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
    steps = max(2, int(math.ceil(dist * 2.0)))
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
        mat = mat_primary if t < 0.72 else mat_accent
        world.set(bx, by, bz, f"{mat}[axis={axis}]")
        placed_wood.add((bx, by, bz))
        coords.append((bx, by, bz))
    return coords


def _place_leaf_cluster(
    world: SparseWorld,
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    seed: int,
    protected_wood: Set[Tuple[int, int, int]],
    min_y: int = 73,
    max_y: int = CANOPY_MAX_Y,
    blossom_bias: float = 0.0,
) -> None:
    """Place a cohesive organic blooming cherry-oak foliage cluster (zero confetti!)."""
    ix0, ix1 = int(math.floor(cx - rx - 0.5)), int(math.ceil(cx + rx + 0.5))
    iy0, iy1 = max(min_y, int(math.floor(cy - ry - 0.5))), min(max_y, int(math.ceil(cy + ry + 0.5)))
    iz0, iz1 = int(math.floor(cz - rz - 0.5)), int(math.ceil(cz + rz + 0.5))

    for y in range(iy0, iy1 + 1):
        for z in range(iz0, iz1 + 1):
            for x in range(ix0, ix1 + 1):
                if (x, y, z) in protected_wood:
                    continue
                if math.hypot(x - PLAZA_CX, z - PLAZA_CZ) > 6.85:
                    continue
                nx = (x - cx) / max(0.6, rx)
                ny = (y - cy) / max(0.6, ry)
                nz = (z - cz) / max(0.6, rz)
                # Subtle coherent warping for airy natural silhouette
                warp = (blob_noise_3d_hash(x, y, z, scale=2.7, seed=seed + 311) - 0.5) * 0.42
                d = nx * nx + ny * ny + nz * nz + warp
                if d > 1.0:
                    continue
                # Create airy sunlit gaps along the extreme outer fringe only
                edge_n = blob_noise_3d_hash(x, y + 3, z, scale=2.1, seed=seed + 353)
                if d > 0.78 and edge_n < 0.24:
                    continue

                # Cohesive species blending: cherry sunlit top/tips, flowering azalea mid-belt,
                # oak & deep emerald azalea shaded underside
                cluster_n = blob_noise_3d_hash(x, y, z, scale=3.3, seed=seed + 389)
                h_norm = (y - 73.0) / max(1.0, float(max_y - 73))
                score = cluster_n * 0.56 + h_norm * 0.40 + blossom_bias
                if score > 0.72:
                    leaf = "minecraft:cherry_leaves[persistent=true]"
                elif score > 0.50:
                    leaf = "minecraft:flowering_azalea_leaves[persistent=true]"
                elif score > 0.28:
                    leaf = "minecraft:oak_leaves[persistent=true]"
                else:
                    leaf = "minecraft:azalea_leaves[persistent=true]"

                cur = world.get(x, y, z)
                if cur == AIR or ("leaves" in cur and score > 0.62):
                    world.set(x, y, z, leaf)


def _place_heritage_tree(world: SparseWorld, seed: int) -> int:
    """Hand-sculpt the airy Cherry-Oak Heritage Sanctuary Tree rising from (80, 67, 80)."""
    cx, cz = PLAZA_CX, PLAZA_CZ
    wood_blocks: Set[Tuple[int, int, int]] = set()

    # Gnarled flared base roots anchored tightly into the mossy island at Y=67
    # Eye-level Y=69..71 stays strictly 1x1 so North Cloister sightline is OPEN 360°.
    world.set(cx, 67, cz, "minecraft:oak_wood[axis=y]")
    wood_blocks.add((cx, 67, cz))
    for rx, rz, axis in ((1, 0, "x"), (-1, 0, "x"), (0, 1, "z"), (0, -1, "z")):
        world.set(cx + rx, 67, cz + rz, f"minecraft:oak_wood[axis={axis}]")
        wood_blocks.add((cx + rx, 67, cz + rz))
    # Subtle island wildflowers right around the gnarled root spurs
    world.set(cx + 1, 68, cz, "minecraft:pink_petals[facing=west,flower_amount=2]")
    world.set(cx - 1, 68, cz, "minecraft:oxeye_daisy")
    world.set(cx, 68, cz + 1, "minecraft:moss_carpet")
    world.set(cx, 68, cz - 1, "minecraft:pink_petals[facing=south,flower_amount=2]")

    # Slim graceful trunk Y=68..72 (1x1 across Y=68..71 for crisp open sightlines)
    trunk_mats = (
        (68, "minecraft:oak_wood[axis=y]"),
        (69, "minecraft:stripped_oak_log[axis=y]"),
        (70, "minecraft:stripped_oak_log[axis=y]"),
        (71, "minecraft:stripped_oak_log[axis=y]"),
        (72, "minecraft:stripped_oak_log[axis=y]"),
    )
    for y, mat in trunk_mats:
        world.set(cx, y, cz, mat)
        wood_blocks.add((cx, y, cz))

    # 5 gracefully forked angled upper limbs (Y=72..76) reaching out 3.8..4.8 blocks
    # Slightly asymmetric angles create a true living silhouette instead of a rigid cross.
    limb_specs = [
        # (angle_deg, reach, start_y, end_y, blossom_bias)
        (34.0, 4.5, 72.0, 75.6, 0.08),   # SE-E
        (124.0, 4.3, 72.0, 75.8, 0.14),  # SW
        (206.0, 4.7, 72.0, 75.2, 0.06),  # W-NW
        (274.0, 4.1, 72.2, 76.2, 0.18),  # N (slightly lifted toward Cloister vista)
        (332.0, 4.4, 72.0, 75.5, 0.12),  # NE
    ]
    limb_paths: List[List[Tuple[int, int, int]]] = []
    limb_tips: List[Tuple[float, float, float, float]] = []
    for ang_deg, reach, y0, y1, bias in limb_specs:
        ang = math.radians(ang_deg)
        tx = cx + math.cos(ang) * reach
        tz = cz + math.sin(ang) * reach
        mx = cx + math.cos(ang) * (reach * 0.48)
        mz = cz + math.sin(ang) * (reach * 0.48)
        my = y0 + (y1 - y0) * 0.42
        seg1 = _place_wood_segment(
            world,
            (float(cx), y0, float(cz)),
            (mx, my, mz),
            "minecraft:stripped_oak_log",
            "minecraft:oak_wood",
            wood_blocks,
        )
        seg2 = _place_wood_segment(
            world,
            (mx, my, mz),
            (tx, y1, tz),
            "minecraft:oak_wood",
            "minecraft:oak_wood",
            wood_blocks,
        )
        limb_paths.append(seg1 + seg2)
        limb_tips.append((tx, y1, tz, bias))

        # Delicate secondary upward twig for visual richness from below
        twig_ang = ang + math.radians(24.0 if ang_deg < 180.0 else -24.0)
        ttx = mx + math.cos(twig_ang) * 2.1
        ttz = mz + math.sin(twig_ang) * 2.1
        _place_wood_segment(
            world,
            (mx, my, mz),
            (ttx, my + 2.3, ttz),
            "minecraft:oak_wood",
            "minecraft:oak_wood",
            wood_blocks,
        )

    # Central ascending crown leader curving delicately upward to Y=76
    leader_end = (cx + 0.4, 76.4, cz - 0.3)
    _place_wood_segment(
        world,
        (float(cx), 72.0, float(cz)),
        leader_end,
        "minecraft:stripped_oak_log",
        "minecraft:oak_wood",
        wood_blocks,
    )

    # Multi-layered airy blooming canopy clusters (Y=73..80, radius ~5.5..6.8)
    # 1. Lush shaded lower-mid canopy collar wrapping the primary fork
    _place_leaf_cluster(world, cx, 74.2, cz, 3.8, 1.9, 3.8, seed + 1, wood_blocks, min_y=73, max_y=78, blossom_bias=-0.22)

    # 2. Billowing branch-tip blossom lobes
    for idx, (tx, ty, tz, bias) in enumerate(limb_tips):
        _place_leaf_cluster(
            world,
            tx,
            ty + 0.5,
            tz,
            2.65,
            2.05,
            2.65,
            seed + 17 + idx * 13,
            wood_blocks,
            min_y=73,
            max_y=79,
            blossom_bias=bias,
        )

    # 3. Sweeping sunlit cherry-crowned dome cap
    _place_leaf_cluster(
        world,
        leader_end[0],
        77.5,
        leader_end[2],
        3.9,
        2.1,
        3.9,
        seed + 99,
        wood_blocks,
        min_y=75,
        max_y=CANOPY_MAX_Y,
        blossom_bias=0.16,
    )
    _place_leaf_cluster(
        world,
        cx - 0.5,
        78.8,
        cz + 0.3,
        2.5,
        1.6,
        2.5,
        seed + 123,
        wood_blocks,
        min_y=77,
        max_y=CANOPY_MAX_Y,
        blossom_bias=0.28,
    )

    # 4. Delicate trailing blossom tips around the outer skirt (kept high at Y=72)
    for idx, (tx, ty, tz, _) in enumerate(limb_tips):
        vx, vz = tx - cx, tz - cz
        vlen = max(1e-6, math.hypot(vx, vz))
        px = int(round(tx + (vx / vlen) * 0.9))
        pz = int(round(tz + (vz / vlen) * 0.9))
        if world.get(px, 73, pz) != AIR and world.get(px, 72, pz) == AIR:
            tip_leaf = (
                "minecraft:cherry_leaves[persistent=true]"
                if idx % 2 == 0
                else "minecraft:flowering_azalea_leaves[persistent=true]"
            )
            world.set(px, 72, pz, tip_leaf)

    # 5. Strictly 4 warm lanterns hanging on iron_chain[axis=y] directly beneath solid branch wood!
    hanging_count = 0
    chosen_indices = (0, 1, 3, 4)  # Balanced around 360° (SE, SW, N, NE)
    for li in chosen_indices:
        candidates = [
            p for p in limb_paths[li]
            if 2.1 <= math.hypot(p[0] - cx, p[2] - cz) <= 3.7 and 73 <= p[1] <= 76
        ]
        if not candidates:
            continue
        # Pick the mid-branch wood node for natural lantern spacing
        bx, by, bz = candidates[len(candidates) // 2]
        # Verify solid wood support exists directly above the top chain
        anchor_y = by
        while anchor_y > 72 and (bx, anchor_y - 1, bz) in wood_blocks:
            anchor_y -= 1
        chain_y = anchor_y - 1
        lantern_y = anchor_y - 2
        if lantern_y < 70:
            continue
        world.set(bx, chain_y, bz, "minecraft:iron_chain[axis=y]")
        world.set(bx, lantern_y, bz, "minecraft:lantern[hanging=true]")
        # Ensure clean visual clearance right beneath the hanging lantern
        if world.get(bx, lantern_y - 1, bz).startswith("minecraft:") and "leaves" in world.get(bx, lantern_y - 1, bz):
            world.set(bx, lantern_y - 1, bz, AIR)
        hanging_count += 1

    return hanging_count


def _place_streetlamp(world: SparseWorld, bx: int, bz: int, adx: int, adz: int) -> None:
    """Sleek sunlit sandstone-and-oak streetlamp with thin fence arm, copper cap & hanging lantern."""
    world.set(bx, PLAZA_Y, bz, "minecraft:smooth_sandstone")
    world.set(bx, PLAZA_Y + 1, bz, "minecraft:sandstone_wall")
    world.set(bx, PLAZA_Y + 2, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 3, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 4, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 5, bz, "minecraft:oak_fence")
    world.set(bx, PLAZA_Y + 6, bz, "minecraft:weathered_cut_copper_slab[type=bottom]")

    ax, az = bx + adx, bz + adz
    world.set(ax, PLAZA_Y + 5, az, "minecraft:oak_fence")
    world.set(ax, PLAZA_Y + 4, az, "minecraft:lantern[hanging=true]")


def _place_alcoves(world: SparseWorld) -> None:
    """Build 4 curved oak seating alcoves with birch inlays, potted daisies & pedestal lanterns."""
    for alc in ALCOVES:
        seats = alc["seats"]
        pedestals = alc["pedestals"]
        for sx, sz, facing in seats:
            world.set(sx, PLAZA_Y, sz, "minecraft:birch_planks")
            world.set(sx, PLAZA_Y + 1, sz, f"minecraft:oak_stairs[facing={facing},half=bottom,shape=straight]")
        # Warm birch floor mat nestled directly in front of each alcove
        mx, mz = alc["mat_center"]
        for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            px, pz = mx + dx, mz + dz
            if math.hypot(px - PLAZA_CX, pz - PLAZA_CZ) <= 16.5 and world.get(px, PLAZA_Y + 1, pz) == AIR:
                world.set(px, PLAZA_Y, pz, "minecraft:birch_planks" if (dx == 0 and dz == 0) else "minecraft:oak_planks")
        for px, pz, top_block in pedestals:
            world.set(px, PLAZA_Y, pz, "minecraft:smooth_sandstone")
            world.set(px, PLAZA_Y + 1, pz, "minecraft:chiseled_sandstone")
            world.set(px, PLAZA_Y + 2, pz, top_block)


def _place_planters(world: SparseWorld) -> None:
    """Build 4 lush blooming sandstone-and-azalea planter beds in the outer quadrants."""
    wildflower_ring = (
        "minecraft:poppy",
        "minecraft:dandelion",
        "minecraft:cornflower",
        "minecraft:oxeye_daisy",
    )
    for idx, (cx, cz, _shrub) in enumerate(PLANTERS):
        # 5-block mossy center bed (+) at Y=67 grounded over solid moss at Y=66
        for ox, oz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            world.set(cx + ox, PLAZA_Y, cz + oz, "minecraft:moss_block")
            world.set(cx + ox, PLAZA_Y + 1, cz + oz, "minecraft:moss_block")
        # 4 rounded sandstone slab corners forming a crisp octagonal curb
        for ox, oz in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            world.set(cx + ox, PLAZA_Y, cz + oz, "minecraft:smooth_sandstone")
            world.set(cx + ox, PLAZA_Y + 1, cz + oz, "minecraft:smooth_sandstone_slab[type=bottom]")
        # Keep a slim, cohesive sandstone lantern post clear of the 2-block-tall flowering bushes
        world.set(cx + 0, PLAZA_Y + 2, cz + 0, "minecraft:flowering_azalea_leaves[persistent=true]")
        world.set(cx + 0, PLAZA_Y + 3, cz + 0, "minecraft:flowering_azalea_leaves[persistent=true]" if idx % 2 == 0 else "minecraft:cherry_leaves[persistent=true]")
        for fi, (ox, oz) in enumerate(((1, 0), (-1, 0), (0, 1), (0, -1))):
            world.set(cx + ox, PLAZA_Y + 2, cz + oz, wildflower_ring[(fi + idx) % len(wildflower_ring)])


def build_main_platform(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the circular sunlit Suncrest Grove courtyard and Heritage Sanctuary Tree."""
    seed = painter.seed
    lamp_bases: Set[Tuple[int, int]] = {(lx, lz) for lx, lz, _, _ in STREETLAMPS}

    # 1. Clear courtyard airspace & lay solid foundation + concentric radial paving
    min_x = PLAZA_CX - PLAZA_RADIUS
    max_x = PLAZA_CX + PLAZA_RADIUS
    min_z = PLAZA_CZ - PLAZA_RADIUS
    max_z = PLAZA_CZ + PLAZA_RADIUS

    for z in range(min_z, max_z + 1):
        dz = z - PLAZA_CZ
        for x in range(min_x, max_x + 1):
            dx = x - PLAZA_CX
            r = math.hypot(dx, dz)
            if r > PLAZA_OUTER_R:
                continue

            # Clear stale terrain/foliage inside the sunlit courtyard bowl
            for y in range(PLAZA_Y + 1, ZONE_BBOX[4] + 1):
                world.set(x, y, z, AIR)

            # Grounded solid stone foundation down to Y=60
            for y in range(FOUNDATION_Y, PLAZA_Y):
                world.set(x, y, z, _foundation_block(x, y, z, seed))

            # Concentric radial paving + cardinal walkways + curved SW path
            world.set(x, PLAZA_Y, z, _paving_surface(x, z, dx, dz, r, seed))

    # 2. Low curved sandstone-and-moss perimeter wall (smooth continuous slab coping)
    for z in range(min_z, max_z + 1):
        dz = z - PLAZA_CZ
        for x in range(min_x, max_x + 1):
            dx = x - PLAZA_CX
            r = math.hypot(dx, dz)
            if not (17.2 <= r <= PLAZA_OUTER_R):
                continue
            if _is_opening(x, z) or (x, z) in lamp_bases:
                continue
            world.set(x, PLAZA_Y + 1, z, _wall_block(x, z, seed))
            world.set(x, PLAZA_Y + 2, z, "minecraft:smooth_sandstone_slab[type=bottom]")

    # 3. Carved circular garden water basin & living Heritage Cherry-Oak Sanctuary Tree
    _place_basin(world, seed)
    _place_heritage_tree(world, seed)

    # 4. 4 rounded wildflower planters, 4 curved oak seating alcoves, and 8 streetlamps
    _place_planters(world)
    _place_alcoves(world)
    for lx, lz, adx, adz in STREETLAMPS:
        _place_streetlamp(world, lx, lz, adx, adz)

    # 5. Explicitly clear Main_Spawn and South arrival sightline (X=78..82, Z=86..97, Y=67..71)
    for y in range(67, 72):
        for z in range(86, 98):
            for x in range(78, 83):
                world.set(x, y, z, AIR)
    # Double-check Main_Spawn pad itself stays solid & unobstructed
    sx, sy, sz = MAIN_SPAWN_POS
    world.set(sx, sy - 1, sz, "minecraft:calcite")
    world.set(sx, sy, sz, AIR)
    world.set(sx, sy + 1, sz, AIR)

    # 6. Register zone and Main_Spawn marker
    world.add_zone(
        "Main_Spawn_Platform",
        "spawn_plaza",
        ZONE_BBOX,
        metadata={
            "style": "circular_heritage_tree",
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
        "style": "circular_heritage_tree",
    }
