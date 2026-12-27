"""Vectorized geological terrain, erosion, spline road, EDT site-grading, and viaduct engine.

Generates studio-grade 1024×1024+ landscapes in seconds using NumPy/SciPy:
  - Tectonic ridge spines + domain-warped fBm + continentalness splines
  - Real thermal erosion (talus scree settling) & hydraulic erosion (gully/river carving)
  - Slope/elevation/moisture geological splatting in low-frequency noise blobs (zero confetti!)
  - Contour-hugging spline roads & EDT site grading with retaining walls
  - Arched stone viaduct bridges anchored to solid riverbed/bedrock
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter

from .material_painter import MaterialPainter, domain_warp_2d, fbm_2d, ridged_fbm_2d, value_noise_2d
from .sparse_world import SparseWorld


@dataclass
class TerrainData:
    heights: np.ndarray  # float32 (H, W) indexed [z, x]
    slope_deg: np.ndarray  # float32 (H, W)
    moisture: np.ndarray  # float32 (H, W)
    flow: np.ndarray  # float32 (H, W) normalized [0, 1]
    water_level: int
    biome_map: np.ndarray  # uint8 (H, W)
    biome_names: List[str]
    river_mask: np.ndarray  # bool (H, W)
    road_mask: np.ndarray  # bool (H, W)


def compute_slope_deg(h: np.ndarray) -> np.ndarray:
    dz, dx = np.gradient(h.astype(np.float32))
    grad = np.sqrt(dx * dx + dz * dz)
    return np.degrees(np.arctan(grad)).astype(np.float32)


def thermal_erosion(h: np.ndarray, iterations: int = 8, talus: float = 1.05, rate: float = 0.42) -> np.ndarray:
    """Vectorized thermal erosion settling unstable scree above angle-of-repose talus."""
    out = h.astype(np.float32).copy()
    for _ in range(iterations):
        # 4-neighbor shifts
        d_n = np.zeros_like(out)
        d_s = np.zeros_like(out)
        d_w = np.zeros_like(out)
        d_e = np.zeros_like(out)
        d_n[1:, :] = out[1:, :] - out[:-1, :]
        d_s[:-1, :] = out[:-1, :] - out[1:, :]
        d_w[:, 1:] = out[:, 1:] - out[:, :-1]
        d_e[:, :-1] = out[:, :-1] - out[:, 1:]

        # Excess over talus threshold
        e_n = np.maximum(0.0, d_n - talus)
        e_s = np.maximum(0.0, d_s - talus)
        e_w = np.maximum(0.0, d_w - talus)
        e_e = np.maximum(0.0, d_e - talus)
        total_out = e_n + e_s + e_w + e_e

        # Redistribute fraction proportionally
        moved = total_out * (rate * 0.25)
        out -= moved
        out[:-1, :] += (e_n * (rate * 0.25))[1:, :]
        out[1:, :] += (e_s * (rate * 0.25))[:-1, :]
        out[:, :-1] += (e_w * (rate * 0.25))[:, 1:]
        out[:, 1:] += (e_e * (rate * 0.25))[:, :-1]
    return out


def hydraulic_erosion_grid(h: np.ndarray, iterations: int = 10, rain: float = 0.06, carry: float = 0.28) -> Tuple[np.ndarray, np.ndarray]:
    """Fast vectorized rainfall flow-accumulation & gully erosion across 1024×1024 grids."""
    elev = h.astype(np.float32).copy()
    flow_acc = np.zeros_like(elev)

    for _ in range(iterations):
        water = np.full_like(elev, rain)
        # Compute steepest downhill gradient
        gx = np.zeros_like(elev)
        gz = np.zeros_like(elev)
        dz, dx = np.gradient(elev)
        mag = np.sqrt(dx * dx + dz * dz) + 1e-4

        # Flow moves downhill along 4 cardinal differences
        d_n = np.maximum(0.0, elev - np.roll(elev, 1, axis=0))
        d_s = np.maximum(0.0, elev - np.roll(elev, -1, axis=0))
        d_w = np.maximum(0.0, elev - np.roll(elev, 1, axis=1))
        d_e = np.maximum(0.0, elev - np.roll(elev, -1, axis=1))
        d_sum = d_n + d_s + d_w + d_e + 1e-5

        w_n = water * (d_n / d_sum)
        w_s = water * (d_s / d_sum)
        w_w = water * (d_w / d_sum)
        w_e = water * (d_e / d_sum)

        inflow = np.roll(w_n, -1, axis=0) + np.roll(w_s, 1, axis=0) + np.roll(w_w, -1, axis=1) + np.roll(w_e, 1, axis=1)
        flow = water + inflow * 0.92
        flow_acc += flow

        # Erode steep high-flow gullies, deposit softly on flat basins
        erode_strength = np.clip((mag - 0.18) * flow * carry, 0.0, 0.85)
        deposit = np.clip((0.14 - mag) * flow * (carry * 0.35), 0.0, 0.35)
        elev = elev - erode_strength + deposit
        # Slight smoothing along edges
        elev[0, :] = h[0, :]
        elev[-1, :] = h[-1, :]
        elev[:, 0] = h[:, 0]
        elev[:, -1] = h[:, -1]

    flow_norm = flow_acc / max(1e-5, float(np.percentile(flow_acc, 99.2)))
    return elev, np.clip(flow_norm, 0.0, 1.0)


def catmull_rom_spline(points: Sequence[Tuple[float, float]], samples_per_seg: int = 24) -> np.ndarray:
    """Evaluate smooth 2D Catmull-Rom spline returning array (N, 2) of (x, z)."""
    pts = [np.array(p, dtype=np.float32) for p in points]
    if len(pts) < 2:
        return np.array(pts, dtype=np.float32)
    ext = [pts[0] + (pts[0] - pts[1])] + pts + [pts[-1] + (pts[-1] - pts[-2])]
    out: List[np.ndarray] = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        ts = np.linspace(0.0, 1.0, samples_per_seg, endpoint=(i == len(ext) - 3), dtype=np.float32)
        for t in ts:
            t2 = t * t
            t3 = t2 * t
            pt = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(pt)
    return np.stack(out, axis=0)


def _rasterize_polyline(mask: np.ndarray, pts: np.ndarray, half_width: float) -> np.ndarray:
    """Rasterize polyline into boolean mask using vectorized distance stamps."""
    h, w = mask.shape
    r = int(math.ceil(half_width)) + 1
    for i in range(len(pts)):
        cx, cz = int(round(float(pts[i, 0]))), int(round(float(pts[i, 1])))
        x0, x1 = max(0, cx - r), min(w, cx + r + 1)
        z0, z1 = max(0, cz - r), min(h, cz + r + 1)
        if x0 >= x1 or z0 >= z1:
            continue
        yy, xx = np.ogrid[z0:z1, x0:x1]
        d2 = (xx - pts[i, 0]) ** 2 + (yy - pts[i, 1]) ** 2
        mask[z0:z1, x0:x1] |= d2 <= half_width * half_width
    return mask


def generate_macro_terrain(
    world: SparseWorld,
    seed: int = 2026,
    base_y: int = 64,
    water_level: int = 62,
    ridge_height: float = 95.0,
    river_points: Optional[Sequence[Tuple[float, float]]] = None,
    bay_center: Optional[Tuple[float, float]] = None,
    bay_radius: float = 165.0,
    rim_mountains: bool = True,
    erosion_iters: int = 8,
) -> TerrainData:
    """Generate a geological 1024×1024+ heightfield with tectonic ridges, rivers, bays, and erosion."""
    w, h = world.size_x, world.size_z
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    nx = (xx / max(1.0, w - 1)) * 2.0 - 1.0
    nz = (yy / max(1.0, h - 1)) * 2.0 - 1.0
    rad = np.sqrt(nx * nx + nz * nz)

    # 1. Domain-warped base rolling plains + tectonic ridges
    base_fbm = fbm_2d(h, w, base_scale=max(64.0, w * 0.24), octaves=5, persistence=0.52, seed=seed)
    base_warped = domain_warp_2d(base_fbm, strength=w * 0.045, scale=max(48.0, w * 0.16), seed=seed + 19)
    ridges = ridged_fbm_2d(h, w, base_scale=max(64.0, w * 0.22), octaves=5, seed=seed + 53)
    ridges_warped = domain_warp_2d(ridges, strength=w * 0.032, scale=max(48.0, w * 0.14), seed=seed + 83)

    # Non-linear continental spline: calm habitable interior transitioning into rugged peaks
    elev = base_y + (base_warped - 0.35) * 28.0 + (ridges_warped ** 1.65) * (ridge_height * 0.55)

    # 2. Natural horizon mountain ring (replaces flat world edge / box walls!)
    if rim_mountains:
        rim_mask = np.clip((rad - 0.64) / 0.36, 0.0, 1.25)
        rim_mask = rim_mask * rim_mask * (3.0 - 2.0 * np.clip(rim_mask, 0.0, 1.0))
        rim_asym = 0.72 + 0.55 * fbm_2d(h, w, base_scale=max(64.0, w * 0.28), octaves=3, seed=seed + 211)
        elev += rim_mask * rim_asym * (0.45 + 0.85 * ridges_warped) * ridge_height

    # 3. Coastal bay & shallow coral reef shelf on one edge
    if bay_center is not None:
        bcx, bcz = bay_center
        warp_b = (fbm_2d(h, w, base_scale=max(40.0, bay_radius * 0.65), octaves=3, seed=seed + 307) - 0.5) * (bay_radius * 0.45)
        dist_b = np.sqrt((xx - bcx) ** 2 + (yy - bcz) ** 2) + warp_b
        bay_t = np.clip(1.0 - dist_b / bay_radius, 0.0, 1.0)
        bay_smooth = bay_t * bay_t * (3.0 - 2.0 * bay_t)
        # Carve continental shelf down to water_level - 12
        shelf_depth = (bay_smooth ** 0.85) * 32.0
        target_floor = (water_level - 14.0) + (1.0 - bay_smooth) * 18.0
        elev = elev * (1.0 - bay_smooth) + np.minimum(elev, target_floor) * bay_smooth
        elev -= shelf_depth * (bay_smooth ** 1.8) * 0.22

    # 4. Carve organically meandering & widening river valley through world
    river_mask = np.zeros((h, w), dtype=bool)
    if river_points and len(river_points) >= 2:
        pts = catmull_rom_spline(river_points, samples_per_seg=max(24, int(w / 14)))
        # Add organic variable river width & estuary flare toward bay mouth
        rw_noise = fbm_2d(h, w, base_scale=max(32.0, w * 0.08), octaves=3, seed=seed + 613)
        for i in range(len(pts)):
            frac = i / max(1, len(pts) - 1)
            # Taper softly from mountain headwaters into wide bay estuary!
            hw = 3.5 + (frac ** 1.35) * 16.0 + math.sin(frac * math.pi * 4.5) * 2.1
            r_stamp = int(math.ceil(hw)) + 1
            cx_i, cz_i = int(round(float(pts[i, 0]))), int(round(float(pts[i, 1])))
            x0r, x1r = max(0, cx_i - r_stamp), min(w, cx_i + r_stamp + 1)
            z0r, z1r = max(0, cz_i - r_stamp), min(h, cz_i + r_stamp + 1)
            if x0r >= x1r or z0r >= z1r:
                continue
            yyr, xxr = np.ogrid[z0r:z1r, x0r:x1r]
            d2 = (xxr - pts[i, 0]) ** 2 + (yyr - pts[i, 1]) ** 2
            river_mask[z0r:z1r, x0r:x1r] |= d2 <= (hw + (rw_noise[z0r:z1r, x0r:x1r] - 0.5) * 5.0) ** 2
        dist_r = distance_transform_edt(~river_mask).astype(np.float32)
        bank_w = max(28.0, w * 0.062)
        t_r = np.clip(1.0 - dist_r / bank_w, 0.0, 1.0)
        t_s = t_r * t_r * (3.0 - 2.0 * t_r)
        # Gentle shallow channel blending cleanly into bay shelf
        channel_floor = water_level - 4.5 + np.clip(dist_r / max(6.0, w * 0.016), 0.0, 1.0) * 4.2
        elev = elev * (1.0 - t_s) + np.minimum(elev, channel_floor + (1.0 - t_s) * 26.0) * t_s

    # 5. Geological Erosion (thermal talus + hydraulic gullies)
    if erosion_iters > 0:
        elev = thermal_erosion(elev, iterations=max(4, erosion_iters // 2), talus=1.15, rate=0.4)
        elev, flow = hydraulic_erosion_grid(elev, iterations=erosion_iters, rain=0.055, carry=0.22)
        elev = thermal_erosion(elev, iterations=3, talus=1.05, rate=0.35)
    else:
        flow = np.zeros((h, w), dtype=np.float32)

    elev = np.clip(elev, world.min_y + 4, world.max_y - 42)
    moisture = np.clip(
        0.35
        + 0.45 * fbm_2d(h, w, base_scale=max(64.0, w * 0.25), octaves=4, seed=seed + 409)
        + 0.35 * flow
        + 0.25 * np.clip(1.0 - np.abs(elev - water_level) / 18.0, 0.0, 1.0),
        0.0,
        1.0,
    )
    slope = compute_slope_deg(elev)

    biome_names = [
        "minecraft:meadow",
        "minecraft:forest",
        "minecraft:cherry_grove",
        "minecraft:taiga",
        "minecraft:stony_peaks",
        "minecraft:river",
        "minecraft:beach",
        "minecraft:warm_ocean",
    ]
    biome_map = np.zeros((h, w), dtype=np.uint8)
    biome_map[moisture > 0.56] = 1
    biome_map[elev > base_y + 38] = 3
    biome_map[(elev > base_y + 62) | (slope > 40.0)] = 4
    biome_map[river_mask] = 5
    biome_map[(elev >= water_level - 1) & (elev <= water_level + 3) & (~river_mask)] = 6
    biome_map[elev < water_level - 1] = 7

    road_mask = np.zeros((h, w), dtype=bool)
    world.terrain_height = elev
    world.water_level = water_level
    return TerrainData(
        heights=elev,
        slope_deg=slope,
        moisture=moisture,
        flow=flow,
        water_level=water_level,
        biome_map=biome_map,
        biome_names=biome_names,
        river_mask=river_mask,
        road_mask=road_mask,
    )


def grade_site_pad(
    td: TerrainData,
    center: Tuple[int, int],
    radius_x: float,
    radius_z: float,
    target_y: float,
    feather: float = 28.0,
    organic_warp: float = 0.24,
    seed: int = 77,
    biome_idx: Optional[int] = None,
) -> Tuple[int, int, int, int]:
    """Smoothly grade an organic elliptical building/arena site into a heightfield using EDT smoothstep."""
    h, w = td.heights.shape
    cx, cz = center
    pad = int(max(radius_x, radius_z) + feather + 12)
    x0, x1 = max(0, cx - pad), min(w, cx + pad + 1)
    z0, z1 = max(0, cz - pad), min(h, cz + pad + 1)
    yy, xx = np.meshgrid(np.arange(z0, z1, dtype=np.float32), np.arange(x0, x1, dtype=np.float32), indexing="ij")
    dx = (xx - cx) / max(1.0, radius_x)
    dz = (yy - cz) / max(1.0, radius_z)
    dist = np.sqrt(dx * dx + dz * dz)
    if organic_warp > 0:
        angle = np.arctan2(dz, dx)
        wobble = (
            0.55 * np.sin(angle * 3.0 + seed * 0.13)
            + 0.30 * np.cos(angle * 5.0 - seed * 0.27)
            + 0.15 * np.sin(angle * 7.0 + seed * 0.41)
        )
        dist = dist + wobble * organic_warp * 0.4

    # Smooth feather outside r=1.0
    t = np.clip((dist - 1.0) / max(0.08, feather / max(radius_x, radius_z)), 0.0, 1.0)
    blend = 1.0 - (t * t * (3.0 - 2.0 * t))
    sub = td.heights[z0:z1, x0:x1]
    td.heights[z0:z1, x0:x1] = sub * (1.0 - blend) + target_y * blend
    if biome_idx is not None:
        td.biome_map[z0:z1, x0:x1][blend > 0.6] = biome_idx
    return (x0, z0, x1 - 1, z1 - 1)


def carve_canyon_bowl(
    td: TerrainData,
    center: Tuple[int, int],
    inner_r: float,
    outer_r: float,
    floor_y: float,
    rim_height: float = 28.0,
    seed: int = 123,
) -> None:
    """Sculpt an organic stratified canyon bowl with asymmetric cliff rim (for KOTH / Battle Arenas)."""
    h, w = td.heights.shape
    cx, cz = center
    pad = int(math.ceil((outer_r + 50.0) / 0.62)) + 8
    x0, x1 = max(0, cx - pad), min(w, cx + pad + 1)
    z0, z1 = max(0, cz - pad), min(h, cz + pad + 1)
    yy, xx = np.meshgrid(np.arange(z0, z1, dtype=np.float32), np.arange(x0, x1, dtype=np.float32), indexing="ij")
    dx = xx - cx
    dz = zz = yy - cz
    ang = np.arctan2(dz, dx)
    wobble = (
        0.16 * np.sin(ang * 3.0 + seed)
        + 0.10 * np.cos(ang * 5.0 - seed * 0.7)
        + 0.06 * np.sin(ang * 9.0 + seed * 1.3)
    )
    raw_r = np.sqrt(dx * dx + zz * zz)
    r = raw_r * (1.0 + wobble)
    sub = td.heights[z0:z1, x0:x1]

    # Inner combat basin
    basin_t = np.clip((r - inner_r) / max(1.0, (outer_r - inner_r) * 0.55), 0.0, 1.0)
    basin_s = basin_t * basin_t * (3.0 - 2.0 * basin_t)

    # Asymmetric surrounding cliff ridge peaking near outer_r
    ridge_band = np.exp(-((r - outer_r * 0.92) / max(8.0, (outer_r - inner_r) * 0.34)) ** 2)
    asym = 0.72 + 0.58 * np.sin(ang * 2.0 + 0.8) * np.cos(ang * 3.0 - 0.5)
    cliff_noise = fbm_2d(z1 - z0, x1 - x0, base_scale=28.0, octaves=4, seed=seed + 11)
    target = floor_y + basin_s * (rim_height * 0.35 + cliff_noise * 12.0) + ridge_band * rim_height * asym * (0.7 + 0.6 * cliff_noise)

    blend_out = np.clip((r - (outer_r + 22.0)) / 26.0, 0.0, 1.0)
    blend = 1.0 - (blend_out * blend_out * (3.0 - 2.0 * blend_out))
    # Guarantee zero rectangular cut seam at slice boundary
    edge_dist = np.minimum(np.minimum(xx - x0, (x1 - 1) - xx), np.minimum(yy - z0, (z1 - 1) - yy))
    edge_fade = np.clip(edge_dist / 24.0, 0.0, 1.0)
    blend *= edge_fade * edge_fade * (3.0 - 2.0 * edge_fade)
    td.heights[z0:z1, x0:x1] = sub * (1.0 - blend) + target * blend


def apply_road_spline(
    td: TerrainData,
    control_points: Sequence[Tuple[float, float]],
    half_width: float = 3.2,
    grade_feather: float = 9.0,
) -> np.ndarray:
    """Smoothly grade a contour-hugging spline road into TerrainData and return sampled points."""
    pts = catmull_rom_spline(control_points, samples_per_seg=22)
    h, w = td.heights.shape
    local_mask = np.zeros((h, w), dtype=bool)
    _rasterize_polyline(local_mask, pts, half_width=half_width)
    td.road_mask |= local_mask

    # Smooth height strictly along road pixels to prevent harsh stair steps
    smoothed = gaussian_filter(td.heights, sigma=4.5)
    dist = distance_transform_edt(~local_mask).astype(np.float32)
    t = np.clip(dist / max(1.0, grade_feather), 0.0, 1.0)
    blend = 1.0 - (t * t * (3.0 - 2.0 * t))
    # Don't sink roads underwater across rivers (viaducts span those separately!)
    dry_mask = (~td.river_mask) & (td.heights > td.water_level + 1.0)
    td.heights = np.where(dry_mask, td.heights * (1.0 - blend * 0.85) + smoothed * (blend * 0.85), td.heights)
    return pts


def splat_terrain_to_world(
    world: SparseWorld,
    td: TerrainData,
    seed: int = 2026,
    sub_depth: int = 3,
) -> int:
    """Vectorized geological surface painter: slope + altitude + moisture + blob noise (zero confetti!)."""
    palette = [
        "minecraft:air",              # 0
        "minecraft:bedrock",          # 1
        "minecraft:stone",            # 2
        "minecraft:andesite",         # 3
        "minecraft:tuff",             # 4
        "minecraft:deepslate",        # 5
        "minecraft:calcite",          # 6
        "minecraft:grass_block",      # 7
        "minecraft:moss_block",       # 8
        "minecraft:podzol",           # 9
        "minecraft:rooted_dirt",      # 10
        "minecraft:coarse_dirt",      # 11
        "minecraft:dirt",             # 12
        "minecraft:gravel",           # 13
        "minecraft:cobblestone",      # 14
        "minecraft:sand",             # 15
        "minecraft:dirt_path",        # 16
        "minecraft:snow_block",       # 17
        "minecraft:water",            # 18
        "minecraft:mud",              # 19
        "minecraft:packed_mud",       # 20
        "minecraft:cobbled_deepslate",# 21
    ]
    h_arr = td.heights
    h, w = h_arr.shape
    slope = compute_slope_deg(h_arr)
    td.slope_deg = slope

    # Low-frequency noise blobs (14-40 blocks wide!) — NEVER 1:1 random confetti
    blob_lg = value_noise_2d(h, w, scale=28.0, seed=seed + 501)
    blob_md = value_noise_2d(h, w, scale=11.0, seed=seed + 607)
    blob_mix = blob_lg * 0.68 + blob_md * 0.32

    top_idx = np.full((h, w), 7, dtype=np.uint8)   # grass_block
    sub_idx = np.full((h, w), 12, dtype=np.uint8)  # dirt
    deep_idx = np.full((h, w), 2, dtype=np.uint8)  # stone

    # Tilted sedimentary deep strata
    strata_val = np.sin((h_arr + blob_lg * 18.0) * 0.24)
    deep_idx[strata_val < -0.35] = 4  # tuff
    deep_idx[strata_val > 0.45] = 3   # andesite
    deep_idx[h_arr < 48] = 5          # deepslate deep basement
    deep_idx[(h_arr > 125) & (strata_val > 0.68)] = 6  # calcite mountain veins

    # 1. Lush rolling meadows & forest floor blobs on gentle slopes (0° - 33°)
    gentle = slope < 33.0
    top_idx[gentle & (td.moisture > 0.60) & (blob_mix > 0.42)] = 8  # moss_block
    top_idx[gentle & (h_arr > 98) & (blob_mix > 0.58)] = 9          # podzol
    top_idx[gentle & (td.flow > 0.72) & (blob_mix < 0.35)] = 10     # subtle rooted_dirt near gullies

    # 2. Transitional talus scree buffer (33° - 44°) — eliminates harsh grass-to-cliff lines!
    talus = (slope >= 33.0) & (slope < 44.0)
    top_idx[talus & (blob_mix < 0.35)] = 11   # coarse_dirt
    top_idx[talus & (blob_mix >= 0.35) & (blob_mix < 0.62)] = 13  # gravel
    top_idx[talus & (blob_mix >= 0.62) & (blob_mix < 0.80)] = 20  # packed_mud
    top_idx[talus & (blob_mix >= 0.80)] = 14  # cobblestone
    sub_idx[talus] = 13

    # 3. Exposed stratified bedrock cliffs (44° - 90°) — zero grass or snow
    cliff = slope >= 44.0
    top_idx[cliff] = deep_idx[cliff]
    sub_idx[cliff] = deep_idx[cliff]

    # 4. Riverbeds, beaches, shallow seabed
    wet = h_arr <= td.water_level + 1.5
    top_idx[wet & (blob_mix < 0.58)] = 15  # sand
    top_idx[wet & (blob_mix >= 0.58) & (blob_mix < 0.82)] = 13  # gravel
    top_idx[wet & (blob_mix >= 0.82)] = 19  # mud
    sub_idx[wet] = 13
    deep_river = (h_arr < td.water_level - 4.0) & td.river_mask
    top_idx[deep_river] = 21  # cobbled_deepslate

    # 5. Soft natural alpine snow caps (slope + low-freq noise breaks zebra contour bands!)
    snow_noise = fbm_2d(h, w, base_scale=52.0, octaves=4, seed=seed + 777)
    snow_thresh = 134.0 + (snow_noise - 0.5) * 34.0
    snow = (h_arr > snow_thresh) & (slope < 27.0)
    top_idx[snow] = 17
    sub_idx[snow] = 2
    alpine_rock = (h_arr > 110) & (~snow) & (slope < 36.0) & (blob_mix > 0.30)
    top_idx[alpine_rock] = np.where(blob_md[alpine_rock] > 0.52, 3, np.where(blob_lg[alpine_rock] > 0.55, 4, 2))

    # 6. Spline road surface blobs (never underwater)
    dry_road = td.road_mask & (h_arr > td.water_level + 1.0)
    top_idx[dry_road & (blob_md < 0.42)] = 16  # dirt_path
    top_idx[dry_road & (blob_md >= 0.42) & (blob_md < 0.68)] = 11  # coarse_dirt
    top_idx[dry_road & (blob_md >= 0.68) & (blob_md < 0.86)] = 13  # gravel
    top_idx[dry_road & (blob_md >= 0.86)] = 14  # cobblestone
    sub_idx[dry_road] = 12

    heights_int = np.rint(h_arr).astype(np.int32)
    return world.apply_heightfield_chunked(
        heights=heights_int,
        palette=palette,
        top_idx=top_idx,
        sub_idx=sub_idx,
        deep_idx=deep_idx,
        bedrock_idx=1,
        water_idx=18,
        water_level=td.water_level,
        biome_map=td.biome_map,
        biome_names=td.biome_names,
        sub_depth=sub_depth,
    )


def build_arched_viaduct(
    world: SparseWorld,
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    half_width: float = 3.2,
    arch_span: float = 18.0,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Build a multi-arch curved stone viaduct spanning a river gorge with piers reaching riverbed."""
    painter = painter or MaterialPainter()
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    dx, dz = x1 - x0, z1 - z0
    length = math.hypot(dx, dz)
    if length < 4.0:
        return 0
    tx, tz = dx / length, dz / length
    nx, nz = -tz, tx  # lateral perpendicular

    n_steps = int(math.ceil(length)) + 1
    n_arches = max(1, int(round(length / arch_span)))
    span = length / n_arches
    written = 0

    for i in range(n_steps):
        s = min(length, i * 1.0)
        frac = s / length
        cx = x0 + tx * s
        cz = z0 + tz * s
        # Gentle parabolic bridge crown (+2.5 blocks at midpoint)
        deck_y = int(round(y0 + (y1 - y0) * frac + math.sin(frac * math.pi) * 2.5))

        # Local position within current arch span [0, span]
        u = (s % span) / span
        dist_pier = min(u, 1.0 - u) * span
        is_pier = dist_pier <= 1.85
        # Semicircular arch clearance under deck
        arch_t = (u - 0.5) * 2.0  # [-1, 1]
        arch_h = math.sqrt(max(0.0, 1.0 - arch_t * arch_t)) * min(7.5, span * 0.42)
        soffit_y = deck_y - 2 - int(round((1.0 - math.sqrt(max(0.0, 1.0 - arch_t * arch_t))) * min(7.5, span * 0.42)))

        w_steps = int(math.ceil(half_width * 2)) + 1
        for wi in range(w_steps):
            off = -half_width + (wi / max(1, w_steps - 1)) * (half_width * 2.0)
            wx = int(round(cx + nx * off))
            wz = int(round(cz + nz * off))
            is_parapet = abs(off) >= half_width - 0.65

            # Deck surface (cobblestone/andesite/stone_bricks blobs, never checkerboard)
            deck_mat = painter.road_surface_block(wx, deck_y, wz, edge_dist=abs(off) / max(0.5, half_width), wear=0.8)
            world.set(wx, deck_y, wz, deck_mat)
            world.set(wx, deck_y - 1, wz, "minecraft:stone_bricks")
            # Clear headroom above deck
            for dy in range(1, 5):
                world.set(wx, deck_y + dy, wz, "minecraft:air")

            # Parapet railings & lantern posts
            if is_parapet:
                if is_pier and dist_pier <= 0.7:
                    world.set(wx, deck_y + 1, wz, "minecraft:stone_bricks")
                    world.set(wx, deck_y + 2, wz, "minecraft:stone_brick_wall")
                    world.set(wx, deck_y + 3, wz, "minecraft:lantern[hanging=false]")
                else:
                    world.set(wx, deck_y + 1, wz, "minecraft:stone_brick_wall")

            # Arch ring masonry
            if is_pier:
                # Extend pier straight down to solid floor below water
                floor_y = world.find_ground(wx, wz, ignore_foliage=True)
                bottom_y = max(world.min_y + 2, (floor_y - 1) if floor_y is not None else (deck_y - 22))
                for py in range(bottom_y, deck_y - 1):
                    mat = painter.stone_wall_block(wx, py, wz, bottom_y, deck_y, damp=0.45)
                    world.set(wx, py, wz, mat)
                    written += 1
            else:
                # Spandrel fill down to arch soffit
                for sy in range(soffit_y, deck_y - 1):
                    mat = "minecraft:deepslate_bricks" if sy == soffit_y else painter.stone_wall_block(wx, sy, wz, soffit_y, deck_y, damp=0.3)
                    world.set(wx, sy, wz, mat)
                    written += 1
            written += 2
    return written
