"""Suncrest Grove — Landscape & SE Meadow Lake architect (SMP Spawn v3, 160x160x128).

Exports:
  - build_landscape_base(world: SparseWorld, painter: MaterialPainter) -> dict
  - build_landscaping_decor(world: SparseWorld, painter: MaterialPainter) -> dict

Design:
  - Bright sunlit rolling meadow valley (Y=64..76) rising softly behind the North
    NPC Cloister (Z=24..44), the NW ridge, and cradling the SW AFK Amphitheater.
  - Organic shallow SE Meadow Lake (water Y=62, bed Y=58..61) with gentle walkable
    shores strictly outside PLAZA/NPC/AFK exclusion rectangles.
  - Unified feathered South & East contour trails blending dirt_path, coarse_dirt,
    gravel, and scattered smooth_sandstone/cobblestone seam pebbles cleanly out
    of the circular courtyard (R~=18..22).
  - Oak timber fishing pier on the NW lake shore with grounded pilings, lanterns,
    barrel BlockEntity, and a short shore spur to the East trail.
  - Varied custom broadleaf canopy trees (oak, cherry, custom birch) + 3 NW spruce
    accents, 10 mossy limestone/calcite boulders, 30+ organic bushes, 500+
    coherent wildflower/grass drifts, foundation greenery, and 8 sandstone-and-oak
    trail streetlamps (using vanilla `minecraft:sandstone_wall`).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter

from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash, domain_warp_2d, fbm_2d, value_noise_2d
from world_mcp.organics import place_boulder, place_custom_tree
from world_mcp.sparse_world import AIR, SparseWorld
from world_mcp.terrain import catmull_rom_spline, compute_slope_deg

from . import config as cfg


# ---------------------------------------------------------------------------
# Geometry & exclusion helpers
# ---------------------------------------------------------------------------
def _in_rect(x: float, z: float, rect: Tuple[int, int, int, int], pad: float = 0.0) -> bool:
    x0, z0, x1, z1 = rect
    return (x0 - pad) <= x <= (x1 + pad) and (z0 - pad) <= z <= (z1 + pad)


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(1e-5, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _min_dist_to_polyline(pts: np.ndarray, xx: np.ndarray, yy: np.ndarray) -> np.ndarray:
    """Vectorized minimum Euclidean distance from grid (xx, yy) to polyline pts (N, 2)."""
    dist2 = np.full(xx.shape, 1e9, dtype=np.float32)
    # Stride lightly for speed while keeping sub-block accuracy on dense spline
    step = max(1, len(pts) // 90)
    for i in range(0, len(pts), step):
        px, pz = float(pts[i, 0]), float(pts[i, 1])
        d2 = (xx - px) ** 2 + (yy - pz) ** 2
        np.minimum(dist2, d2, out=dist2)
    return np.sqrt(dist2)


def _point_dist_to_polyline(x: float, z: float, pts: np.ndarray) -> float:
    dx = pts[:, 0] - x
    dz = pts[:, 1] - z
    return float(np.sqrt(np.min(dx * dx + dz * dz)))


def _lake_norm_radius(xx: np.ndarray, yy: np.ndarray, seed: int = 3107) -> np.ndarray:
    """Domain-warped normalized elliptical radius around SE Meadow Lake (<1.0 inside)."""
    h, w = xx.shape
    cx, cz = cfg.LAKE_CENTER
    # Slight shrink factor (0.90) keeps organic lobes neatly inside EXCL_LAKE
    rx = cfg.LAKE_RX * 0.90
    rz = cfg.LAKE_RZ * 0.90
    dx = (xx - cx) / rx
    dz = (yy - cz) / rz
    ang = np.arctan2(dz, dx)
    wobble = (
        0.11 * np.sin(ang * 3.0 + seed * 0.17)
        + 0.06 * np.cos(ang * 5.0 - seed * 0.31)
        + 0.03 * np.sin(ang * 7.0 + seed * 0.11)
    )
    n_warp = (fbm_2d(h, w, base_scale=24.0, octaves=3, seed=seed) - 0.5) * 0.24
    base_r = np.sqrt(dx * dx + dz * dz)
    # Gently nudge the NW pier cove inward slightly at Z=105..107, X=106..110 so shore meets X=105 cleanly
    cove_d2 = ((xx - 109.0) / 5.5) ** 2 + ((yy - 106.0) / 4.2) ** 2
    cove_pull = 0.22 * np.exp(-cove_d2)
    return base_r + wobble + n_warp - cove_pull


def _shore_spur_points() -> np.ndarray:
    """Gentle curved spur connecting the East trail near (108, 82) to the pier entrance (104, 106)."""
    ctrl = [
        (109.0, 79.5),
        (107.0, 82.0),
        (104.0, 89.0),
        (102.5, 96.5),
        (103.0, 103.0),
        (104.5, 106.0),
        (105.5, 106.0),
    ]
    return catmull_rom_spline(ctrl, samples_per_seg=18)


def _eval_trails() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    south = catmull_rom_spline(cfg.SOUTH_TRAIL_CTRL, samples_per_seg=28)
    east = catmull_rom_spline(cfg.EAST_TRAIL_CTRL, samples_per_seg=28)
    spur = _shore_spur_points()
    return south, east, spur


def _is_water_block(state: str) -> bool:
    return state == "minecraft:water" or state.startswith("minecraft:water[")


def _is_valid_sugar_cane_soil(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in (
        "minecraft:grass_block",
        "minecraft:dirt",
        "minecraft:coarse_dirt",
        "minecraft:rooted_dirt",
        "minecraft:sand",
    )


def _is_valid_plant_soil(state: str) -> bool:
    base = state.split("[", 1)[0]
    return base in (
        "minecraft:grass_block",
        "minecraft:moss_block",
        "minecraft:dirt",
        "minecraft:coarse_dirt",
        "minecraft:rooted_dirt",
    )


# ---------------------------------------------------------------------------
# Phase 1: Base Heightfield, SE Lake & Unified Trails
# ---------------------------------------------------------------------------
def build_landscape_base(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Sculpt sunlit 160x160 meadow valley, shallow SE lake, graded pads, and feathered trails."""
    seed = 3107
    w, h = world.size_x, world.size_z
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")

    # 1. Smooth sunlit rolling meadow base (Y=64..76)
    f_lg = fbm_2d(h, w, base_scale=46.0, octaves=4, persistence=0.50, seed=seed)
    f_lg = domain_warp_2d(f_lg, strength=10.0, scale=36.0, seed=seed + 19)
    f_md = fbm_2d(h, w, base_scale=22.0, octaves=3, persistence=0.45, seed=seed + 47)

    # Calm central valley elevation around 65.4 with gentle rolling hills
    elev = 64.4 + f_lg * 3.4 + (f_md - 0.5) * 1.4

    # Soft North backdrop hill behind NPC Cloister (Z=24..44) so rear windows see lush green rises
    n_rise = 1.0 - _smoothstep(18.0, 50.0, yy)
    n_band = np.exp(-((xx - 78.0) / 52.0) ** 2)
    elev += n_rise * (4.2 + 3.2 * n_band + 1.8 * f_lg)

    # NW high ridge (X<48, Z<52) — cozy elevated frame for 3 spruce accents & oaks
    nw_d = np.sqrt(((xx - 16.0) / 48.0) ** 2 + ((yy - 16.0) / 48.0) ** 2)
    nw_rise = 1.0 - _smoothstep(0.15, 1.05, nw_d)
    elev += nw_rise * (5.6 + 2.4 * f_lg)

    # SW hill cradle behind AFK Amphitheater (50, 86)
    sw_d = np.sqrt(((xx - 18.0) / 40.0) ** 2 + ((yy - 112.0) / 44.0) ** 2)
    sw_rise = 1.0 - _smoothstep(0.12, 1.02, sw_d)
    elev += sw_rise * (5.0 + 2.2 * f_md)

    # Subtle outer NE and Far-South frame rises (keeping South & East trails open & inviting)
    ne_d = np.sqrt(((xx - 144.0) / 36.0) ** 2 + ((yy - 18.0) / 36.0) ** 2)
    elev += (1.0 - _smoothstep(0.1, 1.0, ne_d)) * (3.6 + 1.5 * f_md)

    fs_d = np.sqrt(((xx - 34.0) / 42.0) ** 2 + ((yy - 148.0) / 34.0) ** 2)
    elev += (1.0 - _smoothstep(0.15, 1.0, fs_d)) * (3.0 + 1.2 * f_lg)

    # Gentle softening near South/East trails so meadows stay open and inviting
    south_pts, east_pts, spur_pts = _eval_trails()
    d_south = _min_dist_to_polyline(south_pts, xx, yy)
    d_east = _min_dist_to_polyline(east_pts, xx, yy)
    d_spur = _min_dist_to_polyline(spur_pts, xx, yy)
    d_main_trail = np.minimum(d_south, d_east)

    # Keep rolling hills softly capped in Y=64..76
    elev = np.clip(elev, 64.0, 75.8)

    # 2. SE Meadow Lake basin (strictly outside EXCL_PLAZA, EXCL_NPC, EXCL_AFK)
    r_lake = _lake_norm_radius(xx, yy, seed=seed + 101)
    # Build strict legal lake mask clipped cleanly inside EXCL_LAKE and outside other zones
    ex_p = cfg.EXCL_PLAZA
    ex_n = cfg.EXCL_NPC
    ex_a = cfg.EXCL_AFK
    ex_l = cfg.EXCL_LAKE
    in_other_excl = (
        ((xx >= ex_p[0]) & (xx <= ex_p[2]) & (yy >= ex_p[1]) & (yy <= ex_p[3]))
        | ((xx >= ex_n[0]) & (xx <= ex_n[2]) & (yy >= ex_n[1]) & (yy <= ex_n[3]))
        | ((xx >= ex_a[0]) & (xx <= ex_a[2]) & (yy >= ex_a[1]) & (yy <= ex_a[3]))
    )
    in_lake_box = (xx >= ex_l[0]) & (xx <= ex_l[2]) & (yy >= ex_l[1]) & (yy <= ex_l[3])
    # Also guarantee NW pier abutment (X<=105, Z=104..108) stays walkable dry bank at Y=63
    pier_bank = (xx <= 105.5) & (yy >= 104.0) & (yy <= 108.0)

    # Soft depression around the entire lake so shores slope gently (never cliffs!)
    outer_slope = 1.0 - _smoothstep(0.92, 1.58, r_lake)
    elev = elev * (1.0 - outer_slope * 0.78) + 63.4 * (outer_slope * 0.78)

    # Smooth concave underwater basin (bed Y=58..61) with gentle walkable shore lip
    in_water_candidate = (r_lake < 0.96) & in_lake_box & (~in_other_excl) & (~pier_bank)
    bed_depth_t = np.clip(1.0 - r_lake / 0.96, 0.0, 1.0)
    bed_noise = (fbm_2d(h, w, base_scale=14.0, octaves=2, seed=seed + 223) - 0.5) * 0.8
    target_bed = 61.35 - (bed_depth_t ** 0.82) * 3.1 + bed_noise
    target_bed = np.clip(target_bed, 58.1, 61.3)
    elev = np.where(in_water_candidate, target_bed, elev)

    # Multi-tier walkable shoreline (62 -> 63 -> 64) eliminating steep banks and supporting sugar cane!
    dist_to_water = distance_transform_edt(~in_water_candidate).astype(np.float32)
    shore_outer = 1.0 - _smoothstep(0.0, 8.5, dist_to_water)
    shore_target = 61.9 + np.clip(dist_to_water / 8.5, 0.0, 1.0) * 3.1
    elev = np.where(
        (~in_water_candidate) & (~in_other_excl),
        elev * (1.0 - shore_outer * 0.92) + shore_target * (shore_outer * 0.92),
        elev,
    )

    # 3. Grade crisp smooth pads (Courtyard, North NPC Cloister crescent, SW AFK rim)
    # 3a. Courtyard (80, 80) radius 19.5 -> Y=66
    r_plaza = np.sqrt((xx - cfg.PLAZA_CX) ** 2 + (yy - cfg.PLAZA_CZ) ** 2)
    plaza_blend = 1.0 - _smoothstep(19.5, 29.0, r_plaza)
    elev = elev * (1.0 - plaza_blend) + float(cfg.PLAZA_Y) * plaza_blend

    # 3b. North NPC Cloister crescent (Z=44..62, X=62..98) -> Y=67
    dx_n = np.maximum(0.0, np.maximum(62.0 - xx, xx - 98.0))
    dz_n = np.maximum(0.0, np.maximum(44.0 - yy, yy - 62.0))
    d_npc = np.sqrt(dx_n * dx_n + dz_n * dz_n)
    # Keep feather south toward courtyard tight (Z=62..64) so courtyard stays cleanly Y=66
    npc_blend = 1.0 - _smoothstep(0.0, 9.5, d_npc)
    npc_blend = np.where(yy > 61.5, npc_blend * (1.0 - _smoothstep(61.5, 65.0, yy)), npc_blend)
    elev = elev * (1.0 - npc_blend) + float(cfg.NPC_WALKWAY_Y) * npc_blend

    # 3c. SW AFK Amphitheater outer rim (50, 86), radius 11.5 -> Y=66
    # Leave inner pit flat at Y=66 so part_npc_and_afk.py carves the bowl cleanly with zero hillside overhang
    r_afk = np.sqrt((xx - cfg.AFK_CX) ** 2 + (yy - cfg.AFK_CZ) ** 2)
    afk_blend = 1.0 - _smoothstep(11.5, 20.5, r_afk)
    elev = elev * (1.0 - afk_blend) + float(cfg.AFK_RIM_Y) * afk_blend

    # 4. Gentle trail leveling (never touch water, plaza, NPC, or AFK inner zones)
    smooth_elev = gaussian_filter(elev, sigma=3.5)
    trail_lvl = 1.0 - _smoothstep(1.8, 6.5, np.minimum(d_main_trail, d_spur))
    trail_ok = (~in_water_candidate) & (r_plaza > 18.8) & (d_npc > 0.5) & (r_afk > 11.5)
    elev = np.where(trail_ok, elev * (1.0 - trail_lvl * 0.72) + smooth_elev * (trail_lvl * 0.72), elev)
    # Guarantee dry walkable trail clearance near East edge and lake spur
    spur_dry = (d_spur <= 2.6) & (~in_water_candidate)
    elev = np.where(spur_dry, np.maximum(elev, 63.0), elev)
    main_dry = (d_main_trail <= 3.2) & (~in_water_candidate)
    elev = np.where(main_dry, np.clip(elev, 64.0, 67.5), elev)

    # Final clamp: keep meadow in [64, 76], lake bed [58, 61], and gentle walkable shore [62 -> 63]
    elev = np.where(
        in_water_candidate,
        np.clip(elev, 58.0, 61.3),
        np.where(
            dist_to_water <= 2.0,
            np.clip(elev, 62.0, 62.4),
            np.where(dist_to_water <= 4.4, np.clip(elev, 62.8, 63.4), np.clip(elev, 64.0, 76.0)),
        ),
    )

    # Re-pin exact crisp pads after Gaussian smoothing so height contract is exact
    elev = np.where(r_plaza <= 19.5, float(cfg.PLAZA_Y), elev)
    elev = np.where((xx >= 62.0) & (xx <= 98.0) & (yy >= 44.0) & (yy <= 61.0), float(cfg.NPC_WALKWAY_Y), elev)
    elev = np.where(r_afk <= 11.5, float(cfg.AFK_RIM_Y), elev)
    # Fill the small SW lawn dimple between AFK Amphitheater and South arrival trail flush to Y=66
    elev = np.where((xx >= 52.0) & (xx <= 66.0) & (yy >= 98.0) & (yy <= 112.0), np.maximum(elev, float(cfg.PLAZA_Y)), elev)
    # Guarantee NW pier abutment right at X=105, Z=105..107 is Y=63 dry lip & X>=107 is submerged
    elev = np.where((xx >= 104.0) & (xx <= 105.0) & (yy >= 105.0) & (yy <= 107.0), 63.0, elev)
    elev = np.where((xx >= 107.0) & (xx <= 117.0) & (yy >= 105.0) & (yy <= 107.0), np.minimum(elev, 60.2), elev)

    heights_int = np.rint(elev).astype(np.int32)
    slope = compute_slope_deg(elev)

    # 5. Coherent geological & meadow surface palette (zero harsh contour ribbons!)
    palette = [
        "minecraft:air",              # 0
        "minecraft:bedrock",          # 1
        "minecraft:stone",            # 2
        "minecraft:andesite",         # 3
        "minecraft:calcite",          # 4
        "minecraft:grass_block",      # 5
        "minecraft:moss_block",       # 6
        "minecraft:dirt",             # 7
        "minecraft:coarse_dirt",      # 8
        "minecraft:dirt_path",        # 9
        "minecraft:gravel",           # 10
        "minecraft:sand",             # 11
        "minecraft:clay",             # 12
        "minecraft:cobblestone",      # 13
        "minecraft:smooth_sandstone", # 14
        "minecraft:water[level=0]",   # 15
    ]

    blob_lg = value_noise_2d(h, w, scale=26.0, seed=seed + 503)
    blob_md = value_noise_2d(h, w, scale=11.0, seed=seed + 617)
    blob_sm = value_noise_2d(h, w, scale=5.0, seed=seed + 733)
    blob_mix = blob_lg * 0.65 + blob_md * 0.35

    top_idx = np.full((h, w), 5, dtype=np.uint8)   # grass_block
    sub_idx = np.full((h, w), 7, dtype=np.uint8)   # dirt
    deep_idx = np.full((h, w), 2, dtype=np.uint8)  # stone

    # Subtle tilted strata underground
    strata = np.sin((elev + blob_lg * 10.0) * 0.28)
    deep_idx[strata > 0.42] = 3  # andesite
    deep_idx[(elev > 69.0) & (strata < -0.58)] = 4  # calcite deep vein

    # Coherent lush moss sweeps across sunlit meadow slopes (NO confetti!)
    moss_sweep = (blob_mix > 0.59) & (heights_int >= 64) & (r_plaza > 19.0)
    top_idx[moss_sweep] = 6  # moss_block

    # Keep rolling meadow pure lush grass + coherent moss sweeps (calcite lives in boulders, never snow-like slabs!)

    # SE Lake shoreline (gentle walkable sand/gravel/grass/moss bank supporting sugar cane)
    shore_ring = (heights_int >= 62) & (heights_int <= 63) & (dist_to_water <= 3.6) & (~in_other_excl)
    top_idx[shore_ring & (blob_md < 0.42)] = 11  # sand
    top_idx[shore_ring & (blob_md >= 0.42) & (blob_md < 0.64)] = 10  # gravel
    top_idx[shore_ring & (blob_md >= 0.64) & (blob_md < 0.84)] = 5   # grass_block (natural reed bank!)
    top_idx[shore_ring & (blob_md >= 0.84)] = 6  # moss_block
    sub_idx[shore_ring] = 7  # dirt solid below sand/gravel (zero gravity issues!)

    # SE Lake bed (Y=58..61) -> sand, gravel, clay, mossy edge pockets
    lake_bed = heights_int <= cfg.LAKE_WATER_Y - 1
    top_idx[lake_bed & (blob_mix < 0.46)] = 11  # sand
    top_idx[lake_bed & (blob_mix >= 0.46) & (blob_mix < 0.72)] = 12  # clay
    top_idx[lake_bed & (blob_mix >= 0.72) & (blob_mix < 0.90)] = 10  # gravel
    top_idx[lake_bed & (blob_mix >= 0.90)] = 6   # moss_block
    sub_idx[lake_bed] = 12  # clay solid support beneath sand & gravel!

    # 6. Unified organically feathered South & East contour trails (+ subtle shore spur)
    trail_warp = (blob_md - 0.5) * 1.6 + (blob_sm - 0.5) * 0.85
    d_south_w = d_south + trail_warp * 0.85
    d_east_w = d_east + trail_warp * 0.85
    d_main_w = np.minimum(d_south_w, d_east_w)
    d_spur_w = d_spur + trail_warp * 0.55

    # Begin blending smoothly right outside the circular courtyard edge (R~=18.2..22.8)
    dry_outside_pads = (heights_int >= 63) & (~lake_bed) & (r_plaza >= 18.2) & (r_afk > 11.4)
    # Keep NPC cloister interior pad clean
    npc_interior = (xx >= 62.0) & (xx <= 98.0) & (yy >= 44.0) & (yy <= 62.0)
    dry_outside_pads &= ~npc_interior

    # Courtyard transition apron (R=18.2..23.2) near trail heads — organic rounded blend, no square bar
    apron = dry_outside_pads & (r_plaza <= 23.2) & (d_main_w <= 3.1)
    apron_mix = blob_md * 0.55 + blob_sm * 0.45
    top_idx[apron & (apron_mix < 0.24)] = 14   # scattered smooth_sandstone seam pebbles
    top_idx[apron & (apron_mix >= 0.24) & (apron_mix < 0.42)] = 13  # cobblestone
    top_idx[apron & (apron_mix >= 0.42) & (apron_mix < 0.78)] = 9   # dirt_path
    top_idx[apron & (apron_mix >= 0.78)] = 10  # gravel

    # Main South & East contour trail spine + feathered edges
    main_core = dry_outside_pads & (r_plaza > 22.0) & (d_main_w <= 2.25)
    main_edge = dry_outside_pads & (r_plaza > 22.0) & (d_main_w > 2.25) & (d_main_w <= 3.25)
    t_mix = blob_lg * 0.38 + blob_md * 0.38 + blob_sm * 0.24
    top_idx[main_core & (t_mix < 0.46)] = 9    # dirt_path
    top_idx[main_core & (t_mix >= 0.46) & (t_mix < 0.72)] = 8   # coarse_dirt
    top_idx[main_core & (t_mix >= 0.72) & (t_mix < 0.89)] = 10  # gravel
    top_idx[main_core & (t_mix >= 0.89) & (blob_sm > 0.58)] = 14  # smooth_sandstone pebble
    top_idx[main_core & (t_mix >= 0.89) & (blob_sm <= 0.58)] = 13  # cobblestone pebble

    # Organic feathered border (never blocky/square!)
    edge_on = main_edge & (blob_sm > (0.36 + (d_main_w - 2.25) * 0.42))
    top_idx[edge_on & (blob_md < 0.55)] = 8    # coarse_dirt
    top_idx[edge_on & (blob_md >= 0.55) & (blob_md < 0.85)] = 10  # gravel
    top_idx[edge_on & (blob_md >= 0.85)] = 14  # occasional sandstone seam stone
    sub_idx[main_core | edge_on] = 7

    # Short gravel & oak-friendly shore path spur connecting East trail to fishing pier (105, 106)
    spur_core = dry_outside_pads & (r_plaza > 20.0) & (d_spur_w <= 1.45) & (yy >= 80.5) & (yy <= 107.0)
    spur_edge = dry_outside_pads & (r_plaza > 20.0) & (d_spur_w > 1.45) & (d_spur_w <= 2.25) & (yy >= 80.5) & (yy <= 107.0)
    top_idx[spur_core & (t_mix < 0.48)] = 10   # gravel
    top_idx[spur_core & (t_mix >= 0.48) & (t_mix < 0.82)] = 9   # dirt_path
    top_idx[spur_core & (t_mix >= 0.82)] = 8   # coarse_dirt
    spur_edge_on = spur_edge & (blob_sm > 0.48)
    top_idx[spur_edge_on] = 10  # feathered gravel edge
    sub_idx[spur_core | spur_edge_on] = 7

    # Biome map: bright meadow across valley, cherry_grove behind cloister, river on lake
    biome_names = [
        "minecraft:meadow",
        "minecraft:cherry_grove",
        "minecraft:river",
    ]
    biome_map = np.zeros((h, w), dtype=np.uint8)
    biome_map[(yy <= 42) & (xx >= 52) & (xx <= 108)] = 1
    biome_map[lake_bed | shore_ring] = 2

    world.terrain_height = elev.astype(np.float32)
    world.water_level = cfg.LAKE_WATER_Y

    blocks_written = world.apply_heightfield_chunked(
        heights=heights_int,
        palette=palette,
        top_idx=top_idx,
        sub_idx=sub_idx,
        deep_idx=deep_idx,
        bedrock_idx=1,
        water_idx=15,
        water_level=cfg.LAKE_WATER_Y,
        biome_map=biome_map,
        biome_names=biome_names,
        sub_depth=3,
    )

    return {
        "min_y": int(heights_int.min()),
        "max_y": int(heights_int.max()),
        "blocks_written": int(blocks_written),
        "lake_water_y": int(cfg.LAKE_WATER_Y),
    }


# ---------------------------------------------------------------------------
# Custom Birch Tree & Mossy Limestone Boulder Helpers
# ---------------------------------------------------------------------------
def _place_leaf_ellipsoid(
    world: SparseWorld,
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    palette: Sequence[str],
    rng: np.random.Generator,
    density: float = 0.80,
    core_d: float = 0.68,
) -> int:
    ix0, ix1 = int(math.floor(cx - rx - 1)), int(math.ceil(cx + rx + 1))
    iy0, iy1 = int(math.floor(cy - ry - 1)), int(math.ceil(cy + ry + 1))
    iz0, iz1 = int(math.floor(cz - rz - 1)), int(math.ceil(cz + rz + 1))
    written = 0
    for y in range(iy0, iy1 + 1):
        for z in range(iz0, iz1 + 1):
            for x in range(ix0, ix1 + 1):
                if not world.in_bounds(x, y, z):
                    continue
                nx = (x - cx) / max(0.5, rx)
                ny = (y - cy) / max(0.5, ry)
                nz = (z - cz) / max(0.5, rz)
                d = nx * nx + ny * ny + nz * nz
                if d > 1.05:
                    continue
                if d > core_d and rng.random() > density:
                    continue
                if world.get(x, y, z) == AIR:
                    mat = palette[int(rng.integers(0, len(palette)))]
                    world.set(x, y, z, mat)
                    written += 1
    return written


def _place_custom_birch(
    world: SparseWorld,
    pos: Tuple[int, int, int],
    scale: float = 0.85,
    seed: int = 1,
) -> int:
    """Airy custom sunlit birch tree (birch_log + layered birch_leaves & oak_leaves canopy)."""
    rng = np.random.default_rng(seed)
    ox, oy, oz = pos
    h = int(round(rng.integers(11, 15) * scale))
    written = 0

    # Ground trunk firmly into sloping meadow
    for dy in range(-2, 1):
        world.set(ox, oy + dy, oz, "minecraft:birch_log[axis=y]")
        written += 1

    # Graceful slender trunk with slight organic lean near top
    lean_ang = float(rng.uniform(0.0, math.tau))
    lx_max = math.cos(lean_ang) * 0.9 * scale
    lz_max = math.sin(lean_ang) * 0.9 * scale
    trunk_top = oy + max(6, h - 2)
    cur_x, cur_z = ox, oz
    for y in range(oy, trunk_top + 1):
        t = (y - oy) / max(1, trunk_top - oy)
        tx = int(round(ox + lx_max * (t * t)))
        tz = int(round(oz + lz_max * (t * t)))
        if (tx != cur_x or tz != cur_z) and y > oy + 2:
            # Bark continuity on step-bends
            world.set(cur_x, y, cur_z, "minecraft:birch_wood")
            written += 1
        world.set(tx, y, tz, "minecraft:birch_log[axis=y]")
        cur_x, cur_z = tx, tz
        written += 1

    leaves = (
        "minecraft:birch_leaves[persistent=true]",
        "minecraft:birch_leaves[persistent=true]",
        "minecraft:birch_leaves[persistent=true]",
        "minecraft:oak_leaves[persistent=true]",
    )

    # Lower airy cloud collar
    mid_y = oy + h * 0.56
    written += _place_leaf_ellipsoid(
        world, ox + lx_max * 0.35, mid_y, oz + lz_max * 0.35,
        2.5 * scale, 1.8 * scale, 2.5 * scale, leaves, rng, density=0.78, core_d=0.62,
    )
    # 4 asymmetric rounded side lobes wrapping thin upper twigs
    for i in range(4):
        ang = (i / 4.0) * math.tau + float(rng.uniform(-0.35, 0.35))
        dist = float(rng.uniform(1.4, 2.2)) * scale
        by = oy + h * float(rng.uniform(0.62, 0.78))
        bx = ox + lx_max * 0.65 + math.cos(ang) * dist
        bz = oz + lz_max * 0.65 + math.sin(ang) * dist
        if i % 2 == 0:
            world.set(int(round(ox + lx_max * 0.6 + math.cos(ang) * 0.9)), int(round(by)), int(round(oz + lz_max * 0.6 + math.sin(ang) * 0.9)), "minecraft:birch_wood")
            written += 1
        written += _place_leaf_ellipsoid(
            world, bx, by + 0.5, bz,
            2.3 * scale, 1.75 * scale, 2.3 * scale, leaves, rng, density=0.80, core_d=0.64,
        )
    # Soft sunlit upper crown dome
    written += _place_leaf_ellipsoid(
        world, cur_x, oy + h * 0.92, cur_z,
        2.6 * scale, 2.0 * scale, 2.6 * scale, leaves, rng, density=0.85, core_d=0.72,
    )
    written += _place_leaf_ellipsoid(
        world, cur_x, oy + h * 1.06, cur_z,
        1.55 * scale, 1.35 * scale, 1.55 * scale, leaves, rng, density=0.88, core_d=0.78,
    )
    return written


def _place_sunlit_boulder(
    world: SparseWorld,
    pos: Tuple[int, int, int],
    radius: float,
    seed: int,
    painter: MaterialPainter,
) -> int:
    """Mossy stone boulder blended softly with coherent calcite limestone veins."""
    written = place_boulder(world, pos, radius=radius, seed=seed, painter=painter)
    ox, oy, oz = pos
    r = int(math.ceil(radius + 2.0))
    for y in range(max(world.min_y, oy - 1), min(world.max_y, oy + r + 1)):
        for z in range(max(world.min_z, oz - r), min(world.max_z, oz + r + 1)):
            for x in range(max(world.min_x, ox - r), min(world.max_x, ox + r + 1)):
                st = world.get(x, y, z)
                if st in ("minecraft:andesite", "minecraft:stone", "minecraft:cobblestone"):
                    n = blob_noise_3d_hash(x, y, z, scale=3.1, seed=seed + 55)
                    if y >= oy and n > 0.64:
                        world.set(x, y, z, "minecraft:calcite")
                    elif n < 0.34:
                        world.set(x, y, z, "minecraft:mossy_cobblestone")
    return written


# ---------------------------------------------------------------------------
# Phase 2: Oak Timber Fishing Pier, Backdrop Grove, Trees, Boulders, Flora, Lamps
# ---------------------------------------------------------------------------
def _build_fishing_pier(world: SparseWorld) -> int:
    """Charming oak timber pier extending NW->SE onto the lake (Z=105..107, X=105..117, deck Y=63)."""
    z0, z1 = cfg.PIER_Z - 1, cfg.PIER_Z + 1  # 105..107
    x0, x1 = cfg.PIER_X_START, cfg.PIER_X_END  # 105..117
    deck_y = cfg.LAKE_WATER_Y + 1  # 63
    written = 0

    # Clear air/flora cleanly above the pier deck
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            for y in range(deck_y + 1, deck_y + 6):
                world.set(x, y, z, AIR)

    # Solid timber deck (Y=63) with cross-beams at piling stations
    piling_xs = (105, 109, 113, 117)
    for x in range(x0, x1 + 1):
        is_beam = x in piling_xs
        for z in range(z0, z1 + 1):
            if is_beam:
                world.set(x, deck_y, z, "minecraft:stripped_oak_log[axis=z]")
            elif z == cfg.PIER_Z:
                world.set(x, deck_y, z, "minecraft:oak_planks")
            else:
                world.set(x, deck_y, z, "minecraft:oak_planks")
            written += 1
            # Ensure water remains cleanly underneath open pier deck (except bank at x=105)
            if x >= 107 and world.get(x, cfg.LAKE_WATER_Y, z) == AIR:
                world.set(x, cfg.LAKE_WATER_Y, z, "minecraft:water[level=0]")

    # Grounded stripped_oak_log pilings extending solidly down to the lake bed
    for px in piling_xs:
        for pz in (z0, z1):
            bed_y = deck_y - 1
            while bed_y > world.min_y + 2:
                st = world.get(px, bed_y, pz)
                if not _is_water_block(st) and st != AIR and world.registry.is_solid(st):
                    break
                bed_y -= 1
            # Anchor 1 block into solid bed for rock-solid grounding
            for py in range(max(world.min_y + 1, bed_y), deck_y + 1):
                world.set(px, py, pz, "minecraft:stripped_oak_log[axis=y]")
                written += 1

    # Subtle side oak_fence bollards and mooring posts
    for px in (109, 113):
        for pz in (z0, z1):
            world.set(px, deck_y + 1, pz, "minecraft:oak_fence")
            written += 1

    # Corner mooring posts at entrance (X=105)
    for pz in (z0, z1):
        world.set(x0, deck_y + 1, pz, "minecraft:stripped_oak_log[axis=y]")
        written += 1

    # Pier-head lantern posts at X=117, Z=105 & Z=107 with 2 warm lanterns
    for pz in (z0, z1):
        world.set(x1, deck_y + 1, pz, "minecraft:stripped_oak_log[axis=y]")
        world.set(x1, deck_y + 2, pz, "minecraft:lantern[hanging=false]")
        written += 2

    # 1 barrel with real BlockEntity on the pier head
    bx, by, bz = 115, deck_y + 1, z0
    world.set(bx, by, bz, "minecraft:barrel[facing=up,open=false]")
    world.set_block_entity(bx, by, bz, {"id": "minecraft:barrel", "Items": []})
    written += 1

    # Smooth landing step right at X=104, Z=106 if shore differs from deck_y
    gy_land = world.find_ground(x0 - 1, cfg.PIER_Z, ignore_foliage=True)
    if gy_land is not None:
        if gy_land < deck_y - 1:
            for py in range(gy_land + 1, deck_y):
                world.set(x0 - 1, py, cfg.PIER_Z, "minecraft:dirt")
            world.set(x0 - 1, deck_y, cfg.PIER_Z, "minecraft:oak_slab[type=bottom]")
        elif gy_land == deck_y - 1:
            world.set(x0 - 1, deck_y, cfg.PIER_Z, "minecraft:oak_slab[type=bottom]")

    return written


def _place_trail_lamps(
    world: SparseWorld,
    south_pts: np.ndarray,
    east_pts: np.ndarray,
) -> int:
    """Place 8 unified warm sandstone-and-oak streetlamps (4 South, 4 East)."""
    lamps_placed = 0

    def _build_one(lx: int, lz: int, arm_dx: int, arm_dz: int) -> bool:
        gy = world.find_ground(lx, lz, ignore_foliage=True)
        if gy is None or gy <= cfg.LAKE_WATER_Y:
            return False
        base_st = world.get(lx, gy, lz)
        if _is_water_block(base_st):
            return False
        # Clear any foliage blocking lamp head
        for dy in range(1, 6):
            st = world.get(lx, gy + dy, lz)
            if st != AIR and world.registry.shape_of(st) in ("leaves", "foliage_cross", "carpet"):
                world.set(lx, gy + dy, lz, AIR)
            arm_st = world.get(lx + arm_dx, gy + dy, lz + arm_dz)
            if arm_st != AIR and world.registry.shape_of(arm_st) in ("leaves", "foliage_cross", "carpet"):
                world.set(lx + arm_dx, gy + dy, lz + arm_dz, AIR)

        # Sleek sandstone-and-oak streetlamp matching courtyard lamps (thin fence arm + copper cap)
        world.set(lx, gy, lz, "minecraft:smooth_sandstone")
        world.set(lx, gy + 1, lz, "minecraft:sandstone_wall")
        world.set(lx, gy + 2, lz, "minecraft:oak_fence")
        world.set(lx, gy + 3, lz, "minecraft:oak_fence")
        world.set(lx, gy + 4, lz, "minecraft:oak_fence")
        world.set(lx, gy + 5, lz, "minecraft:weathered_cut_copper_slab[type=bottom]")
        world.set(lx + arm_dx, gy + 4, lz + arm_dz, "minecraft:oak_fence")
        world.set(lx + arm_dx, gy + 3, lz + arm_dz, "minecraft:lantern[hanging=true]")
        return True

    def _find_lamp_spot(pts: np.ndarray, target_coord: float, is_south: bool, side: int) -> Optional[Tuple[int, int, int, int]]:
        # Pick closest spline point to target Z (South) or target X (East)
        if is_south:
            idx = int(np.argmin(np.abs(pts[:, 1] - target_coord)))
        else:
            idx = int(np.argmin(np.abs(pts[:, 0] - target_coord)))
        cx, cz = float(pts[idx, 0]), float(pts[idx, 1])
        off = 3.8 * side
        if is_south:
            lx, lz = int(round(cx + off)), int(round(cz))
            arm_dx, arm_dz = (-1 if side > 0 else 1), 0
        else:
            lx, lz = int(round(cx)), int(round(cz + off))
            arm_dx, arm_dz = 0, (-1 if side > 0 else 1)
        return (lx, lz, arm_dx, arm_dz)

    # 4 South trail lamps (alternating East/West sides cleanly outside plaza)
    for target_z, side in ((104.0, -1), (118.0, 1), (132.0, -1), (146.0, 1)):
        spot = _find_lamp_spot(south_pts, target_z, is_south=True, side=side)
        if spot and _build_one(*spot):
            lamps_placed += 1

    # 4 East trail lamps (alternating North/South sides cleanly outside plaza, lake & pier spur)
    for target_x, side in ((104.0, -1), (118.0, -1), (132.0, 1), (146.0, -1)):
        spot = _find_lamp_spot(east_pts, target_x, is_south=False, side=side)
        if spot and _build_one(*spot):
            lamps_placed += 1

    return lamps_placed


def _clear_overhanging_zones(world: SparseWorld) -> None:
    """Keep outer backdrop leaves clear of the rear NPC Cloister WITHOUT erasing courtyard planters or AFK waterfall flora!"""
    for x in range(62, 99):
        for z in range(44, 49):
            for y in range(cfg.NPC_WALKWAY_Y + 1, cfg.NPC_WALKWAY_Y + 9):
                st = world.get(x, y, z)
                if world.registry.shape_of(st) in ("leaves", "foliage_cross", "carpet"):
                    world.set(x, y, z, AIR)


def _trim_canopies_near_cloister(world: SparseWorld) -> None:
    """Keep rear backdrop foliage lush right up to Z=43 without poking into Z=44..63 cloister."""
    for x in range(61, 100):
        for z in range(44, 64):
            for y in range(cfg.NPC_WALKWAY_Y + 1, 86):
                st = world.get(x, y, z)
                if world.registry.shape_of(st) in ("leaves", "foliage_cross"):
                    world.set(x, y, z, AIR)


def _place_foundation_greenery(world: SparseWorld, rng: np.random.Generator) -> Tuple[int, int]:
    """Low 1-block flowering azaleas, ferns, moss carpets & wildflowers hugging plaza, AFK rim, and cloister back."""
    bushes = 0
    flowers = 0
    wildflower_pal = (
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
        "minecraft:dandelion",
        "minecraft:allium",
        "minecraft:azure_bluet",
        "minecraft:poppy",
        "minecraft:pink_tulip",
    )

    def _try_low_green(x: int, z: int, allow_azalea: bool = True) -> None:
        nonlocal bushes, flowers
        if not world.in_bounds(x, 60, z):
            return
        gy = world.find_ground(x, z, ignore_foliage=True)
        if gy is None or gy <= cfg.LAKE_WATER_Y:
            return
        if world.get(x, gy + 1, z) != AIR:
            return
        soil = world.get(x, gy, z)
        if not _is_valid_plant_soil(soil):
            return
        n = blob_noise_3d_hash(x, 0, z, scale=3.6, seed=909)
        if allow_azalea and n > 0.72:
            st = "minecraft:flowering_azalea" if rng.random() < 0.55 else "minecraft:azalea"
            world.set(x, gy + 1, z, st)
            bushes += 1
        elif n > 0.56:
            st = "minecraft:moss_carpet" if rng.random() < 0.48 else "minecraft:fern"
            world.set(x, gy + 1, z, st)
            flowers += 1
        elif n > 0.36 and rng.random() < 0.55:
            # Coherent flower grouping
            f_idx = int(blob_noise_3d_hash(x, 2, z, scale=5.2, seed=412) * len(wildflower_pal)) % len(wildflower_pal)
            world.set(x, gy + 1, z, wildflower_pal[f_idx])
            flowers += 1

    # 1. Around circular Plaza curb (R=19.4..22.8), skipping N cloister, SW AFK stair, S/E trails
    for z in range(cfg.PLAZA_CZ - 24, cfg.PLAZA_CZ + 25):
        for x in range(cfg.PLAZA_CX - 24, cfg.PLAZA_CX + 25):
            r = math.hypot(x - cfg.PLAZA_CX, z - cfg.PLAZA_CZ)
            if not (19.4 <= r <= 22.8):
                continue
            # Skip North Cloister corridor
            if z <= 64 and 61 <= x <= 99:
                continue
            # Skip SW AFK stair corridor
            if x <= 68 and 79 <= z <= 91:
                continue
            # Skip South trail exit
            if 74 <= x <= 86 and z >= 93:
                continue
            # Skip East trail exit
            if x >= 93 and 74 <= z <= 86:
                continue
            _try_low_green(x, z, allow_azalea=True)

    # 2. Around curved AFK Amphitheater rim (R=11.0..13.8) — STRICTLY <= 1 block tall!
    for z in range(cfg.AFK_CZ - 15, cfg.AFK_CZ + 16):
        for x in range(cfg.AFK_CX - 15, cfg.AFK_CX + 16):
            r = math.hypot(x - cfg.AFK_CX, z - cfg.AFK_CZ)
            if not (11.0 <= r <= 13.8):
                continue
            # Skip sweeping SW stair opening on the East side of AFK
            if x >= 56 and 81 <= z <= 89:
                continue
            _try_low_green(x, z, allow_azalea=True)

    # 3. Back of the NPC Cloister (Z=41..43, X=62..98)
    for z in range(41, 44):
        for x in range(62, 99):
            _try_low_green(x, z, allow_azalea=True)

    return bushes, flowers


def _place_organic_bush(world: SparseWorld, x: int, z: int, rng: np.random.Generator) -> bool:
    """Grounded soft rounded leafy mound bush (1-2 blocks tall, oak/azalea leaves)."""
    gy = world.find_ground(x, z, ignore_foliage=True)
    if gy is None or gy <= cfg.LAKE_WATER_Y:
        return False
    soil = world.get(x, gy, z)
    if not _is_valid_plant_soil(soil):
        return False
    leaf_pal = (
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    rad = float(rng.uniform(1.2, 2.0))
    tall = rng.random() < 0.55
    # Solid oak_log/moss anchor at center
    world.set(x, gy + 1, z, "minecraft:oak_log[axis=y]" if tall else "minecraft:moss_block")
    ri = int(math.ceil(rad))
    for dz in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            d = math.hypot(dx, dz)
            if d > rad:
                continue
            nx, nz = x + dx, z + dz
            if not world.in_bounds(nx, gy + 1, nz):
                continue
            lgy = world.find_ground(nx, nz, ignore_foliage=True)
            if lgy is None or abs(lgy - gy) > 1 or lgy <= cfg.LAKE_WATER_Y:
                continue
            if world.get(nx, lgy + 1, nz) == AIR:
                world.set(nx, lgy + 1, nz, leaf_pal[int(rng.integers(0, len(leaf_pal)))])
            if tall and d <= rad * 0.62 and world.get(nx, lgy + 2, nz) == AIR:
                world.set(nx, lgy + 2, nz, leaf_pal[int(rng.integers(0, len(leaf_pal)))])
    if tall and world.get(x, gy + 2, z) == AIR:
        world.set(x, gy + 2, z, leaf_pal[int(rng.integers(0, len(leaf_pal)))])
    return True


def _place_lake_and_shore_life(world: SparseWorld, rng: np.random.Generator) -> Tuple[int, int]:
    """Place lily_pad strictly on water Y=63 and sugar_cane strictly on valid shore soil."""
    lily_count = 0
    cane_count = 0

    ex_l = cfg.EXCL_LAKE
    # Lily pads in organic shallow/mid clusters (avoiding pier corridor)
    for _ in range(18):
        cx = int(rng.integers(ex_l[0] + 4, ex_l[2] - 4))
        cz = int(rng.integers(ex_l[1] + 5, ex_l[3] - 4))
        for _ in range(int(rng.integers(1, 4))):
            lx = cx + int(rng.integers(-2, 3))
            lz = cz + int(rng.integers(-2, 3))
            if cfg.PIER_X_START - 1 <= lx <= cfg.PIER_X_END + 2 and cfg.PIER_Z - 3 <= lz <= cfg.PIER_Z + 3:
                continue
            if _is_water_block(world.get(lx, cfg.LAKE_WATER_Y, lz)) and world.get(lx, cfg.LAKE_WATER_Y + 1, lz) == AIR:
                world.set(lx, cfg.LAKE_WATER_Y + 1, lz, "minecraft:lily_pad")
                lily_count += 1

    # Sugar cane strictly on valid soil adjacent to water at Y=62 (avoid pier & spur)
    candidates: List[Tuple[int, int, int]] = []
    for z in range(ex_l[1], ex_l[3] + 1):
        for x in range(ex_l[0], ex_l[2] + 1):
            if cfg.PIER_X_START - 3 <= x <= cfg.PIER_X_END + 1 and cfg.PIER_Z - 3 <= z <= cfg.PIER_Z + 3:
                continue
            # Check soil at Y=62 (water level) with air above
            if world.get(x, cfg.LAKE_WATER_Y + 1, z) != AIR:
                continue
            st = world.get(x, cfg.LAKE_WATER_Y, z)
            if not _is_valid_sugar_cane_soil(st):
                continue
            adj_water = any(
                _is_water_block(world.get(x + dx, cfg.LAKE_WATER_Y, z + dz))
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
            )
            if adj_water:
                candidates.append((x, cfg.LAKE_WATER_Y, z))

    rng.shuffle(candidates)
    placed_cane_xy: Set[Tuple[int, int]] = set()
    for sx, sy, sz in candidates:
        if len(placed_cane_xy) >= 22:
            break
        # Cluster lightly
        if any(math.hypot(sx - px, sz - pz) < 1.8 for px, pz in placed_cane_xy) and rng.random() > 0.35:
            continue
        height = int(rng.integers(1, 4))
        for dy in range(1, height + 1):
            if world.get(sx, sy + dy, sz) == AIR:
                world.set(sx, sy + dy, sz, "minecraft:sugar_cane")
                cane_count += 1
        placed_cane_xy.add((sx, sz))

    return lily_count, cane_count


def build_landscaping_decor(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Populate pier, backdrop grove, 23 custom trees, 10 boulders, 30+ bushes, 500+ flora, 8 lamps."""
    rng = np.random.default_rng(7717)
    south_pts, east_pts, spur_pts = _eval_trails()

    # 1. Fishing pier on NW shore of SE Meadow Lake
    _build_fishing_pier(world)

    # 2. North Cloister Lush Backdrop Grove (7 varied broadleaf trees behind Z=44)
    backdrop_specs: List[Tuple[int, int, str, float]] = [
        (58, 34, "oak", 0.78),
        (66, 30, "cherry", 0.76),
        (73, 35, "birch", 0.86),
        (80, 29, "oak", 0.88),
        (88, 34, "cherry", 0.74),
        (95, 31, "birch", 0.84),
        (102, 36, "oak", 0.72),
    ]

    # 3. 3 fuller spruce accents strictly on far NW high ridge (X<42, Z<45)
    spruce_specs: List[Tuple[int, int, str, float]] = [
        (18, 20, "spruce", 0.88),
        (30, 14, "spruce", 0.78),
        (13, 36, "spruce", 0.82),
    ]

    # 4. 13 valley framing trees (balanced sunlit oak, cherry, birch — ZERO pine clone rings!)
    valley_specs: List[Tuple[int, int, str, float]] = [
        # West & NW meadow curve
        (42, 48, "birch", 0.84),
        (26, 62, "oak", 0.82),
        (18, 86, "cherry", 0.76),
        (28, 112, "oak", 0.88),
        # SW / South framing flanks (keeps South sightline X=74..86 clear!)
        (48, 126, "birch", 0.85),
        (62, 142, "cherry", 0.74),
        (98, 140, "oak", 0.78),
        # NE & East framing meadow (keeps East trail Z=79..82 open!)
        (118, 26, "oak", 0.85),
        (140, 38, "cherry", 0.80),
        (126, 60, "birch", 0.82),
        (148, 66, "oak", 0.72),
        # Far SE lake shore framing (picturesque backdrop seen across water from pier!)
        (148, 112, "birch", 0.86),
        (138, 146, "cherry", 0.78),
    ]

    tree_coords: List[Tuple[int, int]] = []
    trees_placed = 0
    for idx, (tx, tz, sp, sc) in enumerate(backdrop_specs + spruce_specs + valley_specs):
        gy = world.find_ground(tx, tz, ignore_foliage=True)
        if gy is None or gy <= cfg.LAKE_WATER_Y:
            continue
        if sp == "birch":
            _place_custom_birch(world, (tx, gy, tz), scale=sc, seed=5000 + idx * 31)
        else:
            place_custom_tree(world, (tx, gy, tz), species=sp, scale=sc, seed=6000 + idx * 43)
        tree_coords.append((tx, tz))
        trees_placed += 1

    # Trim any backdrop leaf tips that reached Z=44..63 so NPC cloister stays 100% clean
    _trim_canopies_near_cloister(world)

    # 5. 10 proud mossy stone / calcite boulders (radius 1.8..2.8)
    boulder_specs: List[Tuple[int, int, float]] = [
        (37, 29, 2.3),
        (49, 20, 2.1),
        (12, 54, 2.5),
        (24, 100, 2.0),
        (37, 134, 2.6),
        (66, 124, 1.9),
        (106, 136, 2.2),
        (145, 92, 2.1),
        (114, 48, 2.4),
        (146, 52, 1.9),
    ]
    boulders_placed = 0
    for idx, (bx, bz, rad) in enumerate(boulder_specs):
        # Skip if accidentally too close to trail
        if _point_dist_to_polyline(bx, bz, south_pts) < 4.5 or _point_dist_to_polyline(bx, bz, east_pts) < 4.5:
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True)
        if gy is None or gy <= cfg.LAKE_WATER_Y:
            continue
        _place_sunlit_boulder(world, (bx, gy, bz), radius=rad, seed=8100 + idx * 29, painter=painter)
        boulders_placed += 1

    # 6. 8 unified warm sandstone-and-oak streetlamps (4 South, 4 East)
    trail_lamps = _place_trail_lamps(world, south_pts, east_pts)

    # 7. Foundation greenery hugging Plaza, AFK rim (<=1 block!), and Cloister rear
    found_bushes, found_flowers = _place_foundation_greenery(world, rng)

    # 8. 30+ organic meadow bushes (strictly outside exclusions, trails, pier, AFK rim!)
    bushes_placed = found_bushes
    bush_target_outer = 34
    outer_bushes = 0
    bush_centers: List[Tuple[int, int]] = []
    attempts = 0
    while outer_bushes < bush_target_outer and attempts < 900:
        attempts += 1
        bx = int(rng.integers(8, cfg.WORLD_SIZE - 8))
        bz = int(rng.integers(8, cfg.WORLD_SIZE - 8))
        if _in_rect(bx, bz, cfg.EXCL_PLAZA, pad=2.5):
            continue
        if _in_rect(bx, bz, cfg.EXCL_NPC, pad=2.0):
            continue
        if math.hypot(bx - cfg.AFK_CX, bz - cfg.AFK_CZ) < 15.0:
            continue
        if _in_rect(bx, bz, cfg.EXCL_SOUTH_SIGHTLINE, pad=0.5):
            continue
        if _point_dist_to_polyline(bx, bz, south_pts) < 4.5:
            continue
        if _point_dist_to_polyline(bx, bz, east_pts) < 4.5:
            continue
        if _point_dist_to_polyline(bx, bz, spur_pts) < 3.6:
            continue
        if cfg.PIER_X_START - 4 <= bx <= cfg.PIER_X_END + 2 and cfg.PIER_Z - 4 <= bz <= cfg.PIER_Z + 4:
            continue
        if any(math.hypot(bx - tx, bz - tz) < 3.6 for tx, tz in tree_coords):
            continue
        if any(math.hypot(bx - px, bz - pz) < 6.5 for px, pz in bush_centers):
            continue
        if _place_organic_bush(world, bx, bz, rng):
            bush_centers.append((bx, bz))
            outer_bushes += 1
            bushes_placed += 1

    # 9. Lake & Shore Life (lily pads + sugar cane)
    lily_count, cane_count = _place_lake_and_shore_life(world, rng)

    # 10. 500+ Coherent Wildflower / Short Grass / Fern Drifts across the ENTIRE valley
    flowers_placed = found_flowers
    wildflower_pal = (
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
        "minecraft:dandelion",
        "minecraft:allium",
        "minecraft:azure_bluet",
        "minecraft:poppy",
        "minecraft:pink_tulip",
    )
    flower_candidates: List[Tuple[int, int]] = []
    for z in range(4, cfg.WORLD_SIZE - 4):
        for x in range(4, cfg.WORLD_SIZE - 4):
            # Quick spatial exclusions
            if math.hypot(x - cfg.PLAZA_CX, z - cfg.PLAZA_CZ) <= 22.8:
                continue
            if _in_rect(x, z, cfg.EXCL_NPC, pad=0.5):
                continue
            if math.hypot(x - cfg.AFK_CX, z - cfg.AFK_CZ) <= 13.8:
                continue
            if cfg.PIER_X_START - 2 <= x <= cfg.PIER_X_END + 1 and cfg.PIER_Z - 2 <= z <= cfg.PIER_Z + 2:
                continue
            if _point_dist_to_polyline(x, z, south_pts) < 3.2:
                continue
            if _point_dist_to_polyline(x, z, east_pts) < 3.2:
                continue
            if _point_dist_to_polyline(x, z, spur_pts) < 2.2:
                continue
            # Natural sweeping meadow density mask
            drift = blob_noise_3d_hash(x, 0, z, scale=14.0, seed=1229)
            if drift < 0.44:
                continue
            if rng.random() > 0.08 + (drift - 0.44) * 0.19:
                continue
            flower_candidates.append((x, z))

    rng.shuffle(flower_candidates)
    target_total_flowers = 640
    for x, z in flower_candidates:
        if flowers_placed >= target_total_flowers:
            break
        gy = world.find_ground(x, z, ignore_foliage=True)
        if gy is None or gy <= cfg.LAKE_WATER_Y:
            continue
        if world.get(x, gy + 1, z) != AIR:
            continue
        soil = world.get(x, gy, z)
        if not _is_valid_plant_soil(soil):
            continue

        roll = float(rng.random())
        if roll < 0.42:
            st = "minecraft:short_grass"
        elif roll < 0.54:
            st = "minecraft:fern"
        else:
            # Coherent regional color drifts instead of confetti
            patch_n = blob_noise_3d_hash(x, 5, z, scale=12.0, seed=2087)
            idx = int(patch_n * len(wildflower_pal)) % len(wildflower_pal)
            st = wildflower_pal[idx]
        world.set(x, gy + 1, z, st)
        flowers_placed += 1

    # Final safety sweep keeping Plaza, NPC Cloister, and AFK pit crisp & clean
    _clear_overhanging_zones(world)

    return {
        "trees": int(trees_placed),
        "bushes": int(bushes_placed),
        "flowers": int(flowers_placed),
        "boulders": int(boulders_placed),
        "trail_lamps": int(trail_lamps),
        "lily_pads": int(lily_count),
        "sugar_cane": int(cane_count),
        "pier": True,
        "lake": True,
    }
