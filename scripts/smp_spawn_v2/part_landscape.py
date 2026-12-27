"""Landscape, gentle meadow valley, pebble brook, arched bridge, and organic dressing for SMP Spawn v2 (160x160x128)."""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import numpy as np

from scripts.smp_spawn_v2.config import (
    AFK_WALL_X0,
    AFK_WALL_X1,
    AFK_WALL_Z0,
    AFK_WALL_Z1,
    BROOK_CTRL,
    BROOK_WATER_Y,
    EAST_TRAIL_CTRL,
    EXCL_AFK,
    EXCL_BRIDGE,
    EXCL_NPC,
    EXCL_PLAZA,
    EXCL_SOUTH_SIGHTLINE,
    NPC_FLOOR_Y,
    NPC_X0,
    NPC_X1,
    NPC_Z0,
    NPC_Z1,
    PLAZA_CX,
    PLAZA_CZ,
    PLAZA_Y,
    SOUTH_TRAIL_CTRL,
    STRICT_EXCLUSION_RECTS,
)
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
# Hand-Composed Organic Asset Placement (18 custom trees, 10 mossy boulders)
# All coords verified inside [12..148] and >= 8 blocks clear of NPC, Plaza,
# AFK Sanctuary, Brook, Bridge, and South Sightline.
# ---------------------------------------------------------------------------
# Format: (x, z, species, scale, seed)
TREE_SPECS: Tuple[Tuple[int, int, str, float, int], ...] = (
    # NW hill framing grove (5 trees)
    (20, 22, "spruce", 0.84, 3101),
    (36, 18, "spruce", 0.78, 3103),
    (48, 28, "oak", 0.74, 3107),
    (22, 42, "oak", 0.76, 3113),
    (18, 66, "spruce", 0.80, 3119),
    # North & NE hill framing grove (5 trees)
    (72, 20, "oak", 0.72, 3201),
    (92, 24, "spruce", 0.82, 3203),
    (104, 38, "cherry", 0.70, 3207),
    (140, 24, "spruce", 0.85, 3213),
    (144, 48, "oak", 0.76, 3219),
    # East & SE meadow framing (4 trees)
    (140, 64, "spruce", 0.78, 3301),
    (144, 98, "cherry", 0.72, 3307),
    (142, 128, "oak", 0.74, 3313),
    (102, 124, "oak", 0.72, 3319),
    # SW & South meadow framing (4 trees)
    (20, 96, "cherry", 0.70, 3401),
    (24, 124, "spruce", 0.84, 3407),
    (42, 134, "cherry", 0.68, 3413),
    (58, 126, "oak", 0.72, 3419),
)

# 10 proud mossy boulders: (x, z, radius, seed)
BOULDER_SPECS: Tuple[Tuple[int, int, float, int], ...] = (
    (30, 34, 2.2, 4101),
    (56, 20, 2.0, 4107),
    (98, 18, 2.4, 4113),
    (134, 36, 2.1, 4119),
    (26, 56, 1.9, 4129),
    (105, 56, 1.8, 4137),
    (136, 112, 2.5, 4143),
    (52, 112, 2.0, 4153),
    (96, 142, 2.2, 4161),
    (32, 116, 2.6, 4171),
)

# Bridge footprint (East trail across pebble brook at Z=80)
BRIDGE_X0, BRIDGE_X1 = 112, 124
BRIDGE_Z0, BRIDGE_Z1 = 77, 83  # Railings at 77 & 83; walkable 5-wide deck at 78..82


# ---------------------------------------------------------------------------
# Internal Geometry, Spline & Exclusion Helpers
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


def _brook_ctrl_extended() -> List[Tuple[float, float]]:
    """Extend BROOK_CTRL smoothly past world North/South borders while honoring every point."""
    pts = list(BROOK_CTRL)
    start_x, start_z = pts[0]
    next_x, next_z = pts[1]
    dx0, dz0 = start_x - next_x, start_z - next_z
    t0 = (start_z + 4.0) / max(1e-3, -dz0)
    head = (start_x + dx0 * t0, -4.0)

    end_x, end_z = pts[-1]
    prev_x, prev_z = pts[-2]
    dx1, dz1 = end_x - prev_x, end_z - prev_z
    t1 = (164.0 - end_z) / max(1e-3, dz1)
    tail = (end_x + dx1 * t1, 164.0)
    return [head] + pts + [tail]


def _sample_splines() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    south = catmull_rom_spline(SOUTH_TRAIL_CTRL, samples_per_seg=24)
    east = catmull_rom_spline(EAST_TRAIL_CTRL, samples_per_seg=24)
    brook = catmull_rom_spline(_brook_ctrl_extended(), samples_per_seg=28)
    return south, east, brook


def _min_dist_to_polyline(x: float, z: float, pts: np.ndarray) -> float:
    dx = pts[:, 0] - x
    dz = pts[:, 1] - z
    return float(np.sqrt(np.min(dx * dx + dz * dz)))


def _dist_to_trails(x: float, z: float, south_pts: np.ndarray, east_pts: np.ndarray) -> float:
    return min(_min_dist_to_polyline(x, z, south_pts), _min_dist_to_polyline(x, z, east_pts))


def _compute_polyline_distance_grid(h: int, w: int, pts: np.ndarray) -> np.ndarray:
    """Compute exact Euclidean distance (float32) from every (z, x) cell to polyline samples."""
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    best_d2 = np.full((h, w), 1e12, dtype=np.float32)
    for i in range(0, len(pts)):
        px = float(pts[i, 0])
        pz = float(pts[i, 1])
        d2 = (xx - px) ** 2 + (yy - pz) ** 2
        best_d2 = np.minimum(best_d2, d2)
    return np.sqrt(best_d2)


def _is_lush_ground_block(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in ("minecraft:grass_block", "minecraft:moss_block")


def _is_tree_soil_block(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:coarse_dirt", "minecraft:rooted_dirt")


def _is_sugar_cane_soil(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in (
        "minecraft:grass_block",
        "minecraft:dirt",
        "minecraft:coarse_dirt",
        "minecraft:rooted_dirt",
        "minecraft:sand",
        "minecraft:podzol",
    )


def _is_water_block(state: str) -> bool:
    return state.split("[", 1)[0] == "minecraft:water"


def _can_place_tree_at(
    x: int,
    z: int,
    south_pts: np.ndarray,
    east_pts: np.ndarray,
    brook_pts: np.ndarray,
) -> bool:
    if not (12 <= x <= 148 and 12 <= z <= 148):
        return False
    # Strict >= 8 blocks clear of NPC, Plaza, AFK, Bridge, South Sightline
    if _in_any_exclusion(x, z, STRICT_EXCLUSION_RECTS, margin=8):
        return False
    if _min_dist_to_polyline(x, z, brook_pts) < 8.5:
        return False
    if _dist_to_trails(x, z, south_pts, east_pts) < 7.5:
        return False
    return True


def _build_meadow_heightfield(
    world: SparseWorld,
    seed: int,
) -> Tuple[TerrainData, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build gentle 160x160 meadow valley with NW/NE/SW framing hills, graded pads, trails, and brook."""
    w, h = world.size_x, world.size_z
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    south_pts, east_pts, brook_pts = _sample_splines()

    # Gentle rolling meadow valley base centered around Y=63.2
    base_fbm = fbm_2d(h, w, base_scale=48.0, octaves=4, persistence=0.46, seed=seed)
    warped = domain_warp_2d(base_fbm, strength=8.5, scale=40.0, seed=seed + 17)
    micro = value_noise_2d(h, w, scale=20.0, seed=seed + 41)
    elev = 63.2 + (warped - 0.5) * 5.2 + (micro - 0.5) * 1.2

    # Soft welcoming framing hills on NW, NE, SW corners (gentle sigmas so zero cliffs/scars!)
    nw_hill = np.exp(-(((xx - 22.0) / 30.0) ** 2 + ((yy - 24.0) / 28.0) ** 2))
    ne_hill = np.exp(-(((xx - 142.0) / 28.0) ** 2 + ((yy - 22.0) / 26.0) ** 2))
    sw_hill = np.exp(-(((xx - 22.0) / 28.0) ** 2 + ((yy - 136.0) / 28.0) ** 2))
    se_rise = np.exp(-(((xx - 146.0) / 28.0) ** 2 + ((yy - 140.0) / 26.0) ** 2))
    elev += nw_hill * 9.0 + ne_hill * 8.2 + sw_hill * 8.0 + se_rise * 3.8

    # Subtle natural valley softness toward outer borders while keeping hills lush
    nx = (xx / max(1.0, w - 1)) * 2.0 - 1.0
    nz = (yy / max(1.0, h - 1)) * 2.0 - 1.0
    rad = np.sqrt(nx * nx + nz * nz)
    edge_t = np.clip((rad - 0.88) / 0.36, 0.0, 1.0)
    edge_s = edge_t * edge_t * (3.0 - 2.0 * edge_t)
    elev = elev * (1.0 - edge_s * 0.25) + 64.0 * (edge_s * 0.25)

    # Settle slopes cleanly and clamp strictly inside welcoming valley band [62.0..74.0]
    elev = thermal_erosion(elev, iterations=5, talus=0.72, rate=0.38)
    elev = np.clip(elev, 62.0, 74.0).astype(np.float32)

    moisture = np.clip(
        0.44
        + 0.34 * fbm_2d(h, w, base_scale=34.0, octaves=3, seed=seed + 109)
        + 0.14 * (nw_hill + ne_hill + sw_hill),
        0.0,
        1.0,
    ).astype(np.float32)

    td = TerrainData(
        heights=elev,
        slope_deg=compute_slope_deg(elev),
        moisture=moisture,
        flow=np.zeros((h, w), dtype=np.float32),
        water_level=BROOK_WATER_Y,
        biome_map=np.zeros((h, w), dtype=np.uint8),
        biome_names=["minecraft:meadow", "minecraft:river"],
        river_mask=np.zeros((h, w), dtype=bool),
        road_mask=np.zeros((h, w), dtype=bool),
    )

    # Grade smooth level pads for Plaza, AFK Sanctuary, and NPC Hall
    grade_site_pad(
        td,
        center=(PLAZA_CX, PLAZA_CZ),
        radius_x=20.0,
        radius_z=20.0,
        target_y=float(PLAZA_Y),
        feather=14.0,
        organic_warp=0.14,
        seed=seed + 11,
        biome_idx=0,
    )
    grade_site_pad(
        td,
        center=(50, 80),
        radius_x=11.5,
        radius_z=11.5,
        target_y=float(PLAZA_Y),
        feather=11.0,
        organic_warp=0.10,
        seed=seed + 37,
        biome_idx=0,
    )
    grade_site_pad(
        td,
        center=(80, 54),
        radius_x=12.0,
        radius_z=7.2,
        target_y=float(NPC_FLOOR_Y),
        feather=7.0,
        organic_warp=0.10,
        seed=seed + 23,
        biome_idx=0,
    )

    # Apply winding contour trails (graded softly before re-pinning exact cores & brook)
    apply_road_spline(td, SOUTH_TRAIL_CTRL, half_width=2.3, grade_feather=9.5)
    apply_road_spline(td, EAST_TRAIL_CTRL, half_width=2.3, grade_feather=9.5)

    # Re-pin exact pad cores so road smoothing never tilts Plaza, NPC, or AFK seams
    npc_core = (xx >= (NPC_X0 - 1)) & (xx <= (NPC_X1 + 1)) & (yy >= (NPC_Z0 - 1)) & (yy <= NPC_Z1)
    plaza_core = ((xx - PLAZA_CX) ** 2 + (yy - PLAZA_CZ) ** 2) <= 19.6 ** 2
    plaza_core &= yy >= (NPC_Z1 + 1)
    afk_core = (xx >= 40) & (xx <= 61) & (yy >= 70) & (yy <= 90)
    td.heights = np.where(plaza_core, float(PLAZA_Y), td.heights)
    td.heights = np.where(afk_core, float(PLAZA_Y), td.heights)
    td.heights = np.where(npc_core, float(NPC_FLOOR_Y), td.heights)

    # Ensure East trail approach across the brook crossing is level at Y=64 on both banks
    east_level_west = (xx >= 99) & (xx <= 113) & (yy >= 76) & (yy <= 84)
    east_level_east = (xx >= 123) & (xx <= 128) & (yy >= 76) & (yy <= 84)
    east_feather = (xx >= 99) & (xx <= 132) & (yy >= 73) & (yy <= 87)
    ef_dist = np.maximum(0.0, np.abs(yy - 80.0) - 3.2)
    ef_t = np.clip(1.0 - ef_dist / 4.2, 0.0, 1.0)
    ef_s = ef_t * ef_t * (3.0 - 2.0 * ef_t)
    # Taper East beyond X=128 softly back into meadow
    ex_t = np.clip((132.0 - xx) / 4.0, 0.0, 1.0)
    ef_s *= np.where(xx > 128, ex_t, 1.0)
    td.heights = np.where(east_feather, td.heights * (1.0 - ef_s) + float(PLAZA_Y) * ef_s, td.heights)
    td.heights = np.where(east_level_west | east_level_east, float(PLAZA_Y), td.heights)

    # Carve gentle shallow pebble brook along BROOK_CTRL (WATER_LEVEL = 61)
    brook_dist = _compute_polyline_distance_grid(h, w, brook_pts)
    width_noise = fbm_2d(h, w, base_scale=22.0, octaves=2, seed=seed + 221)
    water_hw = np.clip(2.45 + (width_noise - 0.5) * 1.1, 2.15, 3.05).astype(np.float32)

    # Gently straighten channel width cleanly under the East trail footbridge (X=115..121)
    bridge_zone = (yy >= 74) & (yy <= 86) & (xx >= 110) & (xx <= 126)
    water_hw = np.where(bridge_zone, 2.95, water_hw)

    # Protect core exclusion rects from any brook influence (guaranteed safe >= 15 blocks away)
    protected = (
        ((xx >= EXCL_PLAZA[0] - 2) & (xx <= EXCL_PLAZA[2] + 2) & (yy >= EXCL_PLAZA[1] - 2) & (yy <= EXCL_PLAZA[3] + 2))
        | ((xx >= EXCL_NPC[0] - 2) & (xx <= EXCL_NPC[2] + 2) & (yy >= EXCL_NPC[1] - 2) & (yy <= EXCL_NPC[3] + 2))
        | ((xx >= EXCL_AFK[0] - 2) & (xx <= EXCL_AFK[2] + 2) & (yy >= EXCL_AFK[1] - 2) & (yy <= EXCL_AFK[3] + 2))
    )

    u = brook_dist / np.maximum(0.5, water_hw)
    # Bed floor Y=59..60 inside water, rising smoothly over mossy walkable banks
    bed_target = np.where(
        u <= 0.55,
        59.0,
        np.where(
            u <= 1.0,
            59.0 + 1.45 * (np.maximum(0.0, (u - 0.55) / 0.45) ** 1.4),
            61.1 + np.clip((u - 1.0) / 1.9, 0.0, 1.0) * 2.8,
        ),
    )
    bank_outer = water_hw + 6.5
    bt = np.clip(1.0 - (brook_dist - water_hw) / 6.5, 0.0, 1.0)
    bank_blend = np.where(brook_dist <= water_hw, 1.0, bt * bt * (3.0 - 2.0 * bt))
    # Preserve exact bank deck landings at X=112..113 and X=123..124 across Z=77..83
    abutment_keep = ((xx >= 112) & (xx <= 113) | (xx >= 123) & (xx <= 124)) & (yy >= 77) & (yy <= 83)
    carve_mask = (~protected) & (~abutment_keep) & (brook_dist <= bank_outer)
    td.heights = np.where(
        carve_mask,
        np.where(brook_dist <= water_hw, bed_target, td.heights * (1.0 - bank_blend * 0.88) + bed_target * (bank_blend * 0.88)),
        td.heights,
    )

    # Guarantee open clean brook channel right underneath the arched bridge span (X=114..122, Z=77..83)
    under_bridge = (xx >= 114) & (xx <= 122) & (yy >= 77) & (yy <= 83)
    bridge_bed = np.where((xx >= 116) & (xx <= 120), 59.0, np.where((xx >= 115) & (xx <= 121), 59.8, 60.5))
    td.heights = np.where(under_bridge, bridge_bed, td.heights)
    # Re-pin bridge bank abutments cleanly at Y=64
    td.heights = np.where(abutment_keep, float(PLAZA_Y), td.heights)

    # Mark river mask and moisture boost along the brook valley
    river_mask = (~protected) & (td.heights <= float(BROOK_WATER_Y) + 0.4) & (brook_dist <= water_hw + 2.2)
    td.river_mask = river_mask
    td.biome_map[river_mask] = 1
    td.moisture = np.clip(td.moisture + np.clip(1.0 - brook_dist / 10.0, 0.0, 1.0) * 0.42, 0.0, 1.0).astype(np.float32)

    # Final safety clamp (brook bed >= 59, hills <= 74)
    td.heights = np.clip(td.heights, 59.0, 74.0).astype(np.float32)
    # Re-assert crisp exact building pads once more
    td.heights = np.where(plaza_core, float(PLAZA_Y), td.heights)
    td.heights = np.where(afk_core, float(PLAZA_Y), td.heights)
    td.heights = np.where(npc_core, float(NPC_FLOOR_Y), td.heights)
    td.slope_deg = compute_slope_deg(td.heights)
    return td, brook_dist, south_pts, east_pts, brook_pts


# ---------------------------------------------------------------------------
# Public Entry Point 1: Landscape Base
# ---------------------------------------------------------------------------
def build_landscape_base(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Generate the 160x160 gentle survival meadow valley, shallow brook, pads, and organic trails."""
    seed = int(getattr(painter, "seed", 101)) + 2026
    td, brook_dist, south_pts, east_pts, _ = _build_meadow_heightfield(world, seed=seed)

    palette = [
        "minecraft:air",              # 0
        "minecraft:bedrock",          # 1
        "minecraft:stone",            # 2
        "minecraft:andesite",         # 3
        "minecraft:dirt",             # 4
        "minecraft:grass_block",      # 5
        "minecraft:moss_block",       # 6
        "minecraft:coarse_dirt",      # 7
        "minecraft:rooted_dirt",      # 8
        "minecraft:dirt_path",        # 9
        "minecraft:gravel",           # 10
        "minecraft:water[level=0]",   # 11
        "minecraft:sand",             # 12
        "minecraft:clay",             # 13
    ]

    h, w = td.heights.shape
    h_arr = td.heights
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")

    # Coherent multi-scale noise (lush organic sweeps, zero 1:1 confetti!)
    blob_lg = value_noise_2d(h, w, scale=28.0, seed=seed + 501)
    blob_md = value_noise_2d(h, w, scale=12.0, seed=seed + 607)
    blob_sm = value_noise_2d(h, w, scale=5.5, seed=seed + 709)
    blob_mix = blob_lg * 0.62 + blob_md * 0.38

    top_idx = np.full((h, w), 5, dtype=np.uint8)   # grass_block
    sub_idx = np.full((h, w), 4, dtype=np.uint8)   # dirt
    deep_idx = np.full((h, w), 2, dtype=np.uint8)  # stone

    # Subtle geological strata underground
    strata = np.sin((h_arr + blob_lg * 10.0) * 0.35)
    deep_idx[strata > 0.42] = 3  # andesite

    # Lush meadow & hill moss sweeps (zero bald dirt/stone scars on hills!)
    moss_sweep = (td.moisture > 0.54) & (blob_mix > 0.47)
    top_idx[moss_sweep] = 6  # moss_block

    # Pebble brook bed & damp mossy banks
    brook_bed = h_arr <= float(BROOK_WATER_Y) + 0.35
    bed_noise = blob_md * 0.55 + blob_sm * 0.45
    top_idx[brook_bed & (bed_noise < 0.36)] = 12   # sand
    top_idx[brook_bed & (bed_noise >= 0.36) & (bed_noise < 0.68)] = 10  # gravel
    top_idx[brook_bed & (bed_noise >= 0.68) & (bed_noise < 0.86)] = 13  # clay
    top_idx[brook_bed & (bed_noise >= 0.86)] = 6   # moss_block
    sub_idx[brook_bed & (bed_noise < 0.50)] = 12
    sub_idx[brook_bed & (bed_noise >= 0.50) & (bed_noise < 0.82)] = 10
    sub_idx[brook_bed & (bed_noise >= 0.82)] = 13

    # Gentle mossy bank apron just outside water edge
    brook_bank = (~brook_bed) & (brook_dist <= 6.2)
    bank_moss = brook_bank & (blob_sm > 0.38)
    top_idx[bank_moss] = 6  # moss_block
    bank_pebble = brook_bank & (h_arr <= float(BROOK_WATER_Y) + 1.4) & (blob_sm < 0.25)
    top_idx[bank_pebble] = 10  # gravel

    # Unified organically feathered South (Z=99..159) and East (X=99..159) trails
    south_dist = _compute_polyline_distance_grid(h, w, south_pts)
    east_dist = _compute_polyline_distance_grid(h, w, east_pts)
    trail_dist = np.minimum(south_dist, east_dist)

    edge_wobble = (blob_sm - 0.5) * 0.95 + (blob_md - 0.5) * 0.55
    trail_hw = 2.25 + edge_wobble
    # Straight clean East approach across the bridge seam (keep out of brook water channel X=114..122!)
    trail_mask = (trail_dist <= trail_hw) & (~brook_bed)
    trail_mask &= ((yy >= 99) | (xx >= 99))
    # Do not paint dirt trail inside the brook water channel underneath the bridge
    trail_mask &= ~((xx >= 114) & (xx <= 122) & (yy >= 75) & (yy <= 85))

    road_noise = blob_sm * 0.70 + blob_md * 0.30
    top_idx[trail_mask & (road_noise < 0.54)] = 9   # dirt_path
    top_idx[trail_mask & (road_noise >= 0.54) & (road_noise < 0.78)] = 7   # coarse_dirt
    top_idx[trail_mask & (road_noise >= 0.78) & (road_noise < 0.94)] = 10  # gravel
    top_idx[trail_mask & (road_noise >= 0.94)] = 8   # rooted_dirt
    sub_idx[trail_mask & (blob_sm > 0.66)] = 10

    # Organic feathered stone pebble transition at plaza seams (X=99..103 & Z=99..103)
    east_seam = (xx >= 99) & (xx <= 103.5) & (np.abs(yy - 80.0) <= 2.3 + (blob_sm - 0.5) * 0.8)
    south_seam = (yy >= 99) & (yy <= 103.5) & (np.abs(xx - 80.0) <= 2.3 + (blob_sm - 0.5) * 0.8)
    seam_mask = (east_seam | south_seam) & (~brook_bed)
    top_idx[seam_mask & (blob_sm > 0.45)] = 10  # gravel
    top_idx[seam_mask & (blob_sm > 0.70)] = 2   # stone pebble transition

    # Soft wispy earthy shoulder along outer trail edges (no harsh square grass boundary)
    shoulder_mask = (
        (~trail_mask)
        & (~brook_bed)
        & (trail_dist > trail_hw)
        & (trail_dist <= trail_hw + 1.15)
        & ((yy >= 99) | (xx >= 99))
        & (~((xx >= 114) & (xx <= 122) & (yy >= 75) & (yy <= 85)))
        & (blob_sm > 0.54)
    )
    top_idx[shoulder_mask & (blob_md < 0.58)] = 7  # coarse_dirt
    top_idx[shoulder_mask & (blob_md >= 0.58)] = 8  # rooted_dirt

    heights_int = np.rint(h_arr).astype(np.int32)
    world.terrain_height = h_arr
    world.water_level = BROOK_WATER_Y

    written = world.apply_heightfield_chunked(
        heights=heights_int,
        palette=palette,
        top_idx=top_idx,
        sub_idx=sub_idx,
        deep_idx=deep_idx,
        bedrock_idx=1,
        water_idx=11,
        water_level=BROOK_WATER_Y,
        biome_map=td.biome_map,
        biome_names=td.biome_names,
        sub_depth=3,
    )

    return {
        "min_y": int(heights_int.min()),
        "max_y": int(heights_int.max()),
        "blocks_written": int(written),
    }


# ---------------------------------------------------------------------------
# Arched Timber-and-Stone Footbridge Builder
# ---------------------------------------------------------------------------
def _pick_stone_brick(x: int, y: int, z: int, seed: int) -> str:
    n = blob_noise_3d_hash(x, y, z, scale=3.1, seed=seed)
    if y <= BROOK_WATER_Y + 1 and n < 0.42:
        return "minecraft:mossy_stone_bricks"
    if n > 0.78:
        return "minecraft:cracked_stone_bricks"
    return "minecraft:stone_bricks"


def _build_footbridge(world: SparseWorld, seed: int) -> bool:
    """Build a charming arched timber-and-stone footbridge across the brook (X=112..124, Z=77..83)."""
    # 1. Clear airspace above bridge corridor so no grass/leaves block sightlines or walking
    for z in range(BRIDGE_Z0, BRIDGE_Z1 + 1):
        for x in range(BRIDGE_X0, BRIDGE_X1 + 1):
            for y in range(65, 72):
                world.set(x, y, z, AIR)

    # 2. Ensure brook flows cleanly at Y=61 beneath the arch opening (X=115..121)
    for z in range(BRIDGE_Z0, BRIDGE_Z1 + 1):
        for x in range(115, 122):
            bed_y = 59 if 116 <= x <= 120 else 60
            for y in range(58, bed_y + 1):
                if y == bed_y:
                    mat = "minecraft:gravel" if ((x + z) % 2 == 0) else "minecraft:sand"
                else:
                    mat = "minecraft:stone"
                world.set(x, y, z, mat)
            for y in range(bed_y + 1, BROOK_WATER_Y + 1):
                world.set(x, y, z, "minecraft:water[level=0]")
            for y in range(BROOK_WATER_Y + 1, 65):
                world.set(x, y, z, AIR)

    # 3. Grounded solid stone-brick & deepslate abutments on both banks (X=112..114, 122..124) down to Y=58
    for x in (112, 113, 114, 122, 123, 124):
        for z in range(BRIDGE_Z0, BRIDGE_Z1 + 1):
            for y in range(58, 65):
                if y <= 60:
                    mat = "minecraft:cobbled_deepslate" if ((x + y + z) % 3 != 0) else "minecraft:deepslate_bricks"
                elif y == 64:
                    if z in (BRIDGE_Z0, BRIDGE_Z1):
                        mat = "minecraft:stone_bricks"
                    elif x in (112, 124):
                        mat = "minecraft:cobblestone" if (z in (79, 80, 81)) else "minecraft:stone_bricks"
                    else:
                        mat = "minecraft:spruce_planks" if (z in (78, 79, 80, 81, 82)) else "minecraft:stone_bricks"
                else:
                    mat = _pick_stone_brick(x, y, z, seed + 51)
                world.set(x, y, z, mat)

    # 4. Graceful arch soffit & crossbeams spanning X=115..121 (zero floating blocks!)
    for z in range(BRIDGE_Z0, BRIDGE_Z1 + 1):
        # Haunch corbels at X=115 & X=121 (solidly attached to abutment piers at X=114 & X=122)
        world.set(115, 63, z, "minecraft:stone_brick_stairs[facing=east,half=top]")
        world.set(121, 63, z, "minecraft:stone_brick_stairs[facing=west,half=top]")
        # Full crossbeams at X=115 & X=121 (Y=64) supporting stairs & deck edges cleanly
        beam_mat = "minecraft:stone_bricks" if z in (BRIDGE_Z0, BRIDGE_Z1) else "minecraft:spruce_log[axis=z]"
        world.set(115, 64, z, beam_mat)
        world.set(121, 64, z, beam_mat)
        # Upper arch ribs at X=116 & X=120 (Y=64 top slab touches Y=65 deck cleanly)
        rib_mat = "minecraft:stone_brick_slab[type=top]" if z in (BRIDGE_Z0, BRIDGE_Z1) else "minecraft:spruce_slab[type=top]"
        world.set(116, 64, z, rib_mat)
        world.set(120, 64, z, rib_mat)
        # Outer rim arch trim at center crown X=117..119 (Y=64 top slab keeps 3 blocks visual clearance over water)
        if z in (BRIDGE_Z0, BRIDGE_Z1):
            for x in (117, 118, 119):
                world.set(x, 64, z, "minecraft:stone_brick_slab[type=top]")

    # 5. Gentle walkable arched deck across Z=78..82 (5 blocks wide)
    # X=112..113 & 123..124 already full blocks at Y=64 (walk surface 65.0)
    # X=114 & 122: spruce bottom slab at Y=65 (walk surface 65.5) over solid Y=64 deck support
    # X=115 & 121: spruce stairs facing center at Y=65 (walk surface 65.5 -> 66.0) over solid Y=64 beams
    # X=116..120: spruce plank / stripped log center deck at Y=65 (walk surface 66.0)
    for z in range(78, 83):
        world.set(114, 65, z, "minecraft:spruce_slab[type=bottom]")
        world.set(122, 65, z, "minecraft:spruce_slab[type=bottom]")
        world.set(115, 65, z, "minecraft:spruce_stairs[facing=east,half=bottom]")
        world.set(121, 65, z, "minecraft:spruce_stairs[facing=west,half=bottom]")
        for x in range(116, 121):
            if x == 118 and z in (78, 82):
                deck_mat = "minecraft:stripped_spruce_log[axis=z]"
            elif x in (116, 120):
                deck_mat = "minecraft:stripped_spruce_log[axis=z]"
            else:
                deck_mat = "minecraft:spruce_planks"
            world.set(x, 65, z, deck_mat)

    # 6. Side railings along Z=77 and Z=83:
    # stone_brick_wall corner ends + spruce_fence rails + 4 warm corner lantern[hanging=false] posts
    for z in (BRIDGE_Z0, BRIDGE_Z1):
        # Corner wall posts grounded solidly on Y=64 stone_bricks
        for cx in (BRIDGE_X0, BRIDGE_X1):
            world.set(cx, 65, z, "minecraft:stone_brick_wall")
            world.set(cx, 66, z, "minecraft:stone_brick_wall")
            world.set(cx, 67, z, "minecraft:lantern[hanging=false]")
        # Approach fence rails at Y=65 (on solid Y=64 stone_bricks)
        for fx in (113, 114, 122, 123):
            world.set(fx, 65, z, "minecraft:spruce_fence")
        # Raised arch curb (Y=65) + continuous spruce_fence railing (Y=66) across X=115..121
        for rx in range(115, 122):
            curb = "minecraft:chiseled_stone_bricks" if rx == 118 else _pick_stone_brick(rx, 65, z, seed + 83)
            world.set(rx, 65, z, curb)
            world.set(rx, 66, z, "minecraft:spruce_fence")

    # 7. Guarantee crisp walkable trail connection right onto bridge entrances (X=110..111, 125..126)
    for x in (110, 111, 125, 126):
        for z in range(78, 83):
            if world.get(x, 64, z) == AIR:
                world.set(x, 64, z, "minecraft:gravel" if ((x + z) % 2 == 0) else "minecraft:dirt_path")
            for y in range(65, 70):
                world.set(x, y, z, AIR)

    return True


# ---------------------------------------------------------------------------
# Flora, Bush, AFK Garden & Lamp Helpers
# ---------------------------------------------------------------------------
def _place_bush_cluster(
    world: SparseWorld,
    cx: int,
    cz: int,
    rng: np.random.Generator,
    south_pts: np.ndarray,
    east_pts: np.ndarray,
    brook_pts: np.ndarray,
    bush_pal: Sequence[str],
    max_height: int = 2,
    respect_exclusion: bool = True,
) -> bool:
    """Place a low organic persistent leaf bush hugging natural ground."""
    if respect_exclusion and _in_any_exclusion(cx, cz, STRICT_EXCLUSION_RECTS, margin=2):
        return False
    if _dist_to_trails(cx, cz, south_pts, east_pts) < 4.0:
        return False
    if _min_dist_to_polyline(cx, cz, brook_pts) < 3.6:
        return False
    gy = world.find_ground(cx, cz, ignore_foliage=True)
    if gy is None or not _is_lush_ground_block(world.get(cx, gy, cz)):
        return False
    if world.get(cx, gy + 1, cz) != AIR:
        return False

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
            if not (2 <= wx < world.size_x - 2 and 2 <= wz < world.size_z - 2):
                continue
            if respect_exclusion and _in_any_exclusion(wx, wz, STRICT_EXCLUSION_RECTS, margin=1):
                continue
            if _dist_to_trails(wx, wz, south_pts, east_pts) < 3.0:
                continue
            if _min_dist_to_polyline(wx, wz, brook_pts) < 2.8:
                continue
            lgy = world.find_ground(wx, wz, ignore_foliage=True)
            if lgy is None or not _is_lush_ground_block(world.get(wx, lgy, wz)):
                continue
            if world.get(wx, lgy + 1, wz) == AIR:
                world.set(wx, lgy + 1, wz, bush_pal[int(rng.integers(0, len(bush_pal)))])
                placed += 1
                if max_height >= 2 and dist_n < 0.35 and rng.random() < 0.62 and world.get(wx, lgy + 2, wz) == AIR:
                    world.set(wx, lgy + 2, wz, bush_pal[int(rng.integers(0, len(bush_pal)))])
    return placed > 0


def _dress_afk_exterior_garden(world: SparseWorld, rng: np.random.Generator) -> Tuple[int, int]:
    """Low flowering azalea bushes, wildflowers, ferns & moss outside W/N/S AFK walls.

    Stepped strictly >= 2 blocks back from the wall rim (X<=39, Z<=69, Z>=91) and max 1 block tall
    so players can never parkour over the AFK Sanctuary fence.
    """
    azalea_leaves = (
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    flower_pal = (
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
        "minecraft:dandelion",
        "minecraft:allium",
        "minecraft:azure_bluet",
        "minecraft:fern",
    )

    # Curated low 1-block-tall flowering azalea accents along W, N, and S outer perimeter
    bush_spots = (
        # West (X <= 38)
        (37, 73), (38, 79), (37, 85),
        # North (Z <= 68)
        (43, 67), (50, 68), (56, 67),
        # South (Z >= 92)
        (43, 93), (50, 92), (56, 93),
    )
    bushes = 0
    for bx, bz in bush_spots:
        if not (bx <= 39 or bz <= 69 or bz >= 91):
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is None or not _is_lush_ground_block(world.get(bx, gy, bz)):
            continue
        if world.get(bx, gy + 1, bz) != AIR:
            continue
        # Low 1-block mound strictly outside rim (X<=39, Z<=69, Z>=91) and clear of Plaza (X<=58)
        offsets = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
        placed_any = False
        for dx, dz in offsets:
            if dx != 0 and dz != 0:
                continue
            wx, wz = bx + dx, bz + dz
            # Strict anti-parkour perimeter guard!
            inside_wall_buffer = (wx >= 40 and wx <= 60 and wz >= 70 and wz <= 90)
            if inside_wall_buffer or wx > 58:
                continue
            if dx != 0 or dz != 0:
                if rng.random() > 0.55:
                    continue
            lgy = world.find_ground(wx, wz, ignore_foliage=True)
            if lgy is None or not _is_lush_ground_block(world.get(wx, lgy, wz)):
                continue
            if world.get(wx, lgy + 1, wz) == AIR:
                mat = azalea_leaves[1] if rng.random() < 0.58 else azalea_leaves[0]
                world.set(wx, lgy + 1, wz, mat)
                placed_any = True
        if placed_any:
            bushes += 1

    # Soft moss patches, ferns & wildflowers hugging outside W/N/S AFK walls (never inside X=40..60, Z=70..90)
    flora = 0
    for z in range(AFK_WALL_Z0 - 5, AFK_WALL_Z1 + 6):
        for x in range(AFK_WALL_X0 - 5, AFK_WALL_X1):
            # Stay strictly outside the rim buffer (X<=39, Z<=69, Z>=91) and clear of Plaza (X<=58)
            if not (x <= 39 or z <= 69 or z >= 91):
                continue
            if x > 58:
                continue
            if not (2 <= x < world.size_x - 2 and 2 <= z < world.size_z - 2):
                continue
            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None or not _is_lush_ground_block(world.get(x, gy, z)):
                continue
            # Flush moss patch variation
            if rng.random() < 0.34:
                world.set(x, gy, z, "minecraft:moss_block")
            if world.get(x, gy + 1, z) != AIR:
                continue
            roll = float(rng.random())
            if roll < 0.24:
                world.set(x, gy + 1, z, flower_pal[int(rng.integers(0, len(flower_pal)))])
                flora += 1
            elif roll < 0.38:
                world.set(x, gy + 1, z, "minecraft:moss_carpet")
                flora += 1

    return bushes, flora


def _has_adjacent_water(world: SparseWorld, x: int, y: int, z: int) -> bool:
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if _is_water_block(world.get(x + dx, y, z + dz)):
            return True
    return False


def _dress_brook_life(world: SparseWorld, brook_pts: np.ndarray, rng: np.random.Generator) -> int:
    """Place lily_pad, sugar_cane, fern, and moss_carpet strictly on valid supports along the brook."""
    placed = 0
    for z in range(4, world.size_z - 4):
        for x in range(106, min(world.size_x - 4, 140)):
            if _in_rect(x, z, EXCL_BRIDGE, margin=1):
                continue
            if _in_rect(x, z, EXCL_PLAZA, margin=1):
                continue
            bd = _min_dist_to_polyline(x, z, brook_pts)
            if bd > 6.0:
                continue

            # Lily pads strictly on calm surface water (BROOK_WATER_Y)
            if _is_water_block(world.get(x, BROOK_WATER_Y, z)) and world.get(x, BROOK_WATER_Y + 1, z) == AIR:
                if rng.random() < 0.085:
                    world.set(x, BROOK_WATER_Y + 1, z, "minecraft:lily_pad")
                    placed += 1
                continue

            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None or world.get(x, gy + 1, z) != AIR:
                continue
            ground_state = world.get(x, gy, z)

            # Sugar cane strictly on valid soil directly adjacent to water at the same Y
            if _is_sugar_cane_soil(ground_state) and gy == BROOK_WATER_Y and _has_adjacent_water(world, x, gy, z):
                if rng.random() < 0.19:
                    cane_h = int(rng.integers(1, 4))
                    for dy in range(1, cane_h + 1):
                        if world.get(x, gy + dy, z) == AIR:
                            world.set(x, gy + dy, z, "minecraft:sugar_cane")
                            placed += 1
                        else:
                            break
                    continue

            # Soft ferns & moss carpet on damp mossy banks
            if _is_lush_ground_block(ground_state) and bd <= 5.5:
                roll = float(rng.random())
                if roll < 0.085:
                    world.set(x, gy + 1, z, "minecraft:fern")
                    placed += 1
                elif roll < 0.175:
                    world.set(x, gy + 1, z, "minecraft:moss_carpet")
                    placed += 1
    return placed


def _place_trail_lamp_post(
    world: SparseWorld,
    x: int,
    z: int,
    arm_dx: int,
    arm_dz: int,
) -> bool:
    """Build a solidly grounded warm spruce-fence hanging lantern post alongside a trail."""
    if not (2 <= x < world.size_x - 2 and 2 <= z < world.size_z - 2):
        return False
    if _in_rect(x, z, EXCL_PLAZA, margin=0):
        return False
    if _in_rect(x, z, EXCL_NPC, margin=0):
        return False
    if _in_rect(x, z, EXCL_AFK, margin=0):
        return False
    if _in_rect(x, z, EXCL_BRIDGE, margin=0):
        return False

    gy = world.find_ground(x, z, ignore_foliage=True)
    if gy is None or gy <= BROOK_WATER_Y:
        return False
    below_state = world.get(x, gy, z)
    if not world.registry.is_solid(below_state) or _is_water_block(below_state):
        return False
    if not world.registry.is_solid(world.get(x, gy - 1, z)):
        return False

    # Confirm post shaft and hanging lantern arm are unobstructed
    for dy in range(1, 6):
        if world.get(x, gy + dy, z) != AIR:
            return False
    ax, az = x + arm_dx, z + arm_dz
    if not (2 <= ax < world.size_x - 2 and 2 <= az < world.size_z - 2):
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
    targets: Sequence[float],
    offset: float = 3.8,
) -> List[Tuple[int, int, int, int]]:
    """Compute alternating left/right lamp post coords and inward arm vector along a trail."""
    placements: List[Tuple[int, int, int, int]] = []
    axis = 1 if is_south else 0
    for idx, target in enumerate(targets):
        nearest_i = int(np.argmin(np.abs(pts[:, axis] - target)))
        i0 = max(0, nearest_i - 1)
        i1 = min(len(pts) - 1, nearest_i + 1)
        tx = float(pts[i1, 0] - pts[i0, 0])
        tz = float(pts[i1, 1] - pts[i0, 1])
        tlen = max(1e-5, math.hypot(tx, tz))
        tx /= tlen
        tz /= tlen
        nx, nz = -tz, tx
        side = -1.0 if (idx % 2 == 0) else 1.0
        px = int(round(float(pts[nearest_i, 0]) + nx * side * offset))
        pz = int(round(float(pts[nearest_i, 1]) + nz * side * offset))
        in_x, in_z = -nx * side, -nz * side
        if abs(in_x) >= abs(in_z):
            arm_dx = 1 if in_x >= 0 else -1
            arm_dz = 0
        else:
            arm_dx = 0
            arm_dz = 1 if in_z >= 0 else -1
        placements.append((px, pz, arm_dx, arm_dz))
    return placements


# ---------------------------------------------------------------------------
# Public Entry Point 2: Bridge, Trees, Gardens, Brook Life & Lamps
# ---------------------------------------------------------------------------
def build_landscaping_decor(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the arched footbridge, 16-18 custom trees, AFK exterior garden, brook life, boulders, bushes, wildflowers & 8 trail lamps."""
    seed = int(getattr(painter, "seed", 101)) + 4099
    rng = np.random.default_rng(seed)
    south_pts, east_pts, brook_pts = _sample_splines()

    # 1. Charming Arched Timber-and-Stone Footbridge across the brook (X=112..124, Z=77..83)
    bridge_ok = _build_footbridge(world, seed=seed)

    # 2. Custom survival trees (18 hand-composed spruce, oak, cherry; scale 0.65..0.85)
    trees_placed = 0
    tree_anchors: List[Tuple[int, int]] = []
    for tx, tz, species, scale, tseed in TREE_SPECS:
        if not _can_place_tree_at(tx, tz, south_pts, east_pts, brook_pts):
            continue
        gy = world.find_ground(tx, tz, ignore_foliage=True)
        if gy is None or gy <= BROOK_WATER_Y + 1 or not _is_tree_soil_block(world.get(tx, gy, tz)):
            continue
        place_custom_tree(world, (tx, gy, tz), species=species, scale=scale, seed=tseed)
        tree_anchors.append((tx, tz))
        trees_placed += 1

    # 3. 10 proud mossy boulders (radius 1.8..2.6)
    boulders_placed = 0
    boulder_anchors: List[Tuple[int, int]] = []
    for bx, bz, rad, bseed in BOULDER_SPECS:
        if _in_any_exclusion(bx, bz, STRICT_EXCLUSION_RECTS, margin=4):
            continue
        if _dist_to_trails(bx, bz, south_pts, east_pts) < 4.5:
            continue
        if _min_dist_to_polyline(bx, bz, brook_pts) < 4.8:
            continue
        if any(math.hypot(bx - tx, bz - tz) < 4.5 for tx, tz in tree_anchors):
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is None or gy <= BROOK_WATER_Y:
            continue
        place_boulder(world, (bx, gy, bz), radius=rad, seed=bseed, painter=painter)
        boulder_anchors.append((bx, bz))
        boulders_placed += 1

    # 4. AFK Sanctuary exterior garden dressing (strictly stepped back X<=39, Z<=69, Z>=91)
    afk_bushes, afk_flora = _dress_afk_exterior_garden(world, rng)

    # 5. 28 organic meadow bushes clustered near trees, boulders & framing slopes
    bush_pal = (
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    bush_candidates: List[Tuple[int, int]] = []
    for ax, az in tree_anchors:
        for _ in range(3):
            ang = float(rng.uniform(0.0, math.tau))
            dist = float(rng.uniform(3.4, 6.2))
            bush_candidates.append((int(round(ax + math.cos(ang) * dist)), int(round(az + math.sin(ang) * dist))))
    for ax, az in boulder_anchors:
        for _ in range(2):
            ang = float(rng.uniform(0.0, math.tau))
            dist = float(rng.uniform(2.8, 4.4))
            bush_candidates.append((int(round(ax + math.cos(ang) * dist)), int(round(az + math.sin(ang) * dist))))

    bushes_placed = afk_bushes
    used_bush: List[Tuple[int, int]] = []
    meadow_target = 28
    meadow_bushes = 0
    for bx, bz in bush_candidates:
        if any(math.hypot(bx - ux, bz - uz) < 4.0 for ux, uz in used_bush):
            continue
        if _place_bush_cluster(world, bx, bz, rng, south_pts, east_pts, brook_pts, bush_pal, max_height=2):
            used_bush.append((bx, bz))
            meadow_bushes += 1
        if meadow_bushes >= meadow_target:
            break
    # Top up organically if any candidate hit an edge/exclusion
    if meadow_bushes < meadow_target:
        for _ in range(220):
            if meadow_bushes >= meadow_target:
                break
            bx = int(rng.integers(10, world.size_x - 10))
            bz = int(rng.integers(10, world.size_z - 10))
            if any(math.hypot(bx - ux, bz - uz) < 4.5 for ux, uz in used_bush):
                continue
            if _place_bush_cluster(world, bx, bz, rng, south_pts, east_pts, brook_pts, bush_pal, max_height=2):
                used_bush.append((bx, bz))
                meadow_bushes += 1
    bushes_placed += meadow_bushes

    # 6. 8 evenly spaced warm trail lamp posts (4 South, 4 East; solidly grounded)
    lamps_placed = 0
    south_lamps = _sample_lamp_positions_for_trail(
        south_pts, is_south=True, targets=(108.0, 121.0, 134.0, 147.0), offset=3.8
    )
    east_lamps = _sample_lamp_positions_for_trail(
        east_pts, is_south=False, targets=(107.0, 128.0, 140.0, 151.0), offset=3.8
    )
    for lx, lz, adx, adz in south_lamps + east_lamps:
        if _place_trail_lamp_post(world, lx, lz, adx, adz):
            lamps_placed += 1
            continue
        # Gentle fallback search ±1 block perpendicular/along trail if a bush/rock obstructed exact cell
        for dshift in (1, -1, 2, -2):
            if _place_trail_lamp_post(world, lx + dshift * abs(adz), lz + dshift * abs(adx), adx, adz):
                lamps_placed += 1
                break

    # 7. Brook bank life (lily_pad, sugar_cane, fern, moss_carpet on strictly valid supports)
    brook_flora = _dress_brook_life(world, brook_pts, rng)

    # 8. Lush natural meadow wildflower & grass drifts (350+ total!)
    flowers_placed = afk_flora + brook_flora
    for z in range(6, world.size_z - 6):
        for x in range(6, world.size_x - 6):
            if _in_any_exclusion(x, z, STRICT_EXCLUSION_RECTS, margin=0):
                continue
            if _dist_to_trails(x, z, south_pts, east_pts) < 2.9:
                continue
            if _min_dist_to_polyline(x, z, brook_pts) < 3.2:
                continue

            drift = blob_noise_3d_hash(x, 0, z, scale=11.5, seed=seed + 31)
            detail = blob_noise_3d_hash(x, 1, z, scale=4.5, seed=seed + 79)
            if drift < 0.48:
                continue
            chance = 0.042 + (drift - 0.48) * 0.115
            if rng.random() > chance:
                continue

            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None or gy <= BROOK_WATER_Y:
                continue
            if not _is_lush_ground_block(world.get(x, gy, z)):
                continue
            if world.get(x, gy + 1, z) != AIR:
                continue

            sp_noise = blob_noise_3d_hash(x, 2, z, scale=13.0, seed=seed + 193)
            if detail > 0.44:
                if sp_noise < 0.24:
                    flora = "minecraft:dandelion"
                elif sp_noise < 0.44:
                    flora = "minecraft:oxeye_daisy"
                elif sp_noise < 0.64:
                    flora = "minecraft:cornflower"
                elif sp_noise < 0.80:
                    flora = "minecraft:azure_bluet"
                elif sp_noise < 0.92:
                    flora = "minecraft:poppy"
                else:
                    flora = "minecraft:allium"
            else:
                flora = "minecraft:fern" if (drift > 0.66 and sp_noise < 0.36) else "minecraft:short_grass"

            world.set(x, gy + 1, z, flora)
            flowers_placed += 1

    return {
        "trees": trees_placed,
        "bushes": bushes_placed,
        "flowers": flowers_placed,
        "boulders": boulders_placed,
        "trail_lamps": lamps_placed,
        "bridge": bridge_ok,
    }
