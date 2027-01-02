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

from .architecture import OrientedBuilder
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
        h = int(round(rng.integers(14, 20) * scale))
        lean_ang = float(rng.uniform(0.0, math.tau))
        lean_mag = float(rng.uniform(0.45, 1.15)) * scale
        lx_off = math.cos(lean_ang) * lean_mag
        lz_off = math.sin(lean_ang) * lean_mag

        # Flared uneven root buttresses gripping ground
        n_roots = int(rng.integers(4, 6))
        for r_i in range(n_roots):
            ang = (r_i / n_roots) * math.tau + float(rng.uniform(-0.35, 0.35))
            rlen = float(rng.uniform(1.4, 2.2)) * scale
            _place_trunk_seg(
                world,
                (ox + math.cos(ang) * rlen, oy - 2, oz + math.sin(ang) * rlen),
                (ox + lx_off * 0.1, oy + 1.8 * scale, oz + lz_off * 0.1),
                0.42 * scale,
                0.46 * scale,
                "minecraft:spruce_wood",
            )

        # Curved/leaning trunk stopping 3-4 blocks below tip so bark never pokes out
        def _spruce_center(y_val: float) -> Tuple[float, float]:
            t_h = max(0.0, min(1.0, (y_val - oy) / max(1.0, h)))
            curve = t_h ** 1.35
            return (ox + lx_off * curve, oz + lz_off * curve)

        trunk_top = oy + max(4, h - int(rng.integers(3, 5)))
        mid_y = oy + (trunk_top - oy) * 0.52
        mcx, mcz = _spruce_center(mid_y)
        tcx, tcz = _spruce_center(trunk_top)
        _place_trunk_seg(world, (ox, oy - 1, oz), (mcx, mid_y, mcz), 0.58 * scale, 0.36 * scale, "minecraft:spruce_wood")
        _place_trunk_seg(world, (mcx, mid_y, mcz), (tcx, trunk_top, tcz), 0.36 * scale, 0.18 * scale, "minecraft:spruce_wood")

        leaves_outer = ("minecraft:spruce_leaves[persistent=true]", "minecraft:spruce_leaves[persistent=true]", "minecraft:dark_oak_leaves[persistent=true]")
        leaves_under = ("minecraft:dark_oak_leaves[persistent=true]", "minecraft:spruce_leaves[persistent=true]")
        wind_ang = float(rng.uniform(0.0, math.tau))
        start_y = oy + max(3, int(round(h * 0.20)))
        end_y = oy + h - 3
        tier_y = start_y
        whorl_idx = 0
        spiral_off = float(rng.uniform(0.0, math.tau))
        while tier_y <= end_y:
            t = (tier_y - start_y) / max(1.0, end_y - start_y)
            cx, cz = _spruce_center(tier_y)
            # Soft central needle collar right around trunk
            collar_r = max(0.9, (1.65 - t * 0.85) * scale)
            written += _place_leaf_cloud(world, cx, tier_y + 0.2, cz, collar_r, 0.9, collar_r, leaves_under, rng, density=0.92, core_d=0.80)

            n_spokes = int(rng.integers(4, 7))
            base_reach = (4.9 * ((1.0 - t * 0.72) ** 0.95)) * scale
            for s_i in range(n_spokes):
                ang = spiral_off + (s_i / n_spokes) * math.tau + float(rng.uniform(-0.34, 0.34))
                # Asymmetric reach with gentle prevailing wind bias
                wind_bias = 1.0 + 0.16 * math.cos(ang - wind_ang)
                reach = max(1.2, base_reach * float(rng.uniform(0.68, 1.32)) * wind_bias)
                dx_s, dz_s = math.cos(ang), math.sin(ang)
                # Hidden inner wood twig on longer lower boughs
                if t < 0.65 and reach >= 2.6:
                    twig_end = (cx + dx_s * reach * 0.45, tier_y - 0.3, cz + dz_s * reach * 0.45)
                    _place_trunk_seg(world, (cx, tier_y, cz), twig_end, 0.16, 0.10, "minecraft:spruce_wood")
                # Drooping needle clusters marching outward along each spoke
                n_steps = max(2, int(round(reach * 0.95)))
                for st_i in range(1, n_steps + 1):
                    u = st_i / n_steps
                    # Droop harder near outer bough tip, flatter near crown
                    droop = (1.65 * (1.0 - t * 0.75) * (u ** 1.45)) * scale
                    px = cx + dx_s * (reach * u)
                    py = tier_y - droop
                    pz = cz + dz_s * (reach * u)
                    puff_r = max(1.05, (1.52 - 0.36 * u) * (1.0 - t * 0.28) * scale)
                    pal = leaves_under if (u < 0.50 and t < 0.75) else leaves_outer
                    written += _place_leaf_cloud(world, px, py, pz, puff_r, 0.92, puff_r, pal, rng, density=0.90, core_d=0.72)
                # Hanging outer drooping leaf tip
                if reach >= 1.6 and rng.random() < 0.85:
                    tx_tip = int(round(cx + dx_s * reach))
                    tz_tip = int(round(cz + dz_s * reach))
                    ty_tip = int(round(tier_y - (1.65 * (1.0 - t * 0.75)) * scale))
                    if world.get(tx_tip, ty_tip, tz_tip) == AIR:
                        world.set(tx_tip, ty_tip, tz_tip, "minecraft:spruce_leaves[persistent=true]")
                        written += 1
                    if world.get(tx_tip, ty_tip - 1, tz_tip) == AIR and rng.random() < 0.68:
                        world.set(tx_tip, ty_tip - 1, tz_tip, "minecraft:spruce_leaves[persistent=true]")
                        written += 1
            # Airy vertical gaps between lower whorls so conifer never reads as a solid traffic cone
            tier_y += int(rng.integers(2, 4)) if t < 0.58 else 2
            spiral_off += 0.92 + float(rng.uniform(-0.22, 0.22))
            whorl_idx += 1

        # Graceful pointed upper spire fully hiding trunk top
        scx, scz = _spruce_center(oy + h)
        sxi, szi = int(round(scx)), int(round(scz))
        for cy_off in (-2, -1):
            cy = oy + h + cy_off
            written += _place_leaf_cloud(world, scx, cy, scz, 1.35 if cy_off == -2 else 0.95, 0.8, 1.35 if cy_off == -2 else 0.95, leaves_outer, rng, density=0.92, core_d=0.82)
        for cy in (oy + h, oy + h + 1, oy + h + 2):
            world.set(sxi, cy, szi, "minecraft:spruce_leaves[persistent=true]")
            written += 1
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

    if species == "willow":
        h = int(round(rng.integers(12, 16) * scale))
        lean_ang = float(rng.uniform(0, math.tau))
        lean_x = math.cos(lean_ang) * 2.2 * scale
        lean_z = math.sin(lean_ang) * 2.2 * scale
        # Flared wet roots gripping bank
        for r_i in range(4):
            ang = r_i * (math.pi * 0.5) + float(rng.uniform(-0.35, 0.35))
            rx, rz = int(round(math.cos(ang) * 1.8 * scale)), int(round(math.sin(ang) * 1.8 * scale))
            _place_trunk_seg(world, (ox + rx, oy - 1, oz + rz), (ox, oy + 2, oz), 0.45, 0.52, "minecraft:oak_wood")
        mid = (ox + lean_x * 0.55, oy + h * 0.52, oz + lean_z * 0.55)
        top = (ox + lean_x, oy + h * 0.85, oz + lean_z)
        _place_trunk_seg(world, (ox, oy - 1, oz), mid, 0.85 * scale, 0.56 * scale, "minecraft:oak_wood")
        _place_trunk_seg(world, mid, top, 0.56 * scale, 0.32 * scale, "minecraft:oak_wood")
        leaves = ("minecraft:oak_leaves[persistent=true]",)
        crown_leaves = ("minecraft:oak_leaves[persistent=true]", "minecraft:oak_leaves[persistent=true]", "minecraft:moss_block")
        # Sweeping arched limbs + cascading hanging leaf curtains stopping >= oy + 2
        min_curtain_y = oy + 2
        n_limbs = int(rng.integers(5, 7))
        for i in range(n_limbs):
            ba = (i / n_limbs) * math.tau + float(rng.uniform(-0.24, 0.24))
            blen = float(rng.uniform(3.8, 5.4)) * scale
            bh = float(rng.uniform(1.8, 3.0)) * scale
            arch_mid = (top[0] + math.cos(ba) * blen * 0.5, top[1] + bh * 0.72, top[2] + math.sin(ba) * blen * 0.5)
            end = (top[0] + math.cos(ba) * blen, top[1] + bh * 0.25, top[2] + math.sin(ba) * blen)
            _place_trunk_seg(world, mid, arch_mid, 0.36, 0.24, "minecraft:oak_wood")
            _place_trunk_seg(world, arch_mid, end, 0.24, 0.14, "minecraft:oak_wood")
            written += _place_leaf_cloud(
                world, arch_mid[0], arch_mid[1] + 0.4, arch_mid[2],
                2.8 * scale, 1.8 * scale, 2.8 * scale,
                crown_leaves, rng, density=0.86, core_d=0.72,
            )
            written += _place_leaf_cloud(
                world, end[0], end[1] + 0.5, end[2],
                2.6 * scale, 1.6 * scale, 2.6 * scale,
                leaves, rng, density=0.85, core_d=0.70,
            )
            # Drape cascading curtain strands down from outer arc (walkable underneath!)
            ex_i, ey_i, ez_i = int(round(end[0])), int(round(end[1])), int(round(end[2]))
            for cz in range(ez_i - 2, ez_i + 3):
                for cx in range(ex_i - 2, ex_i + 3):
                    dh = math.hypot(cx - end[0], cz - end[2])
                    if dh > 2.4 * scale or rng.random() > 0.62:
                        continue
                    # Attach strand only if there is an existing leaf above it
                    anchor_y = None
                    for scan_y in range(ey_i + 2, ey_i - 2, -1):
                        if world.get(cx, scan_y, cz).startswith("minecraft:oak_leaves"):
                            anchor_y = scan_y
                            break
                    if anchor_y is None:
                        continue
                    drop = int(rng.integers(3, max(4, int(round(7 * scale)))))
                    for dy in range(1, drop + 1):
                        wy = anchor_y - dy
                        if wy < min_curtain_y:
                            break
                        if world.get(cx, wy, cz) == AIR:
                            world.set(cx, wy, cz, "minecraft:oak_leaves[persistent=true]")
                            written += 1
        written += _place_leaf_cloud(
            world, top[0], top[1] + 1.4, top[2],
            3.6 * scale, 2.2 * scale, 3.6 * scale,
            crown_leaves, rng, density=0.90, core_d=0.76,
        )
        return written

    if species == "ancient_oak":
        h = int(round(rng.integers(20, 26) * scale))
        # Wide 2-3 block flared root buttresses gripping ground
        n_roots = int(rng.integers(5, 7))
        for r_i in range(n_roots):
            ang = (r_i / n_roots) * math.tau + float(rng.uniform(-0.28, 0.28))
            rlen = float(rng.uniform(2.4, 3.4)) * scale
            rx = int(round(math.cos(ang) * rlen))
            rz = int(round(math.sin(ang) * rlen))
            _place_trunk_seg(world, (ox + rx, oy - 2, oz + rz), (ox, oy + 4.2 * scale, oz), 0.72 * scale, 0.95 * scale, "minecraft:oak_wood")
        # Thick twisted tapering trunk
        bx1 = float(rng.uniform(-1.5, 1.5)) * scale
        bz1 = float(rng.uniform(-1.5, 1.5)) * scale
        bx2 = bx1 + float(rng.uniform(-1.6, 1.6)) * scale
        bz2 = bz1 + float(rng.uniform(-1.6, 1.6)) * scale
        lower = (ox + bx1 * 0.45, oy + h * 0.34, oz + bz1 * 0.45)
        mid = (ox + bx1, oy + h * 0.58, oz + bz1)
        crown = (ox + bx2, oy + h * 0.84, oz + bz2)
        _place_trunk_seg(world, (ox, oy - 1, oz), lower, 1.45 * scale, 1.15 * scale, "minecraft:oak_wood")
        _place_trunk_seg(world, lower, mid, 1.15 * scale, 0.88 * scale, "minecraft:oak_wood")
        _place_trunk_seg(world, mid, crown, 0.88 * scale, 0.50 * scale, "minecraft:oak_wood")
        leaves = (
            "minecraft:oak_leaves[persistent=true]",
            "minecraft:oak_leaves[persistent=true]",
            "minecraft:azalea_leaves[persistent=true]",
            "minecraft:flowering_azalea_leaves[persistent=true]",
        )
        # Lower canopy collar wrapping heavy branch union
        written += _place_leaf_cloud(
            world, mid[0], mid[1] + 2.0 * scale, mid[2],
            4.8 * scale, 2.8 * scale, 4.8 * scale,
            leaves, rng, density=0.86, core_d=0.72,
        )
        n_branches = int(rng.integers(6, 8))
        for i in range(n_branches):
            ang = (i / n_branches) * math.tau + float(rng.uniform(-0.22, 0.22))
            fork_pt = lower if (i % 3 == 0) else mid
            blen = float(rng.uniform(4.2, 6.2)) * scale
            bh = float(rng.uniform(3.2, 5.2)) * scale
            mb = (fork_pt[0] + math.cos(ang) * blen * 0.56, fork_pt[1] + bh * 0.62, fork_pt[2] + math.sin(ang) * blen * 0.56)
            end = (fork_pt[0] + math.cos(ang) * blen, fork_pt[1] + bh, fork_pt[2] + math.sin(ang) * blen)
            _place_trunk_seg(world, fork_pt, mb, 0.58 * scale, 0.34 * scale, "minecraft:oak_wood")
            _place_trunk_seg(world, mb, end, 0.34 * scale, 0.18 * scale, "minecraft:oak_wood")
            written += _place_leaf_cloud(
                world, mb[0], mb[1] + 0.9, mb[2],
                3.6 * scale, 2.5 * scale, 3.6 * scale,
                leaves, rng, density=0.85, core_d=0.72,
            )
            written += _place_leaf_cloud(
                world, end[0], end[1] + 0.9, end[2],
                float(rng.uniform(3.5, 4.6)) * scale,
                float(rng.uniform(2.4, 3.2)) * scale,
                float(rng.uniform(3.5, 4.6)) * scale,
                leaves, rng, density=0.84, vine_mat="minecraft:oak_leaves[persistent=true]", core_d=0.70,
            )
        written += _place_leaf_cloud(
            world, crown[0], crown[1] + 1.4, crown[2],
            5.0 * scale, 3.2 * scale, 5.0 * scale,
            leaves, rng, density=0.88, core_d=0.75,
        )
        written += _place_leaf_cloud(
            world, crown[0], crown[1] + 2.6, crown[2],
            3.2 * scale, 2.2 * scale, 3.2 * scale,
            leaves, rng, density=0.90, core_d=0.80,
        )
        return written

    if species == "pine":
        h = int(round(rng.integers(19, 28) * scale))
        lean_ang = float(rng.uniform(0.0, math.tau))
        lean_mag = float(rng.uniform(0.95, 2.05)) * scale
        lx_off = math.cos(lean_ang) * lean_mag
        lz_off = math.sin(lean_ang) * lean_mag

        # Flared root buttresses gripping rocky slopes
        n_roots = int(rng.integers(4, 6))
        for r_i in range(n_roots):
            ang = (r_i / n_roots) * math.tau + float(rng.uniform(-0.34, 0.34))
            rlen = float(rng.uniform(1.6, 2.4)) * scale
            _place_trunk_seg(
                world,
                (ox + math.cos(ang) * rlen, oy - 2, oz + math.sin(ang) * rlen),
                (ox + lx_off * 0.12, oy + 2.1 * scale, oz + lz_off * 0.12),
                0.46 * scale,
                0.50 * scale,
                "minecraft:spruce_wood",
            )

        def _pine_center(y_val: float) -> Tuple[float, float]:
            t_h = max(0.0, min(1.0, (y_val - oy) / max(1.0, h)))
            curve = t_h ** 1.25
            s_bend = math.sin(t_h * math.pi) * 0.45 * scale
            return (
                ox + lx_off * curve - math.sin(lean_ang) * s_bend,
                oz + lz_off * curve + math.cos(lean_ang) * s_bend,
            )

        # Stop trunk 3-4 blocks below tip so bark never peeks out of crown
        trunk_top = oy + max(5, h - int(rng.integers(3, 5)))
        mid_y = oy + (trunk_top - oy) * 0.50
        mcx, mcz = _pine_center(mid_y)
        tcx, tcz = _pine_center(trunk_top)
        _place_trunk_seg(world, (ox, oy - 1, oz), (mcx, mid_y, mcz), 0.64 * scale, 0.40 * scale, "minecraft:spruce_wood")
        _place_trunk_seg(world, (mcx, mid_y, mcz), (tcx, trunk_top, tcz), 0.40 * scale, 0.20 * scale, "minecraft:spruce_wood")

        leaves_outer = ("minecraft:spruce_leaves[persistent=true]", "minecraft:spruce_leaves[persistent=true]", "minecraft:dark_oak_leaves[persistent=true]")
        leaves_under = ("minecraft:dark_oak_leaves[persistent=true]", "minecraft:spruce_leaves[persistent=true]")
        wind_ang = lean_ang + float(rng.uniform(-0.55, 0.55))
        start_y = oy + max(5, int(round(h * 0.34)))
        end_y = oy + h - 3
        tier_y = start_y
        spiral_off = float(rng.uniform(0.0, math.tau))
        while tier_y <= end_y:
            t = (tier_y - start_y) / max(1.0, end_y - start_y)
            cx, cz = _pine_center(tier_y)
            # Slender alpine trunk collar
            collar_r = max(0.85, (1.45 - t * 0.65) * scale)
            written += _place_leaf_cloud(world, cx, tier_y + 0.15, cz, collar_r, 0.85, collar_r, leaves_under, rng, density=0.90, core_d=0.78)

            n_spokes = int(rng.integers(4, 7))
            # Wider windswept mid-upper boughs than traffic-cone taper
            env = (1.0 - t * 0.66) * (0.92 + 0.18 * math.sin(t * math.pi))
            base_reach = (4.6 * env) * scale
            for s_i in range(n_spokes):
                ang = spiral_off + (s_i / n_spokes) * math.tau + float(rng.uniform(-0.36, 0.36))
                wind_bias = 1.0 + 0.26 * math.cos(ang - wind_ang)
                reach = max(1.1, base_reach * float(rng.uniform(0.62, 1.35)) * wind_bias)
                dx_s, dz_s = math.cos(ang), math.sin(ang)
                if t < 0.72 and reach >= 2.5:
                    twig_end = (cx + dx_s * reach * 0.48, tier_y - 0.25, cz + dz_s * reach * 0.48)
                    _place_trunk_seg(world, (cx, tier_y, cz), twig_end, 0.18, 0.10, "minecraft:spruce_wood")
                n_steps = max(2, int(round(reach * 0.95)))
                for st_i in range(1, n_steps + 1):
                    u = st_i / n_steps
                    # Graceful drooping branch arch on lower tiers, slightly flatter higher up
                    droop = (1.35 * (1.0 - t * 0.82) * (u ** 1.4)) * scale
                    px = cx + dx_s * (reach * u)
                    py = tier_y - droop
                    pz = cz + dz_s * (reach * u)
                    puff_r = max(1.05, (1.48 - 0.32 * u) * (1.0 - t * 0.24) * scale)
                    pal = leaves_under if (u < 0.48 and t < 0.80) else leaves_outer
                    written += _place_leaf_cloud(world, px, py, pz, puff_r, 0.88, puff_r, pal, rng, density=0.88, core_d=0.70)
                if reach >= 1.6 and rng.random() < 0.82:
                    tx_tip = int(round(cx + dx_s * reach))
                    tz_tip = int(round(cz + dz_s * reach))
                    ty_tip = int(round(tier_y - (1.35 * (1.0 - t * 0.82)) * scale))
                    if world.get(tx_tip, ty_tip, tz_tip) == AIR:
                        world.set(tx_tip, ty_tip, tz_tip, "minecraft:spruce_leaves[persistent=true]")
                        written += 1
                    if world.get(tx_tip, ty_tip - 1, tz_tip) == AIR and rng.random() < 0.58:
                        world.set(tx_tip, ty_tip - 1, tz_tip, "minecraft:spruce_leaves[persistent=true]")
                        written += 1
            # Generous airy vertical gap between highland pine tiers
            tier_y += int(rng.integers(2, 4)) if t < 0.72 else 2
            spiral_off += 1.05 + float(rng.uniform(-0.25, 0.25))

        # Irregular crown tuft covering top bark cleanly
        scx, scz = _pine_center(oy + h)
        sxi, szi = int(round(scx)), int(round(scz))
        written += _place_leaf_cloud(world, scx, oy + h - 1.5, scz, 1.8 * scale, 1.1 * scale, 1.8 * scale, leaves_outer, rng, density=0.88, core_d=0.76)
        written += _place_leaf_cloud(world, scx, oy + h - 0.3, scz, 1.15 * scale, 0.9 * scale, 1.15 * scale, leaves_outer, rng, density=0.92, core_d=0.82)
        world.set(sxi, oy + h + 1, szi, "minecraft:spruce_leaves[persistent=true]")
        world.set(sxi, oy + h + 2, szi, "minecraft:spruce_leaves[persistent=true]")
        written += 2
        return written

    if species == "birch_highland":
        h = int(round(rng.integers(12, 18) * scale))
        forked = bool(rng.random() < 0.55)
        lean_ang = float(rng.uniform(0.0, math.tau))
        lean_x = math.cos(lean_ang) * float(rng.uniform(1.0, 2.1)) * scale
        lean_z = math.sin(lean_ang) * float(rng.uniform(1.0, 2.1)) * scale

        # Subtle white-bark root flare gripping ground
        n_roots = int(rng.integers(3, 5))
        for r_i in range(n_roots):
            ang = (r_i / n_roots) * math.tau + float(rng.uniform(-0.38, 0.38))
            rlen = float(rng.uniform(1.2, 1.8)) * scale
            _place_trunk_seg(
                world,
                (ox + math.cos(ang) * rlen, oy - 1, oz + math.sin(ang) * rlen),
                (ox, oy + 1.5 * scale, oz),
                0.34 * scale,
                0.38 * scale,
                "minecraft:birch_wood",
            )

        base_split_y = oy + int(round(h * float(rng.uniform(0.24, 0.38))))
        split_pt = (ox + lean_x * 0.25, float(base_split_y), oz + lean_z * 0.25)
        # Use birch_log on vertical base segment if nearly straight, birch_wood on bends
        _place_trunk_seg(world, (ox, oy - 1, oz), (ox, oy + 2, oz), 0.52 * scale, 0.44 * scale, "minecraft:birch_log[axis=y]")
        _place_trunk_seg(world, (ox, oy + 2, oz), split_pt, 0.44 * scale, 0.38 * scale, "minecraft:birch_wood")

        leaves_air = (
            "minecraft:birch_leaves[persistent=true]",
            "minecraft:birch_leaves[persistent=true]",
            "minecraft:birch_leaves[persistent=true]",
            "minecraft:oak_leaves[persistent=true]",
        )

        # 1 main leaning stem or 2 graceful diverging twin stems
        stems = []
        if forked:
            opp_ang = lean_ang + math.pi + float(rng.uniform(-0.45, 0.45))
            stems.append((
                (ox + lean_x, oy + h * 0.88, oz + lean_z),
                0.34 * scale,
                1.0,
            ))
            sub_h = h * float(rng.uniform(0.74, 0.88))
            stems.append((
                (split_pt[0] + math.cos(opp_ang) * float(rng.uniform(1.8, 2.8)) * scale, oy + sub_h, split_pt[2] + math.sin(opp_ang) * float(rng.uniform(1.8, 2.8)) * scale),
                0.28 * scale,
                0.85,
            ))
        else:
            stems.append((
                (ox + lean_x, oy + h * 0.86, oz + lean_z),
                0.38 * scale,
                1.0,
            ))

        for s_end, r_start, s_fac in stems:
            s_mid = (
                split_pt[0] + (s_end[0] - split_pt[0]) * 0.52 + float(rng.uniform(-0.45, 0.45)) * scale,
                split_pt[1] + (s_end[1] - split_pt[1]) * 0.52,
                split_pt[2] + (s_end[2] - split_pt[2]) * 0.52 + float(rng.uniform(-0.45, 0.45)) * scale,
            )
            _place_trunk_seg(world, split_pt, s_mid, r_start, r_start * 0.72, "minecraft:birch_wood")
            _place_trunk_seg(world, s_mid, s_end, r_start * 0.72, 0.16 * scale, "minecraft:birch_wood")

            # Ascending delicate side twigs with airy leaf clouds (showing white bark inside!)
            n_twigs = 3 if forked else 4
            for t_i in range(n_twigs):
                ta = (t_i / n_twigs) * math.tau + float(rng.uniform(-0.35, 0.35))
                anchor = s_mid if (t_i % 2 == 0) else (
                    (s_mid[0] + s_end[0]) * 0.5,
                    (s_mid[1] + s_end[1]) * 0.5,
                    (s_mid[2] + s_end[2]) * 0.5,
                )
                tlen = float(rng.uniform(1.8, 3.0)) * scale * s_fac
                th = float(rng.uniform(1.5, 2.8)) * scale
                t_end = (anchor[0] + math.cos(ta) * tlen, anchor[1] + th, anchor[2] + math.sin(ta) * tlen)
                _place_trunk_seg(world, anchor, t_end, 0.16, 0.10, "minecraft:birch_wood")
                written += _place_leaf_cloud(
                    world, t_end[0], t_end[1] + 0.45, t_end[2],
                    float(rng.uniform(1.9, 2.6)) * scale * s_fac,
                    float(rng.uniform(1.5, 2.2)) * scale,
                    float(rng.uniform(1.9, 2.6)) * scale * s_fac,
                    leaves_air, rng, density=0.72, vine_mat="minecraft:birch_leaves[persistent=true]", core_d=0.58,
                )
            # Graceful airy apex cluster
            written += _place_leaf_cloud(
                world, s_end[0], s_end[1] + 0.8, s_end[2],
                2.5 * scale * s_fac, 2.1 * scale, 2.5 * scale * s_fac,
                leaves_air, rng, density=0.76, core_d=0.62,
            )
            written += _place_leaf_cloud(
                world, s_end[0] + float(rng.uniform(-0.7, 0.7)) * scale, s_end[1] + 1.9 * scale, s_end[2] + float(rng.uniform(-0.7, 0.7)) * scale,
                1.65 * scale * s_fac, 1.45 * scale, 1.65 * scale * s_fac,
                leaves_air, rng, density=0.78, core_d=0.66,
            )
        return written

    # Default gnarled hero OAK: flared roots, curved trunk splitting into 3-4 distinct limbs,
    # irregular multi-cluster billowing canopy (ZERO straight lollipop balls!)
    h = int(round(rng.integers(14, 21) * scale))
    n_roots = int(rng.integers(4, 6))
    for r_i in range(n_roots):
        ang = (r_i / n_roots) * math.tau + float(rng.uniform(-0.34, 0.34))
        rlen = float(rng.uniform(1.6, 2.5)) * scale
        rx, rz = math.cos(ang) * rlen, math.sin(ang) * rlen
        _place_trunk_seg(world, (ox + rx, oy - 2, oz + rz), (ox, oy + 2.4 * scale, oz), 0.50 * scale, 0.58 * scale, "minecraft:oak_wood")

    lean_ang = float(rng.uniform(0.0, math.tau))
    bend_x = math.cos(lean_ang) * float(rng.uniform(1.1, 2.2)) * scale
    bend_z = math.sin(lean_ang) * float(rng.uniform(1.1, 2.2)) * scale
    fork_y = oy + h * float(rng.uniform(0.40, 0.50))
    mid = (ox + bend_x * 0.58, fork_y, oz + bend_z * 0.58)
    crown = (ox + bend_x + float(rng.uniform(-0.7, 0.7)) * scale, oy + h * 0.80, oz + bend_z + float(rng.uniform(-0.7, 0.7)) * scale)
    _place_trunk_seg(world, (ox, oy - 1, oz), (ox + bend_x * 0.22, oy + (fork_y - oy) * 0.52, oz + bend_z * 0.22), 0.92 * scale, 0.72 * scale, "minecraft:oak_wood")
    _place_trunk_seg(world, (ox + bend_x * 0.22, oy + (fork_y - oy) * 0.52, oz + bend_z * 0.22), mid, 0.72 * scale, 0.58 * scale, "minecraft:oak_wood")
    _place_trunk_seg(world, mid, crown, 0.54 * scale, 0.28 * scale, "minecraft:oak_wood")

    leaves = (
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:oak_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:azalea_leaves[persistent=true]",
        "minecraft:flowering_azalea_leaves[persistent=true]",
    )
    n_limbs = int(rng.integers(3, 5))
    base_limb_ang = float(rng.uniform(0.0, math.tau))
    for i in range(n_limbs):
        ang = base_limb_ang + (i / n_limbs) * math.tau + float(rng.uniform(-0.36, 0.36))
        blen = float(rng.uniform(2.8, 4.4)) * scale
        bh = float(rng.uniform(2.0, 3.8)) * scale
        mid_b = (mid[0] + math.cos(ang) * blen * 0.54, mid[1] + bh * 0.58, mid[2] + math.sin(ang) * blen * 0.54)
        end = (mid[0] + math.cos(ang) * blen, mid[1] + bh, mid[2] + math.sin(ang) * blen)
        _place_trunk_seg(world, mid, mid_b, 0.42 * scale, 0.28 * scale, "minecraft:oak_wood")
        _place_trunk_seg(world, mid_b, end, 0.28 * scale, 0.14 * scale, "minecraft:oak_wood")

        # Secondary forked sub-twig for wide irregular silhouette
        if rng.random() < 0.78:
            sub_ang = ang + float(rng.choice([-1.0, 1.0])) * float(rng.uniform(0.45, 0.85))
            sub_len = float(rng.uniform(1.6, 2.6)) * scale
            sub_end = (mid_b[0] + math.cos(sub_ang) * sub_len, mid_b[1] + float(rng.uniform(1.0, 2.1)) * scale, mid_b[2] + math.sin(sub_ang) * sub_len)
            _place_trunk_seg(world, mid_b, sub_end, 0.20, 0.11, "minecraft:oak_wood")
            written += _place_leaf_cloud(
                world, sub_end[0], sub_end[1] + 0.55, sub_end[2],
                float(rng.uniform(2.1, 2.9)) * scale,
                float(rng.uniform(1.3, 1.9)) * scale,
                float(rng.uniform(2.1, 2.9)) * scale,
                leaves, rng, density=0.78, core_d=0.60,
            )

        # Wide flattened billowing pillow cluster (never a ball!)
        rx_c = float(rng.uniform(2.8, 3.9)) * scale
        rz_c = float(rng.uniform(2.3, 3.5)) * scale
        ry_c = float(rng.uniform(1.5, 2.2)) * scale
        written += _place_leaf_cloud(
            world, end[0], end[1] + 0.55, end[2],
            rx_c, ry_c, rz_c,
            leaves, rng, density=0.80, vine_mat="minecraft:oak_leaves[persistent=true]", core_d=0.64,
        )
        # Offset upper puff to break horizontal flatness
        off_ang = ang + float(rng.uniform(-0.7, 0.7))
        written += _place_leaf_cloud(
            world,
            end[0] + math.cos(off_ang) * 0.9 * scale,
            end[1] + 1.55 * scale,
            end[2] + math.sin(off_ang) * 0.9 * scale,
            rx_c * 0.68, ry_c * 0.78, rz_c * 0.68,
            leaves, rng, density=0.82, core_d=0.68,
        )

    # Irregular asymmetrical crown billow over top leader (offset slightly so zero lollipop symmetry)
    written += _place_leaf_cloud(
        world, crown[0], crown[1] + 0.6, crown[2],
        3.6 * scale, 2.0 * scale, 3.1 * scale,
        leaves, rng, density=0.82, core_d=0.66,
    )
    written += _place_leaf_cloud(
        world, crown[0] + float(rng.uniform(-1.1, 1.1)) * scale, crown[1] + 1.8 * scale, crown[2] + float(rng.uniform(-1.1, 1.1)) * scale,
        2.5 * scale, 1.6 * scale, 2.3 * scale,
        leaves, rng, density=0.85, core_d=0.72,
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
    accent_mat: str = "minecraft:yellow_terracotta",
    cloak_palette: Sequence[str] = ("minecraft:red_nether_bricks", "minecraft:red_terracotta", "minecraft:red_concrete"),
    add_foundation_skirt: bool = True,
    pose: str = "sword",
) -> int:
    """Colossal SDF-sculpted armored knight statue built inside OrientedBuilder (zero rotation holes at any yaw).

    Supports pose='sword' (crossed gauntlets on planted greatsword) and pose='shield' (kite tower shield + halberd).
    """
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin=origin, yaw_deg=yaw_deg)
    ox, oy, oz = origin
    cloak_ramp = tuple(cloak_palette) if cloak_palette else ("minecraft:red_nether_bricks", "minecraft:red_terracotta", "minecraft:red_concrete")

    # Carved layered stone pedestal with dark deepslate trim & corner buttresses
    pr = max(4, int(round(6 * scale)))
    ph = max(5, int(round(8 * scale)))
    for y in range(0, ph):
        if y == 0:
            r = pr + 1
        elif y in (1, ph - 1):
            r = pr
        else:
            r = pr - 1
        for z in range(-r, r + 1):
            for x in range(-r, r + 1):
                on_edge = abs(x) == r or abs(z) == r
                is_corner = abs(x) == r and abs(z) == r
                if y in (0, ph - 1) and on_edge:
                    mat = "minecraft:deepslate_bricks"
                elif y == ph - 1:
                    mat = "minecraft:polished_andesite"
                elif y == 1 and on_edge:
                    mat = "minecraft:cobbled_deepslate"
                elif is_corner:
                    mat = "minecraft:deepslate_bricks"
                elif on_edge and (abs(x) <= pr - 3 or abs(z) <= pr - 3) and 2 <= y <= ph - 2:
                    mat = "minecraft:tuff" if y % 2 == 0 else "minecraft:andesite"
                else:
                    mat = painter.stone_wall_block(ox + x, oy + y, oz + z, oy, oy + ph, damp=0.35)
                b.set(x, y, z, mat)
        if 1 <= y <= ph - 2:
            for cx, cz in ((-pr, -pr), (pr, -pr), (-pr, pr), (pr, pr)):
                b.set(cx, y, cz, "minecraft:deepslate_bricks" if y in (1, ph - 2) else "minecraft:cobbled_deepslate")

    # SDF armored figure above pedestal
    base_y = ph
    hx = int(round(12 * scale))
    hz = int(round(12 * scale))
    hy = int(round(38 * scale))

    cloak_coords: Dict[Tuple[int, int, int], float] = {}

    def _cloak_field(px: float, py: float, pz: float) -> Tuple[bool, float, float]:
        """Return (is_in_cloak, pleat_val, cloak_half_w) for a deeply pleated draped 3D cape."""
        if py > 23.6:
            return False, 0.0, 0.0
        drop_t = max(0.0, (23.6 - py) / 26.8)
        gather = 0.42 + 0.58 * min(1.0, drop_t * 1.15)
        cloak_half_w = 4.6 + drop_t * 2.4
        if abs(px) > cloak_half_w:
            return False, 0.0, cloak_half_w
        # Notched scalloped billowing hem curving gently upward at sides
        hem_y = -2.8 + 1.4 * ((abs(px) / max(1.0, cloak_half_w)) ** 1.35) + 0.85 * abs(math.sin(px * 0.82))
        if py < hem_y:
            return False, 0.0, cloak_half_w
        pleat = (
            math.sin(px * 1.18) * 1.35
            + math.sin(px * 2.35 + 0.4) * 0.38
            + math.cos(py * 0.34 + px * 0.35) * 0.28
        ) * gather
        # Sweeps smoothly backward clear of pedestal back wall at ly <= 0
        z_sweep = -2.8 - (drop_t ** 1.12) * 4.7
        cloak_z = z_sweep + pleat
        # Slightly fuller fabric along ridges, crisp depth in troughs
        half_thick = 0.92 + (0.20 if pleat > 0.3 else 0.0)
        in_c = abs(pz - cloak_z) <= half_thick
        return in_c, pleat, cloak_half_w

    for ly in range(-4, hy + 1):
        for lz in range(-hz, hz + 1):
            for lx in range(-hx, hx + 1):
                p = (lx / scale, ly / scale, lz / scale)
                in_cloak, pleat, _cloak_hw = _cloak_field(p[0], p[1], p[2])
                if ly < 0:
                    if in_cloak and p[2] < -pr - 0.1:
                        n_cl = blob_noise_3d_hash(ox + lx, oy + base_y + ly, oz + lz, scale=4.0, seed=71)
                        # Shade deep troughs darker and outer fold ridges brighter
                        shade = max(0.0, min(1.0, 0.35 + pleat * 0.28 + (p[1] + 3.0) / 28.0 * 0.28 + (n_cl - 0.5) * 0.24))
                        mat = painter.pick_gradient(cloak_ramp, shade, ox + lx, oy + base_y + ly, oz + lz, blob_scale=4.0)
                        b.set(lx, base_y + ly, lz, mat)
                        cloak_coords[(lx, base_y + ly, lz)] = pleat
                    continue

                # Clearly separated armored legs, knee-plates (poleyns), & flared boots
                d_boot_l = _capsule_sdf(*p, -2.7, 0.2, 0.0, -2.9, 0.85, 1.75, 1.75)
                d_boot_r = _capsule_sdf(*p, 2.7, 0.2, 0.0, 2.9, 0.85, 1.75, 1.75)
                d_leg_l = _capsule_sdf(*p, -2.65, 0.3, 0.0, -2.25, 11.4, 0.15, 1.78)
                d_leg_r = _capsule_sdf(*p, 2.65, 0.3, 0.0, 2.25, 11.4, -0.15, 1.78)
                d_knee_l = _capsule_sdf(*p, -2.45, 6.2, 1.45, -2.45, 6.9, 1.75, 1.18)
                d_knee_r = _capsule_sdf(*p, 2.45, 6.2, 1.45, 2.45, 6.9, 1.75, 1.18)
                # Narrower armored waist & belt tapering up to broad heroic cuirass
                d_waist = _capsule_sdf(*p, 0, 11.8, 0, 0, 15.2, 0, 3.05)
                d_chest = _capsule_sdf(*p, 0, 16.5, 0.15, 0, 22.8, 0.15, 4.05)
                d_chest_l = _capsule_sdf(*p, -1.6, 20.6, 0.25, -1.6, 22.2, 0.25, 3.25)
                d_chest_r = _capsule_sdf(*p, 1.6, 20.6, 0.25, 1.6, 22.2, 0.25, 3.25)
                # Layered curved shoulder pauldrons (upper dome + lower lame)
                d_pauld_l1 = _capsule_sdf(*p, -4.4, 23.0, 0.0, -6.5, 21.4, 0.35, 2.45)
                d_pauld_l2 = _capsule_sdf(*p, -5.2, 20.8, 0.25, -6.8, 19.6, 0.45, 2.15)
                d_pauld_r1 = _capsule_sdf(*p, 4.4, 23.0, 0.0, 6.5, 21.4, 0.35, 2.45)
                d_pauld_r2 = _capsule_sdf(*p, 5.2, 20.8, 0.25, 6.8, 19.6, 0.45, 2.15)
                # Gorget neck, rounded sallet/great-helm dome (NO pointy cone!), & low swept crest
                d_neck = _capsule_sdf(*p, 0, 24.4, 0.1, 0, 26.0, 0.2, 2.35)
                d_head = _capsule_sdf(*p, 0, 27.1, 0.35, 0, 28.4, 0.25, 2.85)
                d_sallet_tail = _capsule_sdf(*p, 0, 26.4, -1.35, 0, 25.4, -2.85, 1.55)
                d_crest = _capsule_sdf(*p, 0, 29.8, 0.85, 0, 30.8, -2.25, 0.82)

                if pose == "shield":
                    # Left arm bracing kite/heater shield on front-left flank; right arm gripping tall halberd
                    d_arm_l = _capsule_sdf(*p, -5.8, 20.0, 0.55, -4.2, 14.3, 4.1, 1.58)
                    d_arm_r = _capsule_sdf(*p, 5.8, 20.0, 0.55, 5.5, 16.5, 3.6, 1.55)
                else:
                    # Crossed arms gripping planted greatsword pommel
                    d_arm_l = _capsule_sdf(*p, -5.8, 20.0, 0.55, -1.5, 15.2, 4.3, 1.55)
                    d_arm_r = _capsule_sdf(*p, 5.8, 20.0, 0.55, 1.5, 15.2, 4.3, 1.55)

                # Keep legs crisp and separated using tighter blend between left and right limbs
                d_legs = min(_smin(d_boot_l, d_leg_l, 0.55), _smin(d_boot_r, d_leg_r, 0.55))
                d_legs = _smin(d_legs, min(d_knee_l, d_knee_r), 0.45)
                d_upper = d_waist
                for dd in (d_chest, d_chest_l, d_chest_r, d_pauld_l1, d_pauld_l2, d_pauld_r1, d_pauld_r2, d_arm_l, d_arm_r, d_neck, d_head, d_sallet_tail):
                    d_upper = _smin(d_upper, dd, 0.78)
                d_body = _smin(d_legs, d_upper, 0.65)
                d_body = _smin(d_body, d_crest, 0.55)

                # Weapons by pose
                in_blade = in_guard = in_grip = in_pommel = False
                in_shield_rim = in_shield_field = in_shield_emblem = False
                in_shaft = in_halberd_head = False
                if pose == "shield":
                    sx_rel = p[0] + 4.0
                    sy_rel = p[1] - 12.8
                    t_top = max(0.0, min(1.0, (sy_rel + 6.5) / 11.5))
                    shield_hw = 1.0 + 2.9 * (t_top ** 0.62)
                    shield_z = 4.6 + math.cos(sx_rel * 0.38) * 0.8
                    if -6.5 <= sy_rel <= 5.0 and abs(sx_rel) <= shield_hw and abs(p[2] - shield_z) <= 0.72:
                        is_rim = (abs(sx_rel) >= shield_hw - 0.85) or (sy_rel <= -5.4) or (sy_rel >= 4.1)
                        is_emblem = (abs(sx_rel) <= 0.65 and -3.6 <= sy_rel <= 3.0) or (abs(sy_rel - 0.8) <= 0.65 and abs(sx_rel) <= 2.1)
                        if is_rim:
                            in_shield_rim = True
                        elif is_emblem:
                            in_shield_emblem = True
                        else:
                            in_shield_field = True
                    if 0.0 <= p[1] <= 34.5 and abs(p[0] - 5.6) <= 0.55 and abs(p[2] - 3.6) <= 0.55:
                        in_shaft = True
                    if (26.5 <= p[1] <= 34.8 and abs(p[0] - 5.6) <= 0.65 and abs(p[2] - 3.6) <= 0.65) or (26.2 <= p[1] <= 31.2 and 5.6 <= p[0] <= 8.2 and abs(p[2] - 3.6) <= 0.45):
                        in_halberd_head = True
                else:
                    in_blade = (0.0 <= p[1] <= 14.2) and (abs(p[0]) <= 0.9) and (abs(p[2] - 4.4) <= 0.65)
                    in_guard = (14.2 <= p[1] <= 15.5) and (abs(p[0]) <= 3.5) and (abs(p[2] - 4.4) <= 0.85)
                    in_grip = (15.5 <= p[1] <= 17.6) and (abs(p[0]) <= 0.75) and (abs(p[2] - 4.4) <= 0.7)
                    in_pommel = (p[0] ** 2 + (p[1] - 18.2) ** 2 + (p[2] - 4.4) ** 2) <= 1.15 ** 2

                # Chest cross emblem, belt, & tabard trim
                on_chest_front = (p[2] > 2.8) and (15.8 <= p[1] <= 22.8)
                is_cross = on_chest_front and ((abs(p[0]) <= 0.7 and 16.5 <= p[1] <= 22.2) or (abs(p[1] - 19.6) <= 0.7 and abs(p[0]) <= 2.3))
                is_belt = (12.4 <= p[1] <= 14.1) and (d_waist <= 0.2)
                is_buckle = is_belt and (p[2] > 2.1) and (abs(p[0]) <= 1.05)
                is_tabard = (p[2] > 1.3) and (4.8 <= p[1] <= 12.2) and (abs(p[0]) <= 1.55)
                is_boot_trim = (p[1] <= 1.65) and (p[2] > 0.6) and (d_boot_l <= 0.35 or d_boot_r <= 0.35)
                is_pauld_trim = (d_pauld_l1 <= 0.35 or d_pauld_r1 <= 0.35) and (abs(p[1] - 22.8) <= 0.62 or abs(p[1] - 20.9) <= 0.45)
                is_pauld_lower_trim = (d_pauld_l2 <= 0.35 or d_pauld_r2 <= 0.35) and (abs(p[1] - 19.5) <= 0.55)
                is_knee_trim = (d_knee_l <= 0.25 or d_knee_r <= 0.25) and (p[2] > 1.9) and (abs(p[1] - 6.6) <= 0.52)

                # True recessed T-visor cavity carved cleanly into front of helm
                in_visor_t = (
                    (p[2] > 1.2)
                    and ((abs(p[0]) <= 1.85 and 27.1 <= p[1] <= 28.1) or (abs(p[0]) <= 0.65 and 25.7 <= p[1] <= 27.8))
                )
                in_visor_carve = in_visor_t and (p[2] > 2.55)

                if d_body <= 0.0 and not in_visor_carve:
                    if in_visor_t:
                        mat = "minecraft:deepslate_tiles"
                    elif d_crest <= 0.18 and p[1] >= 29.4:
                        mat = painter.pick_gradient(cloak_ramp, max(0.0, (p[1] - 29.0) / 3.5), ox + lx, oy + base_y + ly, oz + lz, blob_scale=3.2)
                    elif is_buckle or is_pauld_trim or is_pauld_lower_trim or is_knee_trim or is_cross:
                        mat = accent_mat
                    elif is_belt or is_boot_trim or (24.4 <= p[1] <= 25.4 and d_neck <= 0.35):
                        mat = "minecraft:deepslate_tiles"
                    elif is_tabard:
                        mat = painter.pick_gradient(cloak_ramp, p[1] / 12.5, ox + lx, oy + base_y + ly, oz + lz, blob_scale=3.2)
                    else:
                        mat = painter.pick_gradient(("minecraft:tuff", "minecraft:stone", "minecraft:andesite", "minecraft:polished_andesite"), p[1] / 30.0, ox + lx, oy + base_y + ly, oz + lz, blob_scale=4.0)
                    b.set(lx, base_y + ly, lz, mat)
                elif in_shield_rim:
                    b.set(lx, base_y + ly, lz, "minecraft:deepslate_bricks")
                elif in_shield_emblem:
                    b.set(lx, base_y + ly, lz, accent_mat)
                elif in_shield_field:
                    b.set(lx, base_y + ly, lz, painter.pick_gradient(("minecraft:stone", "minecraft:andesite", "minecraft:polished_andesite"), (p[1] - 6.0) / 14.0, ox + lx, oy + base_y + ly, oz + lz, blob_scale=3.5))
                elif in_halberd_head:
                    b.set(lx, base_y + ly, lz, "minecraft:iron_block" if p[1] > 29.5 else "minecraft:quartz_block")
                elif in_shaft:
                    b.set(lx, base_y + ly, lz, "minecraft:deepslate_bricks" if int(round(p[1])) % 4 == 0 else "minecraft:dark_oak_planks")
                elif in_pommel or in_guard:
                    b.set(lx, base_y + ly, lz, accent_mat)
                elif in_grip:
                    b.set(lx, base_y + ly, lz, "minecraft:deepslate_tiles")
                elif in_blade:
                    b.set(lx, base_y + ly, lz, "minecraft:iron_block" if abs(p[0]) <= 0.45 else "minecraft:quartz_block")
                elif in_cloak:
                    n_cl = blob_noise_3d_hash(ox + lx, oy + base_y + ly, oz + lz, scale=4.0, seed=71)
                    shade = max(0.0, min(1.0, 0.35 + pleat * 0.28 + p[1] / 26.0 * 0.28 + (n_cl - 0.5) * 0.24))
                    mat = painter.pick_gradient(cloak_ramp, shade, ox + lx, oy + base_y + ly, oz + lz, blob_scale=4.0)
                    b.set(lx, base_y + ly, lz, mat)
                    cloak_coords[(lx, base_y + ly, lz)] = pleat

    # Non-full relief trim pass along outer cloak ridges, shoulder drapes, and hem edges
    # Uses red_nether_brick_stairs / red_nether_brick_slab / red_nether_brick_wall
    cloak_set = set(cloak_coords.keys())
    trim_additions: Dict[Tuple[int, int, int], str] = {}
    for (lx, wy_l, lz), pleat in cloak_coords.items():
        # 1. Shoulder / upper slope bevel slabs & stairs facing back into cape (+z = south)
        if (lx, wy_l + 1, lz) not in cloak_set and (lx, wy_l + 1, lz) not in b.voxels:
            if wy_l >= base_y + int(round(14 * scale)):
                trim_additions[(lx, wy_l + 1, lz)] = "minecraft:red_nether_brick_stairs[facing=south,half=bottom]"
            elif (lx + lz) % 2 == 0:
                trim_additions[(lx, wy_l + 1, lz)] = "minecraft:red_nether_brick_slab[type=bottom]"

        # 2. Scalloped hanging hem trim (upside-down stairs / slabs / wall tassels)
        if (lx, wy_l - 1, lz) not in cloak_set and (lx, wy_l - 1, lz) not in b.voxels and wy_l <= base_y + int(round(3 * scale)):
            if abs(pleat) > 0.65:
                trim_additions[(lx, wy_l - 1, lz)] = "minecraft:red_nether_brick_wall"
            elif (lx % 2) == 0:
                trim_additions[(lx, wy_l - 1, lz)] = "minecraft:red_nether_brick_stairs[facing=south,half=top]"
            else:
                trim_additions[(lx, wy_l - 1, lz)] = "minecraft:red_nether_brick_slab[type=top]"

        # 3. Outer side hem relief ribs framing cape silhouette
        if (lx - 1, wy_l, lz) not in cloak_set and (lx - 1, wy_l, lz) not in b.voxels and (lx + 1, wy_l, lz) in cloak_set:
            if (wy_l % 2) == 0:
                trim_additions[(lx - 1, wy_l, lz)] = "minecraft:red_nether_brick_wall"
            else:
                trim_additions[(lx - 1, wy_l, lz)] = "minecraft:red_nether_brick_stairs[facing=east,half=bottom]"
        elif (lx + 1, wy_l, lz) not in cloak_set and (lx + 1, wy_l, lz) not in b.voxels and (lx - 1, wy_l, lz) in cloak_set:
            if (wy_l % 2) == 0:
                trim_additions[(lx + 1, wy_l, lz)] = "minecraft:red_nether_brick_wall"
            else:
                trim_additions[(lx + 1, wy_l, lz)] = "minecraft:red_nether_brick_stairs[facing=west,half=bottom]"

        # 4. Rear-most fold ridge ribs so cape reads clearly as sculpted undulating fabric from behind
        if pleat > 0.72 and (lx, wy_l, lz - 1) not in cloak_set and (lx, wy_l, lz - 1) not in b.voxels:
            if (wy_l % 3) == 0:
                trim_additions[(lx, wy_l, lz - 1)] = "minecraft:red_nether_brick_wall"
            elif (wy_l % 3) == 1:
                trim_additions[(lx, wy_l, lz - 1)] = "minecraft:red_nether_brick_stairs[facing=south,half=top]"

    for coord, st in trim_additions.items():
        if coord not in b.voxels:
            b.set(coord[0], coord[1], coord[2], st)

    return b.commit(world, add_foundation_skirt=add_foundation_skirt, painter=painter)


def build_waterfall_cascade(
    world: SparseWorld,
    top_pos: Tuple[int, int, int],
    bottom_y: int,
    dir_xz: Tuple[float, float] = (0.0, 1.0),
    width: int = 3,
    seed: int = 7,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Organic curved rocky amphitheater waterfall split around a mossy boulder outcrop into 2 asymmetrical tiers."""
    painter = painter or MaterialPainter()
    tx, ty, tz = top_pos
    width = max(2, int(width))
    drop = ty - bottom_y
    if drop < 3:
        drop = 3
        bottom_y = ty - 3

    dx_d, dz_d = float(dir_xz[0]), float(dir_xz[1])
    norm = math.hypot(dx_d, dz_d)
    if norm < 1e-6:
        fx, fz = 0.0, 1.0
    else:
        fx, fz = dx_d / norm, dz_d / norm
    rx, rz = -fz, fx

    rng = np.random.default_rng(seed)
    half_w = width / 2.0
    frame_half_wi = int(math.ceil(half_w + max(4.2, width * 0.95)))
    written = 0

    # Asymmetrical split parameters: mid-cliff bounce ledge + off-center boulder outcrop
    mid_y = bottom_y + max(2, int(round(drop * float(rng.uniform(0.42, 0.56)))))
    flip = -1.0 if float(rng.random()) < 0.5 else 1.0
    outcrop_lat = flip * float(rng.uniform(0.15, 0.45))
    outcrop_r = max(1.15, min(2.2, width * 0.38))

    # Forward stepped profile of the amphitheater cliff
    def _fwd_offset(y: int) -> float:
        frac = (ty - y) / float(max(1, drop))
        if y >= mid_y:
            return (ty - y) / float(max(1, ty - mid_y)) * 1.15
        return 2.0 + (mid_y - y) / float(max(1, mid_y - bottom_y)) * 1.65 + frac * 0.35

    # Upper lip meander & asymmetric left/right lower split stream bounds
    lip_shift = flip * float(rng.uniform(-0.35, 0.25))
    left_center = outcrop_lat - max(1.35, half_w * 0.72 + outcrop_r * 0.55)
    left_hw = max(0.85, half_w * (0.58 if flip > 0 else 0.46))
    right_center = outcrop_lat + max(1.35, half_w * 0.72 + outcrop_r * 0.55)
    right_hw = max(0.85, half_w * (0.46 if flip > 0 else 0.58))

    def _in_upper_stream(lat: float, y: int) -> bool:
        t_u = (ty - y) / float(max(1, ty - mid_y))
        sway = math.sin(t_u * math.pi * 0.9) * lip_shift
        return abs(lat - sway) <= (half_w * (0.95 + 0.15 * t_u))

    def _in_lower_stream(lat: float, y: int) -> Tuple[bool, int]:
        t_l = (mid_y - y) / float(max(1, mid_y - bottom_y))
        sway_l = -0.35 * t_l
        sway_r = 0.42 * t_l
        if abs(lat - (left_center + sway_l)) <= (left_hw + 0.15 * t_l):
            return True, -1
        if abs(lat - (right_center + sway_r)) <= (right_hw + 0.15 * t_l):
            return True, 1
        return False, 0

    def _amph_curve(lat: float) -> float:
        excess = max(0.0, abs(lat) - (half_w + 1.1))
        return min(5.5, (excess ** 1.32) * 0.58)

    # 1. Carve wide open-air curved amphitheater alcove so terrain NEVER buries the cascade
    for y in range(bottom_y + 1, ty + 5):
        fwd = _fwd_offset(min(y, ty))
        for lat in range(-frame_half_wi, frame_half_wi + 1):
            curve = _amph_curve(lat)
            start_front = max(0.0, fwd + curve * 0.35 - 0.5) if abs(lat) > half_w + 1.2 else fwd - 0.2
            for front_step in range(0, 12):
                fpos = start_front + front_step
                ax = int(round(tx + fx * fpos + rx * lat))
                az = int(round(tz + fz * fpos + rz * lat))
                world.set(ax, y, az, AIR)

    # 2. Curved mossy amphitheater cliff walls, protruding overhangs, backing stone & ledges
    for y in range(bottom_y - 1, ty + 3):
        fwd = _fwd_offset(min(max(y, bottom_y), ty))
        wet_t = max(0.0, min(1.0, (y - bottom_y) / float(max(1, drop))))
        for lat in range(-frame_half_wi, frame_half_wi + 1):
            wx_base = int(round(tx + rx * lat))
            wz_base = int(round(tz + rz * lat))
            n_cliff = blob_noise_3d_hash(wx_base, y, wz_base, scale=3.4, seed=seed)
            n_over = blob_noise_3d_hash(wx_base, y + 7, wz_base, scale=5.0, seed=seed + 29)
            curve = _amph_curve(lat)
            in_stream_zone = (abs(lat) <= half_w + 1.4 if y >= mid_y else (left_center - left_hw - 0.9 <= lat <= right_center + right_hw + 0.9))

            # Backing rock wall behind stream + curving jagged framing shoulders on flanks
            if in_stream_zone and y <= ty:
                for back_step in (1, 2, 3):
                    bf = fwd - back_step
                    bx = int(round(tx + fx * bf + rx * lat))
                    bz = int(round(tz + fz * bf + rz * lat))
                    mat = painter.pick_gradient(
                        ("minecraft:deepslate", "minecraft:cobbled_deepslate", "minecraft:mossy_cobblestone", "minecraft:andesite", "minecraft:stone"),
                        wet_t * 0.72 + n_cliff * 0.28, bx, y, bz, blob_scale=3.8,
                    )
                    world.set(bx, y, bz, mat)
                    written += 1
            elif abs(lat) > half_w + 0.6:
                edge_d = abs(lat) - (half_w + 0.6)
                # Natural stepped crag taper + overhanging mossy upper flank ledges
                overhang = (0.95 if (wet_t > 0.52 and n_over > 0.52) else 0.0)
                if edge_d <= (3.8 + (1.0 - wet_t) * 2.1 + n_cliff * 1.4):
                    wall_front = fwd + curve + (n_cliff - 0.35) * 1.65 + overhang
                    for d_back in (0, 1, 2):
                        bf = wall_front - d_back
                        bx = int(round(tx + fx * bf + rx * lat))
                        bz = int(round(tz + fz * bf + rz * lat))
                        if y >= ty + 1 and d_back == 0 and n_over > 0.44:
                            mat = "minecraft:moss_block" if n_cliff > 0.46 else "minecraft:grass_block"
                        else:
                            mat = painter.pick_gradient(
                                ("minecraft:deepslate", "minecraft:cobbled_deepslate", "minecraft:mossy_cobblestone", "minecraft:tuff", "minecraft:andesite", "minecraft:stone"),
                                wet_t * 0.78 + n_cliff * 0.22, bx, y, bz, blob_scale=3.6,
                            )
                        world.set(bx, y, bz, mat)
                        written += 1

    # 3. Sculpt mid-cliff bounce shelf + protruding wet mossy boulder outcrop splitting the stream!
    out_fx = _fwd_offset(mid_y) + 0.7
    out_cx = tx + fx * out_fx + rx * outcrop_lat
    out_cz = tz + fz * out_fx + rz * outcrop_lat
    b_rad_i = int(math.ceil(outcrop_r + 1.0))
    for dy in range(-2, 3):
        by = mid_y + dy
        for dz in range(-b_rad_i, b_rad_i + 1):
            for dx in range(-b_rad_i, b_rad_i + 1):
                wx = int(round(out_cx)) + dx
                wz = int(round(out_cz)) + dz
                d = math.sqrt((wx - out_cx) ** 2 + (dy * 1.12) ** 2 + (wz - out_cz) ** 2)
                n_b = blob_noise_3d_hash(wx, by, wz, scale=2.6, seed=seed + 53)
                if d <= outcrop_r + (n_b - 0.5) * 0.55:
                    if dy >= 1 and n_b > 0.52:
                        mat = "minecraft:moss_block"
                    else:
                        mat = painter.pick_gradient(
                            ("minecraft:cobbled_deepslate", "minecraft:mossy_cobblestone", "minecraft:andesite"),
                            (dy + 2) / 4.0, wx, by, wz, blob_scale=3.0,
                        )
                    world.set(wx, by, wz, mat)
                    written += 1
    # Solid rock pedestal anchoring the mid-cliff outcrop directly down to bottom_y - 1
    for py in range(bottom_y - 1, mid_y):
        for lat_o in range(-1, 2):
            bx = int(round(tx + fx * (_fwd_offset(mid_y) - 0.1) + rx * (outcrop_lat + lat_o * 0.7)))
            bz = int(round(tz + fz * (_fwd_offset(mid_y) - 0.1) + rz * (outcrop_lat + lat_o * 0.7)))
            world.set(bx, py, bz, "minecraft:mossy_cobblestone" if py % 2 == 0 else "minecraft:cobbled_deepslate")
            written += 1
    # Horizontal wet mossy bounce ledge spanning behind the outcrop
    for lat in range(-int(math.ceil(abs(left_center) + left_hw + 1)), int(math.ceil(abs(right_center) + right_hw + 2))):
        for d_step in (0, 1):
            bx = int(round(tx + fx * (_fwd_offset(mid_y) + d_step - 0.4) + rx * lat))
            bz = int(round(tz + fz * (_fwd_offset(mid_y) + d_step - 0.4) + rz * lat))
            world.set(bx, mid_y - 1, bz, "minecraft:mossy_cobblestone" if (lat + d_step) % 2 == 0 else "minecraft:cobbled_deepslate")
            written += 1

    # 4. Place upper stream, mid-cliff split pool, and 2 asymmetrical lower cascade streams
    foam_anchors: List[Tuple[int, int, int]] = []
    # Upper lip upstream channel
    for lat in range(-int(math.ceil(half_w)) - 1, int(math.ceil(half_w)) + 2):
        if abs(lat) <= half_w + 0.15:
            ux = int(round(tx - fx + rx * lat))
            uz = int(round(tz - fz + rz * lat))
            world.set(ux, ty, uz, "minecraft:water[level=0]")
            world.set(ux, ty - 1, uz, "minecraft:cobblestone")
            ux2 = int(round(tx - fx * 2.0 + rx * lat))
            uz2 = int(round(tz - fz * 2.0 + rz * lat))
            world.set(ux2, ty, uz2, "minecraft:water[level=0]")
            world.set(ux2, ty - 1, uz2, "minecraft:andesite")
            written += 4

    for y in range(mid_y, ty + 1):
        fwd = _fwd_offset(y)
        for lat_i in range(-int(math.ceil(half_w + 2)) * 2, int(math.ceil(half_w + 2)) * 2 + 1):
            lat = lat_i * 0.5
            if not _in_upper_stream(lat, y):
                continue
            wx = int(round(tx + fx * fwd + rx * lat))
            wz = int(round(tz + fz * fwd + rz * lat))
            world.set(wx, y, wz, "minecraft:water[level=0]")
            written += 1
            if abs(lat) <= half_w * 0.72:
                wx2 = int(round(tx + fx * (fwd + 0.9) + rx * lat))
                wz2 = int(round(tz + fz * (fwd + 0.9) + rz * lat))
                world.set(wx2, y, wz2, "minecraft:water[level=0]")
                written += 1
            if y == mid_y:
                foam_anchors.append((wx, mid_y, wz))

    # Split lower streams wrapping around left & right flanks of outcrop
    for y in range(bottom_y, mid_y + 1):
        fwd = _fwd_offset(y)
        for lat_i in range(-frame_half_wi * 2, frame_half_wi * 2 + 1):
            lat = lat_i * 0.5
            in_low, side = _in_lower_stream(lat, y)
            if not in_low:
                continue
            # Slight asymmetrical forward offset between left and right streams
            side_fwd = fwd + (0.45 if side == -1 else 0.0)
            wx = int(round(tx + fx * side_fwd + rx * lat))
            wz = int(round(tz + fz * side_fwd + rz * lat))
            world.set(wx, y, wz, "minecraft:water[level=0]")
            written += 1
            wx2 = int(round(tx + fx * (side_fwd + 0.9) + rx * lat))
            wz2 = int(round(tz + fz * (side_fwd + 0.9) + rz * lat))
            world.set(wx2, y, wz2, "minecraft:water[level=0]")
            written += 1
            if y == bottom_y:
                foam_anchors.append((wx, bottom_y, wz))
            if y == mid_y:
                # Connect upper spill sideways around boulder outcrop into lower streams
                world.set(int(round(tx + fx * (fwd - 0.3) + rx * lat)), mid_y, int(round(tz + fz * (fwd - 0.3) + rz * lat)), "minecraft:water[level=0]")

    # 5. Deep irregular rocky plunge pool (with solid stone under EVERY bed block!)
    pool_fwd = _fwd_offset(bottom_y) + max(2.8, width * 0.95)
    pcx = tx + fx * pool_fwd + rx * (0.25 * -flip)
    pcz = tz + fz * pool_fwd + rz * (0.25 * -flip)
    pr_lat = max(4.2, width * 1.65)
    pr_fwd = max(3.8, width * 1.45)
    search_r = int(math.ceil(max(pr_lat, pr_fwd))) + 4
    pool_water_set = set()
    shore_candidates = []

    for dz in range(-search_r, search_r + 1):
        for dx in range(-search_r, search_r + 1):
            wx = int(round(pcx)) + dx
            wz = int(round(pcz)) + dz
            rel_x = wx - pcx
            rel_z = wz - pcz
            d_lat = (rel_x * rx + rel_z * rz) / pr_lat
            d_fwd = (rel_x * fx + rel_z * fz) / pr_fwd
            wob = (blob_noise_3d_hash(wx, bottom_y, wz, scale=3.4, seed=seed + 17) - 0.5) * 0.36
            d = math.hypot(d_lat, d_fwd) + wob
            if d <= 1.0:
                p_depth = max(1, int(round((1.0 - max(0.0, d)) * 3.4 + 0.8)))
                bed_y = bottom_y - p_depth
                bed_mat = painter.pick_gradient(
                    ("minecraft:prismarine", "minecraft:mossy_cobblestone", "minecraft:cobblestone", "minecraft:gravel"),
                    min(1.0, max(0.0, d)), wx, bed_y, wz, blob_scale=3.5,
                )
                world.set(wx, bed_y, wz, bed_mat)
                # Always guarantee solid stone directly below every bed block (zero gravity lint!)
                world.set(wx, bed_y - 1, wz, "minecraft:stone")
                for wy in range(bed_y + 1, bottom_y + 1):
                    world.set(wx, wy, wz, "minecraft:water[level=0]")
                pool_water_set.add((wx, wz))
                # Clear air over splash pool (protect cliff & outcrop behind)
                rel_f = rel_x * fx + rel_z * fz
                if rel_f > -pr_fwd * 0.42:
                    for cy in range(bottom_y + 1, bottom_y + 5):
                        if not world.get(wx, cy, wz).startswith("minecraft:water"):
                            world.set(wx, cy, wz, AIR)
                written += p_depth + 2
            elif d <= 1.42 and (rel_x * fx + rel_z * fz) <= pr_fwd * 0.25:
                bank_mat = "minecraft:mossy_cobblestone" if d < 1.18 else ("minecraft:moss_block" if float(rng.random()) < 0.52 else "minecraft:andesite")
                world.set(wx, bottom_y, wz, bank_mat)
                world.set(wx, bottom_y - 1, wz, "minecraft:stone")
                shore_candidates.append((wx, wz, bank_mat))
                written += 2

    # Flanking mossy pool boulders grounding banks naturally
    for side_s in (-1.0, 1.0):
        b_lat = side_s * (pr_lat * float(rng.uniform(0.88, 1.05)))
        b_fwd = pool_fwd - pr_fwd * float(rng.uniform(0.18, 0.52))
        place_boulder(
            world,
            (int(round(tx + fx * b_fwd + rx * b_lat)), bottom_y, int(round(tz + fz * b_fwd + rz * b_lat))),
            radius=float(rng.uniform(1.6, 2.5)),
            seed=seed + int((side_s + 2) * 31),
            painter=painter,
        )

    # 6. Rich foaming splash mist around BOTH mid-cliff bounce ledge AND plunge pool impacts
    mist_placed = set()
    for ax, ay, az in foam_anchors:
        for fwd_step in (1.0, 2.0, 3.0):
            fx_i = int(round(ax + fx * fwd_step))
            fz_i = int(round(az + fz * fwd_step))
            if (fx_i, ay, fz_i) in mist_placed:
                continue
            cur = world.get(fx_i, ay, fz_i)
            above = world.get(fx_i, ay + 1, fz_i)
            if (cur == "minecraft:water[level=0]" or world.registry.is_solid(cur)) and above == AIR:
                r_foam = float(rng.random())
                if r_foam < 0.34:
                    world.set(fx_i, ay + 1, fz_i, "minecraft:white_stained_glass")
                    mist_placed.add((fx_i, ay, fz_i))
                    written += 1
                elif r_foam < 0.60:
                    world.set(fx_i, ay + 1, fz_i, "minecraft:light_blue_stained_glass")
                    mist_placed.add((fx_i, ay, fz_i))
                    written += 1
                elif r_foam < 0.82:
                    world.set(fx_i, ay + 1, fz_i, "minecraft:white_stained_glass_pane")
                    mist_placed.add((fx_i, ay, fz_i))
                    written += 1
                # Wispy cobweb / glass pane mist strictly anchored on solid/glass block below
                if (fx_i, ay, fz_i) in mist_placed and world.registry.is_solid(world.get(fx_i, ay + 1, fz_i)) and world.get(fx_i, ay + 2, fz_i) == AIR:
                    r_up = float(rng.random())
                    if r_up < 0.28:
                        world.set(fx_i, ay + 2, fz_i, "minecraft:cobweb")
                        written += 1
                    elif r_up < 0.58:
                        world.set(fx_i, ay + 2, fz_i, "minecraft:white_stained_glass_pane")
                        written += 1
    # Extra grounded foam collar directly on plunge pool surface around both impact zones
    for wx, wz in pool_water_set:
        imp_d = min(
            math.hypot(wx - (tx + fx * _fwd_offset(bottom_y) + rx * left_center), wz - (tz + fz * _fwd_offset(bottom_y) + rz * left_center)),
            math.hypot(wx - (tx + fx * _fwd_offset(bottom_y) + rx * right_center), wz - (tz + fz * _fwd_offset(bottom_y) + rz * right_center)),
        )
        if imp_d <= max(2.8, width * 0.85) and world.get(wx, bottom_y + 1, wz) == AIR:
            r_p = float(rng.random())
            if r_p < 0.26:
                world.set(wx, bottom_y + 1, wz, "minecraft:white_stained_glass")
                written += 1
            elif r_p < 0.44:
                world.set(wx, bottom_y + 1, wz, "minecraft:light_blue_stained_glass")
                written += 1
            elif r_p < 0.56:
                world.set(wx, bottom_y + 1, wz, "minecraft:white_stained_glass_pane")
                written += 1
            if world.registry.is_solid(world.get(wx, bottom_y + 1, wz)) and world.get(wx, bottom_y + 2, wz) == AIR and float(rng.random()) < 0.22:
                world.set(wx, bottom_y + 2, wz, "minecraft:cobweb")
                written += 1

    # 7. Grounded shoreline flora & calm-water lily pads (strict support checks!)
    for wx, wz, bank_mat in shore_candidates:
        if world.get(wx, bottom_y + 1, wz) != AIR or not world.registry.is_solid(world.get(wx, bottom_y, wz)):
            continue
        roll = float(rng.random())
        if bank_mat in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:dirt"):
            if roll < 0.28:
                world.set(wx, bottom_y + 1, wz, "minecraft:fern")
                written += 1
            elif roll < 0.48:
                world.set(wx, bottom_y + 1, wz, "minecraft:moss_carpet")
                written += 1
        elif roll < 0.24:
            world.set(wx, bottom_y + 1, wz, "minecraft:moss_carpet")
            written += 1

    # Extra slab softening along upper flanking rock shelves
    for y in range(bottom_y + 1, ty + 3):
        for lat in range(-frame_half_wi, frame_half_wi + 1):
            if abs(lat) <= half_w + 1.4:
                continue
            fwd = _fwd_offset(min(y, ty)) + _amph_curve(lat)
            sx = int(round(tx + fx * fwd + rx * lat))
            sz = int(round(tz + fz * fwd + rz * lat))
            if world.registry.is_solid(world.get(sx, y, sz)) and world.get(sx, y + 1, sz) == AIR and float(rng.random()) < 0.22:
                world.set(sx, y + 1, sz, "minecraft:moss_carpet" if float(rng.random()) < 0.45 else "minecraft:mossy_cobblestone_slab[type=bottom]")
                written += 1

    impact_l_x = tx + fx * _fwd_offset(bottom_y) + rx * left_center
    impact_l_z = tz + fz * _fwd_offset(bottom_y) + rz * left_center
    impact_r_x = tx + fx * _fwd_offset(bottom_y) + rx * right_center
    impact_r_z = tz + fz * _fwd_offset(bottom_y) + rz * right_center
    for wx, wz in pool_water_set:
        if min(math.hypot(wx - impact_l_x, wz - impact_l_z), math.hypot(wx - impact_r_x, wz - impact_r_z)) < max(2.2, width * 0.72):
            continue
        if world.get(wx, bottom_y, wz) == "minecraft:water[level=0]" and world.get(wx, bottom_y + 1, wz) == AIR:
            if float(rng.random()) < 0.06:
                world.set(wx, bottom_y + 1, wz, "minecraft:lily_pad")
                written += 1

    return written


def build_rock_crag(
    world: SparseWorld,
    pos: Tuple[int, int, int],
    radius: float = 5.0,
    height: int = 10,
    seed: int = 7,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Sculpted volumetric sheer rocky outcrop/crag with diagonal strata, slight overhang, talus scree, and moss cap.

    Breaks up 1-block horizontal contour rings with vertical geological silhouette and solid interior core.
    """
    painter = painter or MaterialPainter()
    rng = np.random.default_rng(seed)
    ox, oy, oz = pos
    radius = max(2.2, float(radius))
    height = max(4, int(height))

    lean_ang = float(rng.uniform(0.0, math.tau))
    dir_x, dir_z = math.cos(lean_ang), math.sin(lean_ang)
    lat_x, lat_z = -dir_z, dir_x

    # Multi-lobe crag definition: primary towering crag + 1-2 lower shoulder ribs
    lobes = [
        (0.0, 0.0, radius, float(height), 1.0),
        (lat_x * radius * 0.52 + dir_x * -0.4, lat_z * radius * 0.52 + dir_z * -0.4, radius * 0.68, height * float(rng.uniform(0.58, 0.78)), 0.5),
    ]
    if radius >= 4.0:
        lobes.append((
            -lat_x * radius * 0.48 - dir_x * radius * 0.25,
            -lat_z * radius * 0.48 - dir_z * radius * 0.25,
            radius * 0.62,
            height * float(rng.uniform(0.45, 0.68)),
            0.35,
        ))

    strata_ramp = (
        "minecraft:deepslate",
        "minecraft:tuff",
        "minecraft:andesite",
        "minecraft:cobblestone",
        "minecraft:mossy_cobblestone",
        "minecraft:stone",
    )

    max_r = int(math.ceil(radius * 1.65 + 2.5))
    solid_set = set()
    top_y_map: Dict[Tuple[int, int], int] = {}
    written = 0

    for y in range(oy - 3, oy + height + 2):
        h_frac = max(0.0, min(1.0, (y - oy) / float(max(1, height))))
        # Subtle sheer overhang near upper 35%-75% leaning along dir_x, dir_z
        overhang = (math.sin(h_frac * math.pi * 0.92) * min(2.2, radius * 0.34)) if y >= oy else 0.0
        for dz in range(-max_r, max_r + 1):
            for dx in range(-max_r, max_r + 1):
                wx, wz = ox + dx, oz + dz
                inside = False
                best_d = 99.0
                for lx_off, lz_off, l_rad, l_h, oh_mul in lobes:
                    if y > oy + l_h + 1:
                        continue
                    lf = max(0.0, min(1.0, (y - oy) / max(1.0, l_h)))
                    cx = ox + lx_off + dir_x * overhang * oh_mul
                    cz = oz + lz_off + dir_z * overhang * oh_mul
                    # Steep sheer profile on overhang side, gentler buttress on lee side
                    proj = (wx - cx) * dir_x + (wz - cz) * dir_z
                    sheer_factor = 1.0 - (0.34 if proj > 0 else 0.14) * lf
                    taper = max(0.28, (1.0 - (lf ** 1.48) * 0.72) * sheer_factor)
                    if y < oy:
                        taper = max(taper, 1.0 + (oy - y) * 0.12)
                    n = blob_noise_3d_hash(wx, y, wz, scale=3.6, seed=seed)
                    # Guarantee solid central core column inside every lobe
                    dist = math.hypot(wx - cx, wz - cz)
                    eff_r = l_rad * taper + (n - 0.48) * min(1.6, l_rad * 0.32)
                    if dist <= max(1.0, eff_r * 0.65) or dist <= eff_r:
                        inside = True
                        best_d = min(best_d, dist / max(0.5, eff_r))
                if not inside:
                    continue
                # Diagonal stratified rock bedding planes
                n_s = blob_noise_3d_hash(wx, y, wz, scale=5.0, seed=seed + 19)
                strata = (
                    (y - oy) * 0.38
                    + (wx - ox) * dir_x * 0.26
                    + (wz - oz) * dir_z * 0.26
                    + (n_s - 0.5) * 1.45
                )
                strata_t = (math.sin(strata) * 0.5 + 0.5) * 0.72 + h_frac * 0.28
                mat = painter.pick_gradient(strata_ramp, max(0.0, min(1.0, strata_t)), wx, y, wz, blob_scale=4.2)
                world.set(wx, y, wz, mat)
                solid_set.add((wx, y, wz))
                prev_top = top_y_map.get((wx, wz))
                if prev_top is None or y > prev_top:
                    top_y_map[(wx, wz)] = y
                written += 1

    # Top moss/grass cap + hanging moss lips on sheer overhang ledges
    for (wx, wz), ty_col in top_y_map.items():
        h_frac = (ty_col - oy) / float(max(1, height))
        if h_frac >= 0.42 and world.get(wx, ty_col + 1, wz) == AIR:
            cap_n = blob_noise_3d_hash(wx, ty_col, wz, scale=3.2, seed=seed + 41)
            if cap_n > 0.32:
                cap_mat = "minecraft:moss_block" if (cap_n > 0.62 or h_frac < 0.72) else "minecraft:grass_block"
                world.set(wx, ty_col, wz, cap_mat)
                written += 1
                # Occasional moss carpet tuft strictly on solid block
                if cap_n > 0.68 and world.get(wx, ty_col + 1, wz) == AIR:
                    world.set(wx, ty_col + 1, wz, "minecraft:moss_carpet")
                    written += 1
                # Draped hanging moss lip on exposed overhang edges (full solid moss_block — zero floating warnings!)
                if h_frac >= 0.62 and float(rng.random()) < 0.34:
                    for nx_o, nz_o in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ex, ez = wx + nx_o, wz + nz_o
                        if (ex, ty_col, ez) not in solid_set and world.get(ex, ty_col, ez) == AIR and world.get(ex, ty_col - 1, ez) == AIR:
                            world.set(ex, ty_col, ez, "minecraft:moss_block")
                            written += 1
                            if float(rng.random()) < 0.55 and world.get(ex, ty_col - 1, ez) == AIR:
                                world.set(ex, ty_col - 1, ez, "minecraft:moss_block")
                                written += 1
                            break

    # Grounded talus scree (stone_stairs, andesite_slab, mossy_cobblestone_slab) around crag foot
    scree_checked = set()
    dir_facings = ((1, 0, "west"), (-1, 0, "east"), (0, 1, "north"), (0, -1, "south"))
    for (wx, wy, wz) in list(solid_set):
        if wy < oy or wy > oy + 2:
            continue
        for dx, dz, face_into in dir_facings:
            sx, sz = wx + dx, wz + dz
            if (sx, wy, sz) in solid_set or (sx, sz) in scree_checked:
                continue
            scree_checked.add((sx, sz))
            if float(rng.random()) > 0.68:
                continue
            # Find the actual terrain surface around oy so scree rests flush on flat or sloping ground
            support_y = None
            for scan_y in range(oy + 1, oy - 3, -1):
                if world.registry.is_solid(world.get(sx, scan_y, sz)) and world.get(sx, scan_y + 1, sz) == AIR:
                    support_y = scan_y
                    break
            if support_y is None:
                support_y = oy
                world.set(sx, support_y, sz, "minecraft:cobblestone")
                world.set(sx, support_y - 1, sz, "minecraft:andesite")
                written += 2
            place_y = support_y + 1
            if world.get(sx, place_y, sz) != AIR:
                continue
            roll = float(rng.random())
            if roll < 0.36:
                world.set(sx, place_y, sz, f"minecraft:stone_stairs[facing={face_into},half=bottom]")
            elif roll < 0.68:
                world.set(sx, place_y, sz, "minecraft:andesite_slab[type=bottom]")
            else:
                world.set(sx, place_y, sz, "minecraft:mossy_cobblestone_slab[type=bottom]")
            written += 1
            if roll > 0.80 and world.get(sx, place_y + 1, sz) == AIR and world.registry.is_solid(world.get(sx, place_y, sz)):
                world.set(sx, place_y + 1, sz, "minecraft:moss_carpet")
                written += 1

    return written
