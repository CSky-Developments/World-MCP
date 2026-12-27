"""Landscape, gentle survival meadow terrain, trails, and organic dressing for Private SMP Spawn."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash, domain_warp_2d, fbm_2d, value_noise_2d
from world_mcp.organics import place_boulder, place_custom_tree
from world_mcp.sparse_world import AIR, SparseWorld
from world_mcp.terrain import (
    TerrainData,
    apply_road_spline,
    catmull_rom_spline,
    compute_slope_deg,
    grade_site_pad,
    thermal_erosion,
)

# ---------------------------------------------------------------------------
# Shared Coordinate Contract
# ---------------------------------------------------------------------------
PLAZA_Y = 64
NPC_TERRACE_Y = 65
AFK_FLOOR_Y = 60
WATER_LEVEL = 50  # Safely below AFK pit floor (Y=60) so zero accidental flooding.

PLAZA_CENTER = (64, 64)
NPC_CENTER = (64, 40)
AFK_CENTER = (38, 68)

# Strict exclusion rectangles (inclusive x0, z0, x1, z1)
EXCL_SPAWN_PLAZA = (45, 45, 83, 83)
EXCL_NPC_AREA = (53, 32, 75, 47)
EXCL_AFK_PIT_STAIRS = (28, 58, 51, 78)
EXCL_SOUTH_SIGHTLINE = (58, 74, 70, 96)

STRICT_EXCLUSION_RECTS: Tuple[Tuple[int, int, int, int], ...] = (
    EXCL_SPAWN_PLAZA,
    EXCL_NPC_AREA,
    EXCL_AFK_PIT_STAIRS,
    EXCL_SOUTH_SIGHTLINE,
)

# Winding wilderness exit trails (Catmull-Rom phantom endpoints snap cleanly to plaza edge & border)
SOUTH_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (64.0, 76.0),
    (64.0, 82.0),
    (63.6, 90.0),
    (65.2, 99.0),
    (63.2, 109.0),
    (61.8, 118.0),
    (63.0, 127.0),
    (63.5, 132.0),
)

EAST_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (76.0, 64.0),
    (82.0, 64.0),
    (89.0, 63.4),
    (98.0, 65.2),
    (108.0, 66.4),
    (118.0, 64.5),
    (127.0, 63.0),
    (132.0, 62.5),
)

# Hand-composed survival meadow tree layout (14 trees: 6 oak, 6 spruce, 2 cherry accents)
# Kept >= 8 blocks clear of NPC pavilion (X=54..74, Z=34..45) and inside [12..115]
# Format: (x, z, species, scale, seed)
TREE_SPECS: Tuple[Tuple[int, int, str, float, int], ...] = (
    # North-West framing grove (behind AFK pit & left flank of NPC terrace)
    (22, 24, "spruce", 0.68, 1101),
    (36, 22, "spruce", 0.64, 1103),
    (42, 31, "oak", 0.64, 1107),
    (24, 42, "oak", 0.66, 1113),
    (17, 68, "spruce", 0.66, 1117),
    # North-East framing grove (right flank of NPC terrace & meadow)
    (86, 22, "spruce", 0.64, 1203),
    (100, 28, "oak", 0.65, 1207),
    (93, 40, "cherry", 0.65, 1213),
    (108, 46, "spruce", 0.64, 1217),
    # South-West meadow pocket
    (24, 88, "oak", 0.65, 1301),
    (38, 92, "cherry", 0.64, 1307),
    (48, 108, "spruce", 0.64, 1313),
    # South-East meadow pocket
    (96, 84, "oak", 0.66, 1401),
    (84, 104, "oak", 0.64, 1407),
)

# Small mossy boulder accents: (x, z, radius, seed)
BOULDER_SPECS: Tuple[Tuple[int, int, float, int], ...] = (
    (28, 30, 2.0, 2101),
    (46, 22, 1.7, 2107),
    (82, 20, 2.1, 2113),
    (104, 36, 1.8, 2119),
    (21, 55, 1.9, 2129),
    (92, 54, 1.7, 2137),
    (104, 76, 2.2, 2143),
    (52, 99, 1.6, 2153),
    (74, 102, 1.8, 2161),
    (29, 102, 2.3, 2171),
)


# ---------------------------------------------------------------------------
# Internal Geometry & Exclusion Helpers
# ---------------------------------------------------------------------------
def _in_rect(x: int, z: int, rect: Tuple[int, int, int, int], margin: int = 0) -> bool:
    x0, z0, x1, z1 = rect
    return (x0 - margin) <= x <= (x1 + margin) and (z0 - margin) <= z <= (z1 + margin)


def _in_any_exclusion(
    x: int,
    z: int,
    rects: Sequence[Tuple[int, int, int, int]] = STRICT_EXCLUSION_RECTS,
    margin: int = 0,
) -> bool:
    return any(_in_rect(x, z, r, margin=margin) for r in rects)


def _sample_trails() -> Tuple[np.ndarray, np.ndarray]:
    south = catmull_rom_spline(SOUTH_TRAIL_CTRL, samples_per_seg=22)
    east = catmull_rom_spline(EAST_TRAIL_CTRL, samples_per_seg=22)
    return south, east


def _min_dist_to_polyline(x: float, z: float, pts: np.ndarray) -> float:
    dx = pts[:, 0] - x
    dz = pts[:, 1] - z
    return float(np.sqrt(np.min(dx * dx + dz * dz)))


def _dist_to_trails(x: float, z: float, south_pts: np.ndarray, east_pts: np.ndarray) -> float:
    return min(_min_dist_to_polyline(x, z, south_pts), _min_dist_to_polyline(x, z, east_pts))


def _is_solid_ground_block(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in ("minecraft:grass_block", "minecraft:moss_block")


def _is_tree_soil_block(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:coarse_dirt", "minecraft:rooted_dirt")


def _can_place_tree_at(
    x: int,
    z: int,
    world: SparseWorld,
    south_pts: np.ndarray,
    east_pts: np.ndarray,
    species: str,
) -> bool:
    if not (10 <= x < world.size_x - 10 and 10 <= z < world.size_z - 10):
        return False
    # Give canopies extra breathing room so leaves don't overhang structures/sightline
    margin = 7 if species == "cherry" else 5
    if _in_any_exclusion(x, z, STRICT_EXCLUSION_RECTS, margin=margin):
        return False
    trail_clear = 8.5 if species == "cherry" else 6.8
    if _dist_to_trails(x, z, south_pts, east_pts) < trail_clear:
        return False
    return True


def _build_meadow_heightfield(world: SparseWorld, seed: int) -> TerrainData:
    w, h = world.size_x, world.size_z
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")

    # Gentle rolling survival meadow base around Y = 62.6 (ranges naturally ~61..70)
    base_fbm = fbm_2d(h, w, base_scale=44.0, octaves=4, persistence=0.48, seed=seed)
    warped = domain_warp_2d(base_fbm, strength=8.5, scale=36.0, seed=seed + 17)
    micro = value_noise_2d(h, w, scale=18.0, seed=seed + 41)
    elev = 62.6 + (warped - 0.5) * 6.0 + (micro - 0.5) * 1.4

    # Subtle framing hills on North-West and North-East flanks (welcoming meadow amphitheater)
    nw_hill = np.exp(-(((xx - 24.0) / 28.0) ** 2 + ((yy - 24.0) / 24.0) ** 2))
    ne_hill = np.exp(-(((xx - 104.0) / 28.0) ** 2 + ((yy - 24.0) / 24.0) ** 2))
    sw_rise = np.exp(-(((xx - 18.0) / 26.0) ** 2 + ((yy - 102.0) / 24.0) ** 2))
    se_rise = np.exp(-(((xx - 108.0) / 26.0) ** 2 + ((yy - 102.0) / 24.0) ** 2))
    elev += nw_hill * 6.4 + ne_hill * 5.8 + sw_rise * 2.4 + se_rise * 2.1

    # Gentle taper toward outer edges so the meadow meets surrounding terrain softly
    nx = (xx / max(1.0, w - 1)) * 2.0 - 1.0
    nz = (yy / max(1.0, h - 1)) * 2.0 - 1.0
    rad = np.sqrt(nx * nx + nz * nz)
    edge_t = np.clip((rad - 0.72) / 0.42, 0.0, 1.0)
    edge_s = edge_t * edge_t * (3.0 - 2.0 * edge_t)
    elev = elev * (1.0 - edge_s * 0.46) + 61.8 * (edge_s * 0.46)

    # Settle slopes cleanly and clamp strictly inside welcoming survival meadow band [61..70]
    elev = thermal_erosion(elev, iterations=3, talus=0.82, rate=0.35)
    elev = np.clip(elev, 61.0, 69.8).astype(np.float32)

    moisture = np.clip(
        0.42 + 0.36 * fbm_2d(h, w, base_scale=32.0, octaves=3, seed=seed + 109) + 0.14 * (nw_hill + ne_hill),
        0.0,
        1.0,
    ).astype(np.float32)

    td = TerrainData(
        heights=elev,
        slope_deg=compute_slope_deg(elev),
        moisture=moisture,
        flow=np.zeros((h, w), dtype=np.float32),
        water_level=WATER_LEVEL,
        biome_map=np.zeros((h, w), dtype=np.uint8),
        biome_names=["minecraft:meadow"],
        river_mask=np.zeros((h, w), dtype=bool),
        road_mask=np.zeros((h, w), dtype=bool),
    )

    # Grade main spawn plaza, AFK outer hillside, and NPC terrace cleanly with soft organic feathers
    grade_site_pad(
        td,
        center=PLAZA_CENTER,
        radius_x=20.0,
        radius_z=20.0,
        target_y=float(PLAZA_Y),
        feather=14.0,
        organic_warp=0.16,
        seed=seed + 11,
        biome_idx=0,
    )
    grade_site_pad(
        td,
        center=AFK_CENTER,
        radius_x=12.0,
        radius_z=12.0,
        target_y=float(PLAZA_Y),
        feather=10.0,
        organic_warp=0.12,
        seed=seed + 37,
        biome_idx=0,
    )
    grade_site_pad(
        td,
        center=NPC_CENTER,
        radius_x=11.5,
        radius_z=6.2,
        target_y=float(NPC_TERRACE_Y),
        feather=6.5,
        organic_warp=0.10,
        seed=seed + 23,
        biome_idx=0,
    )

    # Ensure crisp exact terrace separation between NPC floor (Z<=45 -> Y=65) and Plaza deck (Z>=47 -> Y=64)
    # without creating cliffs or seams anywhere outside the core.
    npc_core = (xx >= 54) & (xx <= 74) & (yy >= 33) & (yy <= 45)
    td.heights = np.where(npc_core, float(NPC_TERRACE_Y), td.heights)
    plaza_core = ((xx - PLAZA_CENTER[0]) ** 2 + (yy - PLAZA_CENTER[1]) ** 2) <= 19.2 ** 2
    plaza_core &= yy >= 47
    td.heights = np.where(plaza_core, float(PLAZA_Y), td.heights)

    # Winding contour-hugging dirt-path / gravel exit trails
    apply_road_spline(td, SOUTH_TRAIL_CTRL, half_width=2.3, grade_feather=9.5)
    apply_road_spline(td, EAST_TRAIL_CTRL, half_width=2.3, grade_feather=9.5)

    # Re-pin core pads lightly so road spline Gaussian smoothing never tilts the plaza or terrace edge
    td.heights = np.where(npc_core, float(NPC_TERRACE_Y), td.heights)
    td.heights = np.where(plaza_core, float(PLAZA_Y), td.heights)
    afk_core = (xx >= 29) & (xx <= 47) & (yy >= 59) & (yy <= 77)
    td.heights = np.where(afk_core, float(PLAZA_Y), td.heights)

    td.heights = np.clip(td.heights, 61.0, 70.0).astype(np.float32)
    td.slope_deg = compute_slope_deg(td.heights)
    return td


# ---------------------------------------------------------------------------
# Public Builder Entry Points
# ---------------------------------------------------------------------------
def build_landscape_base(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Generate the gentle 128x128 survival meadow terrain, graded pads, and winding exit trails."""
    seed = int(getattr(painter, "seed", 101)) + 2026
    td = _build_meadow_heightfield(world, seed=seed)

    palette = [
        "minecraft:air",          # 0
        "minecraft:bedrock",      # 1
        "minecraft:stone",        # 2
        "minecraft:andesite",     # 3
        "minecraft:dirt",         # 4
        "minecraft:grass_block",  # 5
        "minecraft:moss_block",   # 6
        "minecraft:coarse_dirt",  # 7
        "minecraft:rooted_dirt",  # 8
        "minecraft:dirt_path",    # 9
        "minecraft:gravel",       # 10
        "minecraft:water",        # 11
    ]

    h, w = td.heights.shape
    h_arr = td.heights
    slope = td.slope_deg

    # Coherent low-frequency noise blobs (no checkerboards, no 1:1 confetti)
    blob_lg = value_noise_2d(h, w, scale=26.0, seed=seed + 501)
    blob_md = value_noise_2d(h, w, scale=11.0, seed=seed + 607)
    blob_sm = value_noise_2d(h, w, scale=5.5, seed=seed + 709)
    blob_mix = blob_lg * 0.62 + blob_md * 0.38

    top_idx = np.full((h, w), 5, dtype=np.uint8)   # grass_block
    sub_idx = np.full((h, w), 4, dtype=np.uint8)   # dirt
    deep_idx = np.full((h, w), 2, dtype=np.uint8)  # stone

    # Subtle geological strata inside deep rock
    strata = np.sin((h_arr + blob_lg * 10.0) * 0.35)
    deep_idx[strata > 0.42] = 3  # andesite

    # Lush meadow moss sweeps on gentle damp pockets
    gentle = slope < 22.0
    moss_mask = gentle & (td.moisture > 0.56) & (blob_mix > 0.48)
    top_idx[moss_mask] = 6  # moss_block

    # Subtle exposed stone/andesite accents only on the steepest hill folds
    outcrop = (slope >= 22.0)
    top_idx[outcrop & (blob_mix < 0.52)] = 2  # stone
    top_idx[outcrop & (blob_mix >= 0.52)] = 3  # andesite
    sub_idx[outcrop] = 3

    # Cohesive trail surface patches along South and East exit splines (unified palette for both!)
    road_noise = blob_sm * 0.72 + blob_md * 0.28
    road = td.road_mask
    # Ensure immediate apron connecting East plaza exit (X=82) and South exit (Z=82) is 100% seamless
    road[62:67, 81:90] = True
    road[81:90, 62:67] = True
    top_idx[road & (road_noise < 0.56)] = 9   # dirt_path
    top_idx[road & (road_noise >= 0.56) & (road_noise < 0.78)] = 7   # coarse_dirt
    top_idx[road & (road_noise >= 0.78) & (road_noise < 0.93)] = 10  # gravel
    top_idx[road & (road_noise >= 0.93)] = 8   # rooted_dirt
    sub_idx[road & (blob_sm > 0.68)] = 10  # gravel sub-base pockets
    # Softly feather gravel & stone transitions at both plaza exit seams
    east_seam = np.zeros_like(road)
    east_seam[62:67, 83:86] = True
    south_seam = np.zeros_like(road)
    south_seam[83:86, 62:67] = True
    seam_mask = east_seam | south_seam
    top_idx[seam_mask & (blob_sm > 0.52)] = 10  # gravel
    top_idx[seam_mask & (blob_sm > 0.72)] = 2   # stone pebble transition

    # Soft earthy shoulder immediately beside the trails (avoid harsh grass seam)
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    road_shoulder = np.zeros((h, w), dtype=bool)
    south_pts, east_pts = _sample_trails()
    for pts in (south_pts, east_pts):
        for i in range(0, len(pts), 2):
            px, pz = float(pts[i, 0]), float(pts[i, 1])
            d2 = (xx - px) ** 2 + (yy - pz) ** 2
            road_shoulder |= (d2 > 2.3 * 2.3) & (d2 <= 3.3 * 3.3)
    shoulder_patch = road_shoulder & (~road) & (blob_sm > 0.56)
    top_idx[shoulder_patch & (blob_md < 0.55)] = 7  # coarse_dirt
    top_idx[shoulder_patch & (blob_md >= 0.55)] = 8  # rooted_dirt

    heights_int = np.rint(h_arr).astype(np.int32)
    world.terrain_height = h_arr
    world.water_level = WATER_LEVEL

    written = world.apply_heightfield_chunked(
        heights=heights_int,
        palette=palette,
        top_idx=top_idx,
        sub_idx=sub_idx,
        deep_idx=deep_idx,
        bedrock_idx=1,
        water_idx=11,
        water_level=WATER_LEVEL,
        biome_map=td.biome_map,
        biome_names=td.biome_names,
        sub_depth=3,
    )

    return {
        "min_y": int(heights_int.min()),
        "max_y": int(heights_int.max()),
        "blocks_written": int(written),
    }


def _place_bush_cluster(
    world: SparseWorld,
    cx: int,
    cz: int,
    rng: np.random.Generator,
    south_pts: np.ndarray,
    east_pts: np.ndarray,
    bush_pal: Sequence[str],
) -> int:
    """Place a low organic 2-3 block wide persistent leaf bush hugging natural ground."""
    if _in_any_exclusion(cx, cz, STRICT_EXCLUSION_RECTS, margin=2):
        return 0
    if _dist_to_trails(cx, cz, south_pts, east_pts) < 4.0:
        return 0
    gy = world.find_ground(cx, cz, ignore_foliage=True)
    if gy is None or not _is_solid_ground_block(world.get(cx, gy, cz)):
        return 0
    if world.get(cx, gy + 1, cz) != AIR:
        return 0

    placed = 0
    rx = int(rng.integers(1, 3))
    rz = int(rng.integers(1, 3))
    for dz in range(-rz, rz + 1):
        for dx in range(-rx, rx + 1):
            dist_n = (dx / max(1.0, rx + 0.35)) ** 2 + (dz / max(1.0, rz + 0.35)) ** 2
            if dist_n > 1.05:
                continue
            if dist_n > 0.65 and rng.random() > 0.55:
                continue
            wx, wz = cx + dx, cz + dz
            if not world.in_bounds(wx, gy + 1, wz):
                continue
            if _in_any_exclusion(wx, wz, STRICT_EXCLUSION_RECTS, margin=1):
                continue
            if _dist_to_trails(wx, wz, south_pts, east_pts) < 3.0:
                continue
            lgy = world.find_ground(wx, wz, ignore_foliage=True)
            if lgy is None or not _is_solid_ground_block(world.get(wx, lgy, wz)):
                continue
            if world.get(wx, lgy + 1, wz) == AIR:
                world.set(wx, lgy + 1, wz, bush_pal[int(rng.integers(0, len(bush_pal)))])
                placed += 1
                # Slight crown mound near bush center
                if dist_n < 0.35 and rng.random() < 0.62 and world.get(wx, lgy + 2, wz) == AIR:
                    world.set(wx, lgy + 2, wz, bush_pal[int(rng.integers(0, len(bush_pal)))])
    return 1 if placed > 0 else 0


def _place_trail_lamp_post(
    world: SparseWorld,
    x: int,
    z: int,
    arm_dx: int,
    arm_dz: int,
) -> bool:
    """Build a grounded warm survival spruce-fence hanging lantern post alongside a trail."""
    if not (2 <= x < world.size_x - 2 and 2 <= z < world.size_z - 2):
        return False
    # Never place a lamp post inside the Spawn Plaza, NPC terrace, or AFK pit
    if _in_rect(x, z, EXCL_SPAWN_PLAZA, margin=0):
        return False
    if _in_rect(x, z, EXCL_NPC_AREA, margin=0):
        return False
    if _in_rect(x, z, EXCL_AFK_PIT_STAIRS, margin=0):
        return False

    gy = world.find_ground(x, z, ignore_foliage=True)
    if gy is None:
        return False
    below_state = world.get(x, gy, z)
    if not world.registry.is_solid(below_state):
        return False
    if not world.registry.is_solid(world.get(x, gy - 1, z)):
        return False

    # Confirm post shaft and hanging lantern arm are unobstructed
    for dy in range(1, 6):
        if world.get(x, gy + dy, z) != AIR:
            return False
    ax, az = x + arm_dx, z + arm_dz
    if not world.in_bounds(ax, gy + 4, az):
        return False
    if world.get(ax, gy + 4, az) != AIR or world.get(ax, gy + 3, az) != AIR:
        return False

    # Grounded cobblestone footing + stone wall collar + spruce fence post + hanging lantern arm
    world.set(x, gy, z, "minecraft:cobblestone")
    world.set(x, gy + 1, z, "minecraft:cobblestone_wall")
    world.set(x, gy + 2, z, "minecraft:spruce_fence")
    world.set(x, gy + 3, z, "minecraft:spruce_fence")
    world.set(x, gy + 4, z, "minecraft:spruce_fence")
    world.set(x, gy + 5, z, "minecraft:spruce_slab[type=bottom]")
    world.set(ax, gy + 4, az, "minecraft:spruce_fence")
    world.set(ax, gy + 3, az, "minecraft:lantern[hanging=true]")
    return True


def _sample_lamp_positions_for_trail(
    pts: np.ndarray,
    is_south: bool,
    z_or_x_targets: Sequence[float],
    offset: float = 3.4,
) -> List[Tuple[int, int, int, int]]:
    """Compute alternating left/right lamp post coords and inward arm vector along a trail."""
    placements: List[Tuple[int, int, int, int]] = []
    for idx, target in enumerate(z_or_x_targets):
        # Find nearest spline sample along primary axis
        axis = 1 if is_south else 0
        nearest_i = int(np.argmin(np.abs(pts[:, axis] - target)))
        i0 = max(0, nearest_i - 1)
        i1 = min(len(pts) - 1, nearest_i + 1)
        tx = float(pts[i1, 0] - pts[i0, 0])
        tz = float(pts[i1, 1] - pts[i0, 1])
        tlen = max(1e-5, math.hypot(tx, tz))
        tx /= tlen
        tz /= tlen
        # Lateral unit normal
        nx, nz = -tz, tx
        side = -1.0 if (idx % 2 == 0) else 1.0
        px = int(round(float(pts[nearest_i, 0]) + nx * side * offset))
        pz = int(round(float(pts[nearest_i, 1]) + nz * side * offset))
        # Inward cardinal arm toward trail centerline
        in_x, in_z = -nx * side, -nz * side
        if abs(in_x) >= abs(in_z):
            arm_dx = 1 if in_x >= 0 else -1
            arm_dz = 0
        else:
            arm_dx = 0
            arm_dz = 1 if in_z >= 0 else -1
        placements.append((px, pz, arm_dx, arm_dz))
    return placements


def build_landscaping_decor(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Populate custom survival trees, mossy boulders, bushes, wildflowers, and trail lantern posts."""
    seed = int(getattr(painter, "seed", 101)) + 4099
    rng = np.random.default_rng(seed)
    south_pts, east_pts = _sample_trails()

    # 1. Small-to-medium survival custom trees (12-14 target; 14 hand-composed positions)
    trees_placed = 0
    tree_anchors: List[Tuple[int, int]] = []
    for tx, tz, species, scale, tseed in TREE_SPECS:
        if not _can_place_tree_at(tx, tz, world, south_pts, east_pts, species):
            continue
        gy = world.find_ground(tx, tz, ignore_foliage=True)
        if gy is None or not _is_tree_soil_block(world.get(tx, gy, tz)):
            continue
        place_custom_tree(world, (tx, gy, tz), species=species, scale=scale, seed=tseed)
        tree_anchors.append((tx, tz))
        trees_placed += 1

    # 2. Small mossy boulders (radius 1.5 - 2.4)
    boulders_placed = 0
    boulder_anchors: List[Tuple[int, int]] = []
    for bx, bz, rad, bseed in BOULDER_SPECS:
        if _in_any_exclusion(bx, bz, STRICT_EXCLUSION_RECTS, margin=4):
            continue
        if _dist_to_trails(bx, bz, south_pts, east_pts) < 4.5:
            continue
        if any(math.hypot(bx - tx, bz - tz) < 4.5 for tx, tz in tree_anchors):
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is None:
            continue
        place_boulder(world, (bx, gy, bz), radius=rad, seed=bseed, painter=painter)
        boulder_anchors.append((bx, bz))
        boulders_placed += 1

    # 3. Low organic bushes clustered softly near trees, boulders, and meadow edges
    bush_pal = (
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    bushes_placed = 0
    bush_candidates: List[Tuple[int, int]] = []
    for ax, az in tree_anchors:
        for _ in range(2):
            ang = float(rng.uniform(0.0, math.tau))
            dist = float(rng.uniform(3.2, 5.5))
            bush_candidates.append((int(round(ax + math.cos(ang) * dist)), int(round(az + math.sin(ang) * dist))))
    for ax, az in boulder_anchors[:6]:
        ang = float(rng.uniform(0.0, math.tau))
        dist = float(rng.uniform(2.6, 3.8))
        bush_candidates.append((int(round(ax + math.cos(ang) * dist)), int(round(az + math.sin(ang) * dist))))

    used_bush: List[Tuple[int, int]] = []
    for bx, bz in bush_candidates:
        if any(math.hypot(bx - ux, bz - uz) < 4.0 for ux, uz in used_bush):
            continue
        if _place_bush_cluster(world, bx, bz, rng, south_pts, east_pts, bush_pal):
            used_bush.append((bx, bz))
            bushes_placed += 1
        if bushes_placed >= 24:
            break

    # 4. Warm survival spruce-fence lantern posts evenly spaced along South & East exit trails (3 each)
    lamps_placed = 0
    south_lamps = _sample_lamp_positions_for_trail(south_pts, is_south=True, z_or_x_targets=(92.0, 104.0, 116.0), offset=3.8)
    east_lamps = _sample_lamp_positions_for_trail(east_pts, is_south=False, z_or_x_targets=(91.0, 103.0, 115.0), offset=3.8)
    for lx, lz, adx, adz in south_lamps + east_lamps:
        if _place_trail_lamp_post(world, lx, lz, adx, adz):
            lamps_placed += 1

    # 5. Tasteful wildflowers & meadow grass in natural clustered drifts
    flowers_placed = 0
    flora_types = (
        "minecraft:short_grass",
        "minecraft:fern",
        "minecraft:dandelion",
        "minecraft:poppy",
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
    )
    for z in range(6, world.size_z - 6):
        for x in range(6, world.size_x - 6):
            if _in_any_exclusion(x, z, STRICT_EXCLUSION_RECTS, margin=0):
                continue
            # Keep trail corridor clear of grass/flowers
            if _dist_to_trails(x, z, south_pts, east_pts) < 2.9:
                continue

            # Natural drift mask — keeps open breathing room between flower meadows
            drift = blob_noise_3d_hash(x, 0, z, scale=10.5, seed=seed + 31)
            detail = blob_noise_3d_hash(x, 1, z, scale=4.2, seed=seed + 79)
            if drift < 0.54:
                continue
            chance = 0.045 + (drift - 0.54) * 0.14
            if rng.random() > chance:
                continue

            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None:
                continue
            if not _is_solid_ground_block(world.get(x, gy, z)):
                continue
            if world.get(x, gy + 1, z) != AIR:
                continue

            # Cluster species naturally by low-frequency noise (no 1:1 rainbow confetti)
            sp_noise = blob_noise_3d_hash(x, 2, z, scale=12.0, seed=seed + 193)
            if detail > 0.48:
                if sp_noise < 0.28:
                    flora = "minecraft:dandelion"
                elif sp_noise < 0.50:
                    flora = "minecraft:oxeye_daisy"
                elif sp_noise < 0.72:
                    flora = "minecraft:cornflower"
                else:
                    flora = "minecraft:poppy"
            else:
                flora = "minecraft:fern" if (drift > 0.68 and sp_noise < 0.35) else "minecraft:short_grass"

            if flora in flora_types:
                world.set(x, gy + 1, z, flora)
                flowers_placed += 1

    return {
        "trees": trees_placed,
        "bushes": bushes_placed,
        "flowers": flowers_placed,
        "boulders": boulders_placed,
        "trail_lamps": lamps_placed,
    }
