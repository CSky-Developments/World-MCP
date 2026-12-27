"""Coherent procedural noise, Oklab material ramps, and geological weathering painter.

Strictly bans 1:1 white-noise confetti and (x+z)%2 checkerboards.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from scipy.ndimage import gaussian_filter

from .registry import BlockRegistry, get_registry
from .sparse_world import SparseWorld


def value_noise_2d(h: int, w: int, scale: float, seed: int = 0) -> np.ndarray:
    """Fast smooth vectorized 2D value noise in [0, 1] using bilinear upsampling."""
    rng = np.random.default_rng(seed)
    gh = max(2, int(math.ceil(h / scale)) + 2)
    gw = max(2, int(math.ceil(w / scale)) + 2)
    grid = rng.random((gh, gw), dtype=np.float32)

    y = np.linspace(0, gh - 2, h, dtype=np.float32)
    x = np.linspace(0, gw - 2, w, dtype=np.float32)
    yi = np.floor(y).astype(np.int32)
    xi = np.floor(x).astype(np.int32)
    yf = y - yi
    xf = x - xi
    # Smoothstep fade
    uy = yf * yf * (3.0 - 2.0 * yf)
    ux = xf * xf * (3.0 - 2.0 * xf)

    g00 = grid[yi[:, None], xi[None, :]]
    g10 = grid[yi[:, None], xi[None, :] + 1]
    g01 = grid[yi[:, None] + 1, xi[None, :]]
    g11 = grid[yi[:, None] + 1, xi[None, :] + 1]

    nx0 = g00 + (g10 - g00) * ux[None, :]
    nx1 = g01 + (g11 - g01) * ux[None, :]
    return nx0 + (nx1 - nx0) * uy[:, None]


def fbm_2d(h: int, w: int, base_scale: float = 128.0, octaves: int = 5, persistence: float = 0.5, lacunarity: float = 2.0, seed: int = 1) -> np.ndarray:
    """Multi-octave fractal Brownian motion in [0, 1]."""
    out = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    scale = base_scale
    for i in range(octaves):
        out += amp * value_noise_2d(h, w, max(2.0, scale), seed=seed + i * 97)
        norm += amp
        amp *= persistence
        scale /= lacunarity
    out /= max(1e-6, norm)
    return out


def ridged_fbm_2d(h: int, w: int, base_scale: float = 180.0, octaves: int = 5, seed: int = 17) -> np.ndarray:
    """Sharp tectonic ridge multifractal noise in [0, 1]."""
    out = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    weight = np.ones((h, w), dtype=np.float32)
    scale = base_scale
    for i in range(octaves):
        n = value_noise_2d(h, w, max(2.0, scale), seed=seed + i * 131)
        ridge = 1.0 - np.abs(n * 2.0 - 1.0)
        ridge = ridge * ridge * weight
        weight = np.clip(ridge * 1.8, 0.25, 1.0)
        out += ridge * amp
        norm += amp
        amp *= 0.52
        scale /= 2.05
    out /= max(1e-6, norm)
    return np.clip(out, 0.0, 1.0)


def domain_warp_2d(field: np.ndarray, strength: float = 28.0, scale: float = 110.0, seed: int = 42) -> np.ndarray:
    """Warp a 2D height/noise field smoothly with orthogonal fBm offsets."""
    h, w = field.shape
    wx = (fbm_2d(h, w, base_scale=scale, octaves=3, seed=seed) - 0.5) * 2.0 * strength
    wy = (fbm_2d(h, w, base_scale=scale, octaves=3, seed=seed + 313) - 0.5) * 2.0 * strength
    yy, xx = np.meshgrid(np.arange(h, dtype=np.float32), np.arange(w, dtype=np.float32), indexing="ij")
    sx = np.clip(np.round(xx + wx).astype(np.int32), 0, w - 1)
    sy = np.clip(np.round(yy + wy).astype(np.int32), 0, h - 1)
    return field[sy, sx]


def blob_noise_3d_hash(x: int, y: int, z: int, scale: float = 6.0, seed: int = 7) -> float:
    """Smooth low-frequency 3D trilinear value noise in [0, 1] (zero confetti!)."""
    fx, fy, fz = x / scale, y / scale, z / scale
    ix, iy, iz = math.floor(fx), math.floor(fy), math.floor(fz)
    tx, ty, tz = fx - ix, fy - iy, fz - iz
    tx = tx * tx * (3.0 - 2.0 * tx)
    ty = ty * ty * (3.0 - 2.0 * ty)
    tz = tz * tz * (3.0 - 2.0 * tz)

    def _h(a: int, b: int, c: int) -> float:
        n = (a * 374761393 + b * 668265263 + c * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0

    c000 = _h(ix, iy, iz)
    c100 = _h(ix + 1, iy, iz)
    c010 = _h(ix, iy + 1, iz)
    c110 = _h(ix + 1, iy + 1, iz)
    c001 = _h(ix, iy, iz + 1)
    c101 = _h(ix + 1, iy, iz + 1)
    c011 = _h(ix, iy + 1, iz + 1)
    c111 = _h(ix + 1, iy + 1, iz + 1)

    c00 = c000 + (c100 - c000) * tx
    c10 = c010 + (c110 - c010) * tx
    c01 = c001 + (c101 - c001) * tx
    c11 = c011 + (c111 - c011) * tx
    c0 = c00 + (c10 - c00) * ty
    c1 = c01 + (c11 - c01) * ty
    return c0 + (c1 - c0) * tz


class MaterialPainter:
    """Coherent Oklab weathering & gradient painter for studio architecture and terrain."""

    def __init__(self, registry: Optional[BlockRegistry] = None, seed: int = 101) -> None:
        self.registry = registry or get_registry()
        self.seed = seed

    def pick_gradient(self, ramp: Sequence[str], t: float, x: int, y: int, z: int, blob_scale: float = 5.5, jitter: float = 0.22) -> str:
        """Pick from a bottom-to-top or dark-to-light ramp with smooth 3D blob jitter."""
        if not ramp:
            return "minecraft:stone"
        n = blob_noise_3d_hash(x, y, z, scale=blob_scale, seed=self.seed)
        val = max(0.0, min(0.9999, t + (n - 0.5) * jitter))
        return ramp[int(val * len(ramp))]

    def stone_wall_block(self, x: int, y: int, z: int, base_y: int, top_y: int, damp: float = 0.25) -> str:
        """3-band weathered masonry gradient: dark/mossy base -> mid stone bricks -> light upper rim."""
        span = max(1, top_y - base_y)
        h_frac = (y - base_y) / span
        n = blob_noise_3d_hash(x, y, z, scale=4.8, seed=self.seed + 13)
        if h_frac < 0.16:
            return "minecraft:deepslate_bricks" if n < 0.45 else ("minecraft:mossy_cobblestone" if n < 0.45 + damp * 0.6 else "minecraft:cobbled_deepslate")
        if h_frac < 0.34:
            if n < damp * 0.8:
                return "minecraft:mossy_stone_bricks"
            return "minecraft:tuff_bricks" if n < 0.55 else "minecraft:cobblestone"
        if h_frac < 0.78:
            if n < 0.24:
                return "minecraft:cracked_stone_bricks"
            if n < 0.50:
                return "minecraft:andesite"
            return "minecraft:stone_bricks"
        return "minecraft:polished_andesite" if n < 0.45 else "minecraft:stone"

    def road_surface_block(self, x: int, y: int, z: int, edge_dist: float, wear: float = 0.5) -> str:
        """Natural worn medieval road palette (clusters 3-6 blocks wide, never checkerboard)."""
        n1 = blob_noise_3d_hash(x, 0, z, scale=6.0, seed=self.seed + 71)
        n2 = blob_noise_3d_hash(x, 1, z, scale=3.2, seed=self.seed + 99)
        v = n1 * 0.7 + n2 * 0.3
        if edge_dist > 0.72:
            return "minecraft:coarse_dirt" if v < 0.52 else "minecraft:rooted_dirt"
        if wear > 0.6:
            if v < 0.30:
                return "minecraft:cobblestone"
            if v < 0.55:
                return "minecraft:andesite"
            if v < 0.78:
                return "minecraft:gravel"
            return "minecraft:stone_bricks"
        return "minecraft:dirt_path" if v < 0.48 else ("minecraft:coarse_dirt" if v < 0.78 else "minecraft:gravel")

    def weather_bbox(
        self,
        world: SparseWorld,
        bbox: Tuple[int, int, int, int, int, int],
        targets: Sequence[str],
        ramp: Sequence[str],
        blob_scale: float = 5.0,
    ) -> int:
        """Apply cohesive vertical + blob noise weathering strictly to matching target blocks."""
        x0, y0, z0, x1, y1, z1 = bbox
        tset = {t if ":" in t else f"minecraft:{t}" for t in targets}
        changed = 0
        span = max(1, y1 - y0)
        for wx, wy, wz, st in list(world.iter_region_voxels(bbox)):
            base = st.split("[", 1)[0]
            if base not in tset:
                continue
            t = (wy - y0) / span
            new_st = self.pick_gradient(ramp, t, wx, wy, wz, blob_scale=blob_scale)
            if new_st != st:
                world.set(wx, wy, wz, new_st)
                changed += 1
        return changed
