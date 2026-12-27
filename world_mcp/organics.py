"""Species-driven skeleton-first custom trees, blue-noise forest scatter, boulders, and SDF sculpture rigs.

ZERO lollipop spheres! Every tree uses:
  - Flared root buttresses gripping sloping ground
  - Curved tapering trunk (*_wood on bends for bark continuity)
  - Forked secondary limbs + twig accents
  - Airy billowing multi-cluster leaf clouds with internal pockets & hanging vines
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .material_painter import MaterialPainter, blob_noise_3d_hash
from .sparse_world import AIR, SparseWorld


def _smin(a: float, b: float, k: float) -> float:
    h = max(k - abs(a - b), 0.0) / max(1e-6, k)
    return min(a, b) - h * h * k * 0.25


def _capsule_sdf(px: float, py: float, pz: float, ax: float, ay: float, az: float, bx: float, by: float, bz: float, r: float) -> float:
    pax, pay, paz = px - ax, py - ay, pz - az
    bax, bay, baz = bx - ax, by - ay, bz - az
    denom = max(1e-6, bax * bax + bay * bay + baz * baz)
    h = max(0.0, min(1.0, (pax * bax + pay * bay + paz * baz) / denom))
    dx, dy, dz = pax - bax * h, pay - bay * h, paz - baz * h
    return math.sqrt(dx * dx + dy * dy + dz * dz) - r


def _place_leaf_cloud(
    world: SparseWorld,
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    leaf_palette: Sequence[str],
    rng: np.random.Generator,
    density: float = 0.78,
    vine_mat: Optional[str] = None,
    core_d: float = 0.62,
) -> int:
    ix0, ix1 = int(math.floor(cx - rx - 1)), int(math.ceil(cx + rx + 1))
    iy0, iy1 = int(math.floor(cy - ry - 1)), int(math.ceil(cy + ry + 1))
    iz0, iz1 = int(math.floor(cz - rz - 1)), int(math.ceil(cz + rz + 1))
    written = 0
    for y in range(iy0, iy1 + 1):
        for z in range(iz0, iz1 + 1):
            for x in range(ix0, ix1 + 1):
                nx = (x - cx) / max(0.5, rx)
                ny = (y - cy) / max(0.5, ry)
                nz = (z - cz) / max(0.5, rz)
                d = nx * nx + ny * ny + nz * nz
                if d > 1.06:
                    continue
                # Solid inner crown core, airy organic outer skirt
                if d > core_d and rng.random() > density:
                    continue
                if world.get(x, y, z) == AIR:
                    mat = leaf_palette[int(rng.integers(0, len(leaf_palette)))]
                    world.set(x, y, z, mat)
                    written += 1
                    if vine_mat and y == iy0 + 1 and d > 0.42 and rng.random() < 0.14:
                        drop = int(rng.integers(1, 3))
                        for vy in range(1, drop + 1):
                            if world.get(x, y - vy, z) == AIR:
                                world.set(x, y - vy, z, vine_mat)
    return written


def _place_trunk_seg(world: SparseWorld, p0: Tuple[float, float, float], p1: Tuple[float, float, float], r0: float, r1: float, mat: str) -> None:
    dist = math.sqrt((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2)
    steps = max(2, int(math.ceil(dist * 1.5)))
    for i in range(steps + 1):
        t = i / steps
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        z = p0[2] + (p1[2] - p0[2]) * t
        r = r0 + (r1 - r0) * t
        ri = int(math.ceil(r))
        for dz in range(-ri, ri + 1):
            for dx in range(-ri, ri + 1):
                if dx * dx + dz * dz <= r * r + 0.15:
                    world.set(int(round(x)) + dx, int(round(y)), int(round(z)) + dz, mat)


def place_custom_tree(
    world: SparseWorld,
    pos: Tuple[int, int, int],
    species: str = "oak",
    scale: float = 1.0,
    seed: int = 1,
) -> int:
    """Place a skeleton-first custom tree (12-35 blocks tall, zero lollipop spheres)."""
    rng = np.random.default_rng(seed)
    ox, oy, oz = pos
    written = 0

    if species == "spruce":
        h = int(round(rng.integers(14, 19) * scale))
        for r_i in range(4):
            ang = r_i * (math.pi / 2.0) + float(rng.uniform(-0.35, 0.35))
            world.set(ox + int(round(math.cos(ang))), oy, oz + int(round(math.sin(ang))), "minecraft:spruce_wood")
            world.set(ox + int(round(math.cos(ang))), oy - 1, oz + int(round(math.sin(ang))), "minecraft:spruce_wood")
        # Stop trunk 4 blocks below tip so NO bare brown bark ever peeks through upper spruce cone!
        trunk_top = oy + max(3, h - 4)
        _place_trunk_seg(
            world,
            (ox, oy, oz),
            (ox + float(rng.uniform(-0.1, 0.1)), trunk_top, oz + float(rng.uniform(-0.1, 0.1))),
            0.55 * scale,
            0.20 * scale,
            "minecraft:spruce_wood",
        )
        leaves = ("minecraft:spruce_leaves[persistent=true]", "minecraft:dark_oak_leaves[persistent=true]")
        start_y = oy + max(2, int(h * 0.22))
        span = max(1.0, (oy + h - 2) - start_y)
        for step_i, tier_y in enumerate(range(start_y, oy + h - 1)):
            t = (tier_y - start_y) / span
            base_rad = (4.4 * (1.0 - t * 0.68)) * scale
            tier_mult = 1.0 if (step_i % 2 == 0) else 0.88
            rad = max(1.35, base_rad * tier_mult + float(rng.uniform(-0.1, 0.15)))
            written += _place_leaf_cloud(
                world, ox, tier_y, oz, rad, 0.95, rad, leaves, rng, density=0.95, core_d=0.94
            )
        # Lush 2-tier 5-block cross + crisp pointed spire covering crown completely
        for cy in (oy + h - 1, oy + h):
            for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                world.set(ox + dx, cy, oz + dz, leaves[0])
                written += 1
        world.set(ox, oy + h + 1, oz, leaves[0])
        world.set(ox, oy + h + 2, oz, leaves[0])
        written += 2
        return written

    if species == "cherry":
        h = int(round(rng.integers(12, 17) * scale))
        lean_ang = float(rng.uniform(0, math.tau))
        # Gentle organic bend (no lop-sided half-shelf!)
        lean_x, lean_z = math.cos(lean_ang) * 1.8 * scale, math.sin(lean_ang) * 1.8 * scale
        mid = (ox + lean_x * 0.55, oy + h * 0.48, oz + lean_z * 0.55)
        top = (ox + lean_x, oy + h * 0.80, oz + lean_z)
        _place_trunk_seg(world, (ox, oy - 1, oz), mid, 0.8 * scale, 0.5 * scale, "minecraft:cherry_wood")
        _place_trunk_seg(world, mid, top, 0.5 * scale, 0.28, "minecraft:cherry_wood")
        leaves = ("minecraft:cherry_leaves[persistent=true]",)
        # 5 balanced branches fanned cleanly around 360°
        for b_i in range(5):
            ba = (b_i / 5.0) * math.tau + float(rng.uniform(-0.28, 0.28))
            blen = float(rng.uniform(2.5, 3.8)) * scale
            bh = float(rng.uniform(2.0, 3.4)) * scale
            end = (mid[0] + math.cos(ba) * blen, mid[1] + bh, mid[2] + math.sin(ba) * blen)
            _place_trunk_seg(world, mid, end, 0.35, 0.14, "minecraft:cherry_wood")
            written += _place_leaf_cloud(
                world, end[0], end[1] + 0.6, end[2],
                3.2 * scale, 2.1 * scale, 3.2 * scale,
                leaves, rng, density=0.84, vine_mat=leaves[0], core_d=0.72,
            )
        written += _place_leaf_cloud(
            world, top[0], top[1] + 0.8, top[2],
            3.6 * scale, 2.3 * scale, 3.6 * scale,
            leaves, rng, density=0.86, core_d=0.75,
        )
        # Soft rounded dome crown cap
        written += _place_leaf_cloud(
            world, top[0], top[1] + 1.6, top[2],
            2.2 * scale, 1.8 * scale, 2.2 * scale,
            leaves, rng, density=0.90, core_d=0.82,
        )
        # Scattered pink petal carpet under canopy
        for _ in range(int(12 * scale)):
            px = ox + int(round(lean_x * 0.5 + rng.integers(-5, 6)))
            pz = oz + int(round(lean_z * 0.5 + rng.integers(-5, 6)))
            gy = world.find_ground(px, pz, ignore_foliage=True)
            if gy is not None and world.get(px, gy + 1, pz) == AIR:
                world.set(px, gy + 1, pz, "minecraft:pink_petals")
        return written

    # Default gnarled hero OAK with lush, rounded, multi-layered canopy hiding internal branch forks
    h = int(round(rng.integers(13, 20) * scale))
    for r_i in range(4):
        ang = r_i * (math.pi * 0.5) + float(rng.uniform(-0.35, 0.35))
        rx, rz = int(round(math.cos(ang) * 1.6 * scale)), int(round(math.sin(ang) * 1.6 * scale))
        _place_trunk_seg(world, (ox + rx, oy - 2, oz + rz), (ox, oy + 2, oz), 0.48, 0.55, "minecraft:oak_wood")
    bend_x = float(rng.uniform(-1.3, 1.3)) * scale
    bend_z = float(rng.uniform(-1.3, 1.3)) * scale
    mid = (ox + bend_x * 0.55, oy + h * 0.48, oz + bend_z * 0.55)
    crown = (ox + bend_x, oy + h * 0.82, oz + bend_z)
    _place_trunk_seg(world, (ox, oy - 1, oz), mid, 0.85 * scale, 0.55 * scale, "minecraft:oak_wood")
    _place_trunk_seg(world, mid, crown, 0.55 * scale, 0.32, "minecraft:oak_wood")

    leaves = ("minecraft:oak_leaves[persistent=true]", "minecraft:azalea_leaves[persistent=true]", "minecraft:flowering_azalea_leaves[persistent=true]")
    # Lower canopy collar wrapping the branch fork cleanly (no exposed horizontal T-arms!)
    written += _place_leaf_cloud(
        world, mid[0], mid[1] + 1.8 * scale, mid[2],
        3.1 * scale, 2.2 * scale, 3.1 * scale,
        leaves, rng, density=0.84, core_d=0.72,
    )
    n_branches = int(rng.integers(4, 6))
    for i in range(n_branches):
        ang = (i / n_branches) * math.tau + float(rng.uniform(-0.3, 0.3))
        blen = float(rng.uniform(2.2, 3.4)) * scale
        bh = float(rng.uniform(2.0, 3.4)) * scale
        mid_b = (mid[0] + math.cos(ang) * blen * 0.55, mid[1] + bh * 0.55, mid[2] + math.sin(ang) * blen * 0.55)
        end = (mid[0] + math.cos(ang) * blen, mid[1] + bh, mid[2] + math.sin(ang) * blen)
        _place_trunk_seg(world, mid, end, 0.36, 0.14, "minecraft:oak_wood")
        # Wrap both mid-branch and end-branch in full billowing rounded foliage
        written += _place_leaf_cloud(
            world, mid_b[0], mid_b[1] + 0.6, mid_b[2],
            2.4 * scale, 2.0 * scale, 2.4 * scale,
            leaves, rng, density=0.85, core_d=0.72,
        )
        written += _place_leaf_cloud(
            world, end[0], end[1] + 0.6, end[2],
            float(rng.uniform(2.7, 3.6)) * scale,
            float(rng.uniform(2.1, 2.8)) * scale,
            float(rng.uniform(2.7, 3.6)) * scale,
            leaves, rng, density=0.85, vine_mat="minecraft:oak_leaves[persistent=true]", core_d=0.72,
        )
    written += _place_leaf_cloud(
        world, crown[0], crown[1] + 1.0, crown[2],
        3.6 * scale, 2.6 * scale, 3.6 * scale,
        leaves, rng, density=0.88, core_d=0.76,
    )
    # Soft rounded dome crown cap
    written += _place_leaf_cloud(
        world, crown[0], crown[1] + 1.6, crown[2],
        2.2 * scale, 1.8 * scale, 2.2 * scale,
        leaves, rng, density=0.90, core_d=0.82,
    )
    return written


def place_boulder(world: SparseWorld, pos: Tuple[int, int, int], radius: float = 3.2, seed: int = 11, painter: Optional[MaterialPainter] = None) -> int:
    """Coherent stratified boulder cluster standing proud with shoulder slabs & moss carpet."""
    painter = painter or MaterialPainter()
    rng = np.random.default_rng(seed + 91)
    ox, oy, oz = pos
    base_y = oy
    r = int(math.ceil(radius + 1.5))
    placed_coords: List[Tuple[int, int, int]] = []
    written = 0
    for y in range(base_y - 2, base_y + r + 1):
        for z in range(oz - r, oz + r + 1):
            for x in range(ox - r, ox + r + 1):
                n = blob_noise_3d_hash(x, y, z, scale=3.2, seed=seed)
                d = math.sqrt((x - ox) ** 2 + ((y - base_y) * 1.32) ** 2 + (z - oz) ** 2)
                # Always keep inner dome solid so small boulders never turn into hollow rings/donuts
                dh = math.hypot(x - ox, z - oz)
                solid_core = dh <= max(1.1, radius * 0.68) and base_y - 1 <= y <= base_y + max(1, int(round(radius * 0.72)))
                if solid_core or d <= radius + (n - 0.5) * 1.1:
                    mat = painter.pick_gradient(
                        ("minecraft:cobbled_deepslate", "minecraft:mossy_cobblestone", "minecraft:cobblestone", "minecraft:andesite", "minecraft:stone"),
                        (y - (base_y - 2)) / max(1.0, r + 2),
                        x, y, z, blob_scale=4.0,
                    )
                    world.set(x, y, z, mat)
                    placed_coords.append((x, y, z))
                    written += 1
    # Soften blocky exposed upper shoulders with bottom slabs & moss carpet
    placed_set = set(placed_coords)
    for x, y, z in placed_coords:
        if (x, y + 1, z) in placed_set:
            continue
        if y <= base_y:
            continue
        if world.get(x, y + 1, z) != AIR:
            continue
        # Only soften outer shoulder blocks (skip center peak randomly)
        dist_h = math.hypot(x - ox, z - oz)
        roll = float(rng.random())
        if dist_h >= radius * 0.45 and roll < 0.48:
            slab = "minecraft:mossy_cobblestone_slab[type=bottom]" if roll < 0.20 else "minecraft:stone_slab[type=bottom]"
            world.set(x, y + 1, z, slab)
            written += 1
        elif roll > 0.72:
            world.set(x, y + 1, z, "minecraft:moss_carpet")
            written += 1
    return written


def scatter_forest_blue_noise(
    world: SparseWorld,
    heights: np.ndarray,
    slope_deg: np.ndarray,
    exclude_mask: np.ndarray,
    moisture: np.ndarray,
    water_level: int = 62,
    spacing: float = 16.0,
    seed: int = 404,
    species_fn: Optional[Callable[[int, int, float, float], str]] = None,
    max_trees: int = 1200,
) -> int:
    """Fast jittered blue-noise (Poisson-approx) multi-tier forest & boulder scatter."""
    rng = np.random.default_rng(seed)
    h, w = heights.shape
    placed: List[Tuple[int, int]] = []
    count = 0
    step = int(max(6, spacing))

    for gz in range(step, h - step, step):
        for gx in range(step, w - step, step):
            if count >= max_trees:
                return count
            wx = int(gx + rng.integers(-step // 3, step // 3 + 1))
            wz = int(gz + rng.integers(-step // 3, step // 3 + 1))
            if not (4 <= wx < w - 4 and 4 <= wz < h - 4):
                continue
            if exclude_mask[wz, wx]:
                continue
            elev = float(heights[wz, wx])
            slp = float(slope_deg[wz, wx])
            moist = float(moisture[wz, wx])
            if elev <= water_level + 2.0 or elev > 118.0 or slp > 26.0:
                continue
    # Density clearing mask (clusters lush groves around scenic open meadows!)
            clearing = blob_noise_3d_hash(wx, 0, wz, scale=54.0, seed=seed + 7)
            if clearing < 0.24:
                continue
            # Occasional mossy boulder instead of tree
            if rng.random() < 0.12:
                place_boulder(world, (wx, int(round(elev)), wz), radius=float(rng.uniform(1.8, 3.6)), seed=seed + count)
                continue
            sp = species_fn(wx, wz, elev, moist) if species_fn else ("spruce" if elev > 92 else ("cherry" if clearing > 0.78 else "oak"))
            sc = float(rng.uniform(0.85, 1.38))
            place_custom_tree(world, (wx, int(round(elev)), wz), species=sp, scale=sc, seed=seed + count * 17)
            placed.append((wx, wz))
            count += 1
    return count


def build_knight_statue(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    scale: float = 1.0,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Colossal SDF-sculpted armored knight statue with cloak & planted greatsword (like reference Image 1!)."""
    painter = painter or MaterialPainter()
    ox, oy, oz = origin
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def _to_world(lx: int, ly: int, lz: int) -> Tuple[int, int, int]:
        return (ox + int(round(lx * ca - lz * sa)), oy + ly, oz + int(round(lx * sa + lz * ca)))

    # Stone pedestal
    pr = int(round(6 * scale))
    ph = int(round(8 * scale))
    for y in range(0, ph):
        r = pr if y < 2 or y == ph - 1 else pr - 1
        for z in range(-r, r + 1):
            for x in range(-r, r + 1):
                wx, wy, wz = _to_world(x, y, z)
                world.set(wx, wy, wz, painter.stone_wall_block(wx, wy, wz, oy, oy + ph, damp=0.35))

    # SDF armored figure above pedestal
    base_y = ph
    hx = int(round(10 * scale))
    hz = int(round(8 * scale))
    hy = int(round(36 * scale))
    written = 0

    for ly in range(0, hy + 1):
        for lz in range(-hz, hz + 1):
            for lx in range(-hx, hx + 1):
                p = (lx / scale, ly / scale, lz / scale)
                # Legs
                d_leg_l = _capsule_sdf(*p, -2.4, 0, 0, -2.0, 12, 0.2, 2.0)
                d_leg_r = _capsule_sdf(*p, 2.4, 0, 0, 2.0, 12, -0.2, 2.0)
                # Torso & broad shoulders
                d_torso = _capsule_sdf(*p, 0, 12, 0, 0, 24, 0, 4.0)
                d_pauld_l = _capsule_sdf(*p, -4.6, 22.5, 0, -6.2, 20.5, 0.5, 2.4)
                d_pauld_r = _capsule_sdf(*p, 4.6, 22.5, 0, 6.2, 20.5, 0.5, 2.4)
                # Arms crossed onto planted greatsword pommel
                d_arm_l = _capsule_sdf(*p, -5.8, 20.5, 0.5, -1.6, 15.0, 4.0, 1.5)
                d_arm_r = _capsule_sdf(*p, 5.8, 20.5, 0.5, 1.6, 15.0, 4.0, 1.5)
                # Helm + crest
                d_head = _capsule_sdf(*p, 0, 26.5, 0.3, 0, 29.0, 0.3, 2.6)
                d_crest = _capsule_sdf(*p, 0, 29.5, 0.0, 0, 32.5, -1.8, 1.0)

                d_body = d_leg_l
                for dd in (d_leg_r, d_torso, d_pauld_l, d_pauld_r, d_arm_l, d_arm_r, d_head, d_crest):
                    d_body = _smin(d_body, dd, 1.1)

                # Flowing red cloak behind torso
                cloak_z = -3.8 - (22.0 - p[1]) * 0.14 + math.sin(p[0] * 0.9) * 0.65
                in_cloak = (2.0 <= p[1] <= 23.0) and (abs(p[0]) <= 5.2 + (23.0 - p[1]) * 0.08) and (abs(p[2] - cloak_z) <= 0.85)
                # Planted greatsword straight down in front
                in_blade = (0.0 <= p[1] <= 14.5) and (abs(p[0]) <= 0.7) and (abs(p[2] - 4.3) <= 0.45)
                in_guard = (14.5 <= p[1] <= 15.6) and (abs(p[0]) <= 3.2) and (abs(p[2] - 4.3) <= 0.6)

                wx, wy, wz = _to_world(lx, base_y + ly, lz)
                if d_body <= 0.0:
                    if d_crest <= 0.0:
                        mat = "minecraft:red_terracotta"
                    elif d_pauld_l <= 0.3 or d_pauld_r <= 0.3:
                        mat = "minecraft:gold_block" if (ly % 3 == 0) else "minecraft:andesite"
                    elif p[1] >= 26.0 and p[2] > 2.3 and abs(p[0]) <= 1.2 and abs(p[1] - 27.6) <= 0.6:
                        mat = "minecraft:deepslate_tiles"  # visor slit
                    else:
                        mat = painter.pick_gradient(("minecraft:tuff", "minecraft:stone", "minecraft:andesite", "minecraft:polished_andesite"), p[1] / 30.0, wx, wy, wz, blob_scale=4.0)
                    world.set(wx, wy, wz, mat)
                    written += 1
                elif in_cloak:
                    mat = painter.pick_gradient(("minecraft:red_nether_bricks", "minecraft:red_terracotta", "minecraft:red_concrete"), p[1] / 23.0, wx, wy, wz, blob_scale=3.8)
                    world.set(wx, wy, wz, mat)
                    written += 1
                elif in_guard:
                    world.set(wx, wy, wz, "minecraft:gold_block")
                    written += 1
                elif in_blade:
                    world.set(wx, wy, wz, "minecraft:iron_block" if p[0] == 0 else "minecraft:light_gray_concrete")
                    written += 1
    return written
