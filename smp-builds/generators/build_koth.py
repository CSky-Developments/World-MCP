"""
King of the Hill (KOTH) Event Arena Generator
WorldBuilder: 112x32x112, world_origin=(500, 64, 0), center=(56, *, 56)
"""
from __future__ import annotations

import math
import os
import sys
from typing import Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from world_mcp_engine import WorldBuilder


def _hash2d(x: int, z: int, seed: int = 1337) -> float:
    """Deterministic pseudo-random float in [0.0, 1.0)."""
    n = (x * 374761393 + z * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n = n ^ (n >> 16)
    return n / 4294967296.0


def _sym_coord(x: int, z: int, cx: int = 56, cz: int = 56) -> Tuple[int, int]:
    """Fold (x, z) into one canonical octant for symmetrical terrain details."""
    dx = abs(x - cx)
    dz = abs(z - cz)
    return (min(dx, dz), max(dx, dz))


def _in_stair_corridor(x: int, z: int, cx: int = 56, cz: int = 56) -> bool:
    """True if (x, z) lies in any of the 4 cardinal 5-wide stair/apron lanes."""
    if abs(x - cx) <= 2 and (39 <= z <= 49 or 63 <= z <= 73):
        return True
    if abs(z - cz) <= 2 and (39 <= x <= 49 or 63 <= x <= 73):
        return True
    return False


def _on_cardinal_path(x: int, z: int, cx: int = 56, cz: int = 56) -> bool:
    """True if (x, z) lies on the 5-wide cardinal approach paths outside the hill."""
    if abs(x - cx) <= 2 and (4 <= z <= 42 or 70 <= z <= 107):
        return True
    if abs(z - cz) <= 2 and (4 <= x <= 42 or 70 <= x <= 107):
        return True
    return False


def _ground_height(x: int, z: int, cx: int = 56, cz: int = 56) -> int:
    """Symmetrical rolling outer ground height strictly in [3, 4]."""
    if _on_cardinal_path(x, z, cx, cz) or _in_stair_corridor(x, z, cx, cz):
        return 3
    u, v = _sym_coord(x, z, cx, cz)
    r = math.hypot(u, v)
    if r <= 18.5:
        return 3
    wave = math.sin(u * 0.22) * math.cos(v * 0.22) + 0.5 * math.sin((u + v) * 0.16)
    return 4 if wave > 0.35 else 3


def _build_base_and_outer_terrain(wb: WorldBuilder, cx: int, cz: int) -> None:
    """Solid y=0..2 base across 112x112 plus rolling outer terrain capped at y <= 4."""
    wb.fill(0, 0, 0, wb.sx - 1, 1, wb.sz - 1, "minecraft:stone")
    wb.fill(0, 2, 0, wb.sx - 1, 2, wb.sz - 1, "minecraft:dirt")

    for x in range(wb.sx):
        for z in range(wb.sz):
            h = _ground_height(x, z, cx, cz)
            if h >= 4:
                wb.set(x, 3, z, "minecraft:dirt")

            # Cardinal walkways at y=3
            if _on_cardinal_path(x, z, cx, cz):
                dist_edge = min(abs(x - cx), abs(z - cz))
                noise = _hash2d(x, z, 101)
                if dist_edge == 2:
                    mat = "minecraft:mossy_cobblestone" if noise < 0.3 else "minecraft:cobblestone"
                else:
                    if noise < 0.18:
                        mat = "minecraft:cracked_stone_bricks"
                    elif noise < 0.32:
                        mat = "minecraft:andesite"
                    else:
                        mat = "minecraft:stone_bricks"
                wb.set(x, 3, z, mat)
                continue

            # Natural rolling surface
            noise = _hash2d(x, z, 202)
            r = math.hypot(x - cx, z - cz)
            if noise < 0.14 and r > 17.5:
                surf = "minecraft:moss_block"
            elif noise < 0.24 and r > 17.5:
                surf = "minecraft:coarse_dirt"
            elif noise < 0.28 and r > 20.0:
                surf = "minecraft:cobblestone"
            else:
                surf = "minecraft:grass_block"
            wb.set(x, h, z, surf)


def _build_central_hill_and_platform(wb: WorldBuilder, cx: int, cz: int) -> None:
    """
    Central 31x31 elevated hill (r <= 15.5) rising smoothly from y=4 to y=11,
    topped with a 13x13 capture platform (x=50..62, z=50..62) at y=11.
    """
    # 1. Organic terraced hill flanks (r <= 15.5, outside 13x13 platform & stair lanes)
    for x in range(cx - 16, cx + 17):
        for z in range(cz - 16, cz + 17):
            if 50 <= x <= 62 and 50 <= z <= 62:
                continue
            if _in_stair_corridor(x, z, cx, cz):
                continue
            r = math.hypot(x - cx, z - cz)
            if r > 15.5:
                continue

            dx_plat = max(0, abs(x - cx) - 6)
            dz_plat = max(0, abs(z - cz) - 6)
            d_plat = math.hypot(dx_plat, dz_plat)
            max_d = max(0.5, 15.5 - (r - d_plat))
            t = max(0.0, min(1.0, 1.0 - (d_plat - 0.5) / max_d))

            # Symmetrical gentle organic undulation
            u, v = _sym_coord(x, z, cx, cz)
            undul = 0.55 * math.sin(u * 0.55 + v * 0.35) + (_hash2d(u, v, 303) - 0.5) * 0.6
            top_y = int(round(4.0 + 6.0 * (t ** 0.85) + undul))
            top_y = max(4, min(10, top_y))

            for y in range(3, top_y):
                if y <= 5:
                    wb.set(x, y, z, "minecraft:stone" if _hash2d(x + y, z, 404) < 0.5 else "minecraft:dirt")
                else:
                    wb.set(x, y, z, "minecraft:dirt" if _hash2d(x, z + y, 405) < 0.65 else "minecraft:cobblestone")

            # Terraced surface material
            n = _hash2d(x, z, 505)
            if top_y >= 9:
                top_mat = "minecraft:mossy_cobblestone" if n < 0.4 else ("minecraft:stone" if n < 0.7 else "minecraft:moss_block")
            elif top_y >= 6:
                top_mat = "minecraft:grass_block" if n < 0.55 else ("minecraft:moss_block" if n < 0.8 else "minecraft:mossy_cobblestone")
            else:
                top_mat = "minecraft:grass_block" if n < 0.7 else "minecraft:coarse_dirt"
            wb.set(x, top_y, z, top_mat)

    # 2. Solid core + Flat 13x13 Capture Platform at y=11 (x=50..62, z=50..62)
    wb.fill(50, 3, 50, 62, 10, 62, "minecraft:stone_bricks")
    for x in range(50, 63):
        for z in range(50, 63):
            dx = abs(x - cx)
            dz = abs(z - cz)
            cheb = max(dx, dz)

            if cheb == 6:
                # Polished deepslate outer rim
                mat = "minecraft:polished_deepslate"
            elif cheb == 5:
                # Gold inlay ring with flush sea_lantern corner lights
                if dx == 5 and dz == 5:
                    mat = "minecraft:sea_lantern"
                else:
                    mat = "minecraft:gold_block"
            elif dx == 0 and dz == 0:
                mat = "minecraft:sea_lantern"
            elif (dx + dz) % 2 == 0 and (dx <= 2 and dz <= 2):
                mat = "minecraft:calcite"
            elif dx == 0 or dz == 0 or cheb == 3:
                mat = "minecraft:calcite"
            else:
                mat = "minecraft:stone_bricks"
            wb.set(x, 11, z, mat)

    # 3. 4 short corner stone_brick_wall pillars (y=12..13) topped with warm lantern (y=14)
    for px in (50, 62):
        for pz in (50, 62):
            wb.set(px, 12, pz, "minecraft:stone_brick_wall")
            wb.set(px, 13, pz, "minecraft:stone_brick_wall")
            wb.place_lantern(px, 14, pz, hanging=False)

    # Capture zone marker
    wb.add_marker("koth_capture_zone", "KOTH_Capture", (50, 11, 50), {"local_max": [62, 16, 62]})


def _build_entry_routes(wb: WorldBuilder, cx: int, cz: int) -> None:
    """
    4 wide (5-block) stone-brick staircases ascending 7 steps from y=4 to y=10
    plus clean landing aprons (y=3..4) and symmetric koth_entry markers.
    """
    routes = [
        ("North", 56, 43, 0, 1, (56, 4, 42)),
        ("South", 56, 69, 0, -1, (56, 4, 70)),
        ("West", 43, 56, 1, 0, (42, 4, 56)),
        ("East", 69, 56, -1, 0, (70, 4, 56)),
    ]

    for name, sx, sz, dx, dz, marker_pos in routes:
        px, pz = -dz, dx
        # Clear headroom along the 5-wide stair lane + 1-block side cheeks
        for s in range(0, 7):
            lx = sx + dx * s
            lz = sz + dz * s
            for w in range(-2, 3):
                bx, bz = lx + px * w, lz + pz * w
                wb.fill(bx, 4, bz, bx, 15, bz, "minecraft:air")

        # Landing apron at stair foot (3 blocks deep, 5 blocks wide at y=3, side curbs at y=4)
        for s in range(-3, 0):
            lx = sx + dx * s
            lz = sz + dz * s
            for w in range(-2, 3):
                bx, bz = lx + px * w, lz + pz * w
                wb.fill(bx, 4, bz, bx, 15, bz, "minecraft:air")
                wb.set(bx, 3, bz, "minecraft:stone_bricks" if abs(w) <= 1 else "minecraft:polished_deepslate")
            # Low architectural cheek curbs at y=3..4 on outer edges (w = +-3)
            for w in (-3, 3):
                bx, bz = lx + px * w, lz + pz * w
                wb.set(bx, 3, bz, "minecraft:stone_bricks")
                if s in (-2, -1):
                    wb.set(bx, 4, bz, "minecraft:polished_deepslate" if s == -1 else "minecraft:stone_bricks")

        # Tapered stair retaining walls on w = +-3 alongside the 7 steps
        for s in range(0, 7):
            lx = sx + dx * s
            lz = sz + dz * s
            top_y = min(10, 4 + s)
            for w in (-3, 3):
                bx, bz = lx + px * w, lz + pz * w
                for y in range(3, top_y + 1):
                    wb.set(bx, y, bz, "minecraft:polished_deepslate" if y == top_y else "minecraft:stone_bricks")

        # Place the 5-wide ascending staircase
        wb.stairs_run(
            sx, 4, sz, dx=dx, dz=dz, steps=7, width=5,
            stair_block="minecraft:stone_brick_stairs",
            fill_block="minecraft:stone_bricks",
            base_y=3,
        )

        # Register entry marker
        wb.add_marker("koth_entry", f"Entry_{name}", marker_pos)


def _place_capped_boulder(wb: WorldBuilder, bx: int, bz: int, rx: float, ry: float, rz: float, seed: int) -> None:
    """Place a natural stone boulder strictly capped at y <= 6 with solid ground contact."""
    wb.place_boulder(bx, 4, bz, rx, ry, rz, seed=seed)
    # Enforce max_outer_y = 6 cap and ensure every boulder block is grounded down to y=3
    x0, x1 = max(0, int(bx - rx - 2)), min(wb.sx - 1, int(bx + rx + 2))
    z0, z1 = max(0, int(bz - rz - 2)), min(wb.sz - 1, int(bz + rz + 2))
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            for y in range(7, 12):
                if wb.get(x, y, z) != "minecraft:air":
                    wb.set(x, y, z, "minecraft:air")
            # Seal any air gap underneath boulder blocks between y=3 and y=6
            has_above = False
            for y in range(6, 3, -1):
                if wb.get(x, y, z) != "minecraft:air":
                    has_above = True
                elif has_above:
                    wb.set(x, y, z, "minecraft:cobblestone")


def _build_tactical_cover_and_lighting(wb: WorldBuilder, cx: int, cz: int) -> None:
    """
    Symmetrical low tactical cover (y <= 6):
      - 4 low ruined stone wall arcs (h <= 2 above ground, r ~ 23) on diagonals
      - 8 natural stone boulders (r ~ 26..34)
      - 8 outer-rim oak/spruce trees (r ~ 41..45)
      - Pathway lantern posts & flush floor lights
    """
    # 1. 4 Low Ruined Stone Wall Arcs along diagonal approaches (r ~ 23, strictly y <= 6)
    diag_signs = [(1, 1), (-1, 1), (1, -1), (-1, -1)]
    for sx_s, sz_s in diag_signs:
        base_angle = math.atan2(sz_s, sx_s)
        for step in range(-4, 5):
            ang = base_angle + step * 0.085
            ax = int(round(cx + 23.0 * math.cos(ang)))
            az = int(round(cz + 23.0 * math.sin(ang)))
            g_y = _ground_height(ax, az, cx, cz)
            # Ruined silhouette: 1-2 blocks tall above ground, max y=6
            if abs(step) == 4:
                h_top = min(6, g_y + 1)
            elif abs(step) in (1, 2):
                h_top = min(6, g_y + 2)
            else:
                h_top = min(6, g_y + 1 if step == 0 else g_y + 2)

            wb.set(ax, g_y, az, "minecraft:cobblestone")
            for y in range(g_y + 1, h_top + 1):
                if y == h_top and abs(step) == 3:
                    wb.set(ax, y, az, "minecraft:stone_brick_slab[type=bottom,waterlogged=false]")
                elif y == h_top and abs(step) == 0:
                    wb.set(ax, y, az, "minecraft:stone_brick_wall")
                else:
                    n = _hash2d(ax, az + y, 606)
                    if n < 0.3:
                        mat = "minecraft:mossy_stone_bricks"
                    elif n < 0.55:
                        mat = "minecraft:cracked_stone_bricks"
                    else:
                        mat = "minecraft:stone_bricks"
                    wb.set(ax, y, az, mat)

    # 2. 8 Scattered Natural Stone Boulders (r ~ 26..34, strictly capped y <= 6)
    boulder_coords = [
        (cx + 24, cz + 12, 2.5, 1.9, 2.3, 11),
        (cx + 15, cz + 29, 2.7, 2.0, 2.4, 12),
        (cx - 24, cz + 12, 2.5, 1.9, 2.3, 13),
        (cx - 15, cz + 29, 2.7, 2.0, 2.4, 14),
        (cx + 24, cz - 12, 2.5, 1.9, 2.3, 15),
        (cx + 15, cz - 29, 2.7, 2.0, 2.4, 16),
        (cx - 24, cz - 12, 2.5, 1.9, 2.3, 17),
        (cx - 15, cz - 29, 2.7, 2.0, 2.4, 18),
    ]
    for bx, bz, rx, ry, rz, seed in boulder_coords:
        _place_capped_boulder(wb, bx, bz, rx, ry, rz, seed=seed)

    # 3. 8 Tasteful Outer-Rim Oak & Spruce Trees (r ~ 41..45)
    tree_specs = [
        (cx + 39, cz + 16, "oak", 21, 6),
        (cx + 16, cz + 39, "spruce", 22, 8),
        (cx - 39, cz + 16, "spruce", 23, 8),
        (cx - 16, cz + 39, "oak", 24, 6),
        (cx + 39, cz - 16, "spruce", 25, 8),
        (cx + 16, cz - 39, "oak", 26, 6),
        (cx - 39, cz - 16, "oak", 27, 6),
        (cx - 16, cz - 39, "spruce", 28, 8),
    ]
    for tx, tz, style, seed, height in tree_specs:
        gy = _ground_height(tx, tz, cx, cz)
        wb.set(tx, gy, tz, "minecraft:dirt")
        wb.place_tree(tx, gy + 1, tz, style=style, seed=seed, height=height)

    # 4. Compact glowing pathway lantern posts & flush floor lights
    for d in (-1, 1):
        for r in (21, 33, 44):
            for side in (-3, 3):
                # N/S paths
                px, pz = cx + side, cz + d * r
                gy = _ground_height(px, pz, cx, cz)
                if r == 33:
                    wb.set(px, gy, pz, "minecraft:polished_deepslate")
                    wb.set(px, gy + 1, pz, "minecraft:stone_brick_wall")
                    wb.set(px, gy + 2, pz, "minecraft:stone_brick_wall")
                    wb.place_lantern(px, gy + 3, pz, hanging=False)
                else:
                    wb.set(px, 3, pz, "minecraft:sea_lantern")
                    if gy > 3:
                        wb.set(px, 4, pz, "minecraft:air")

                # E/W paths
                px2, pz2 = cx + d * r, cz + side
                gy2 = _ground_height(px2, pz2, cx, cz)
                if r == 33:
                    wb.set(px2, gy2, pz2, "minecraft:polished_deepslate")
                    wb.set(px2, gy2 + 1, pz2, "minecraft:stone_brick_wall")
                    wb.set(px2, gy2 + 2, pz2, "minecraft:stone_brick_wall")
                    wb.place_lantern(px2, gy2 + 3, pz2, hanging=False)
                else:
                    wb.set(px2, 3, pz2, "minecraft:sea_lantern")
                    if gy2 > 3:
                        wb.set(px2, 4, pz2, "minecraft:air")

    # Subtle flush diagonal floor lights at r ~ 20 & r ~ 32
    for sx_s, sz_s in diag_signs:
        for dist in (14, 24):
            lx, lz = cx + sx_s * dist, cz + sz_s * dist
            gy = _ground_height(lx, lz, cx, cz)
            wb.set(lx, gy, lz, "minecraft:sea_lantern")


def _build_fortified_boundary(wb: WorldBuilder, cx: int, cz: int) -> None:
    """
    Sealed fortified + natural arena boundary around the 112x112 perimeter:
      - Solid perimeter wall (x <= 3 or x >= 108 or z <= 3 or z >= 108) rising y=0..14
      - Alternating crenellations at y=15 along outer spine
      - Smooth vertical inner face (no ledges)
      - Rounded inner terraced cliff corners strictly outside r_wall (d >= 49.5, y <= 10)
      - Sealed corner watch-turrets (y=15..16)
    """
    # 1. Rounded inner terraced cliff corners (strictly d >= 49.5 so outer terrain check is untouched,
    #    and max y <= 10 so players still face a 4-block sheer cliff wall below y=14 parapet)
    for x in range(4, wb.sx - 4):
        for z in range(4, wb.sz - 4):
            d = math.hypot(x - cx, z - cz)
            if d < 50.0:
                continue
            # Rise from y=4 at d=50 up to y=9..10 near corners
            t = min(1.0, (d - 50.0) / 22.0)
            top_y = int(round(4.0 + 5.5 * t + (_hash2d(x, z, 707) - 0.5) * 1.0))
            top_y = max(4, min(9, top_y))
            for y in range(3, top_y):
                n = _hash2d(x + y, z, 708)
                wb.set(x, y, z, "minecraft:tuff" if n < 0.45 else ("minecraft:stone" if n < 0.8 else "minecraft:cobblestone"))
            n_top = _hash2d(x, z, 709)
            if top_y >= 8:
                wb.set(x, top_y, z, "minecraft:tuff" if n_top < 0.5 else "minecraft:mossy_cobblestone")
            else:
                wb.set(x, top_y, z, "minecraft:moss_block" if n_top < 0.45 else "minecraft:cobblestone")

    # 2. Continuous solid fortified outer wall (x <= 3 or x >= 108 or z <= 3 or z >= 108)
    for x in range(wb.sx):
        for z in range(wb.sz):
            edge_dist = min(x, wb.sx - 1 - x, z, wb.sz - 1 - z)
            if edge_dist > 3:
                continue

            # Solid wall column from y=0 to y=14
            for y in range(0, 15):
                if y <= 4:
                    mat = "minecraft:polished_deepslate" if (y == 4 or edge_dist == 3) else "minecraft:tuff"
                elif y <= 12:
                    n = _hash2d(x + y * 3, z - y * 2, 808)
                    if edge_dist == 3 and (x % 8 == 0 or z % 8 == 0):
                        mat = "minecraft:polished_deepslate"
                    elif n < 0.45:
                        mat = "minecraft:stone_bricks"
                    elif n < 0.72:
                        mat = "minecraft:tuff"
                    elif n < 0.88:
                        mat = "minecraft:cobblestone"
                    else:
                        mat = "minecraft:cracked_stone_bricks"
                elif y == 13:
                    mat = "minecraft:polished_deepslate"
                else:
                    mat = "minecraft:stone_bricks" if edge_dist in (1, 2) else "minecraft:polished_deepslate"
                wb.set(x, y, z, mat)

            # Alternating crenellations along outer ring (edge_dist in (0, 1))
            if edge_dist == 0 and ((x + z) % 2 == 0):
                wb.set(x, 15, z, "minecraft:polished_deepslate")

            # Recessed sea_lantern embrasures along inner wall face every 16 blocks at y=10
            if edge_dist == 3 and ((x == cx or z == cz) or (abs(x - cx) in (16, 32) and z in (3, 108)) or (abs(z - cz) in (16, 32) and x in (3, 108))):
                wb.set(x, 10, z, "minecraft:sea_lantern")

    # 3. 4 Sealed Corner Watch-Turrets (y=15..16)
    corners = [(0, 0), (0, wb.sz - 7), (wb.sx - 7, 0), (wb.sx - 7, wb.sz - 7)]
    for cx0, cz0 in corners:
        for lx in range(7):
            for lz in range(7):
                wx, wz = cx0 + lx, cz0 + lz
                wb.fill(wx, 0, wz, wx, 14, wz, "minecraft:polished_deepslate")
                is_rim = lx in (0, 6) or lz in (0, 6)
                is_corner_post = (lx in (0, 6)) and (lz in (0, 6))
                if is_rim:
                    wb.set(wx, 15, wz, "minecraft:stone_bricks")
                    if is_corner_post or (lx + lz) % 2 == 0:
                        wb.set(wx, 16, wz, "minecraft:polished_deepslate")
                    if is_corner_post:
                        wb.place_lantern(wx, 17, wz, hanging=False)
                else:
                    # Sealed turret roof cap at y=15
                    wb.set(wx, 15, wz, "minecraft:tuff")


def build() -> WorldBuilder:
    """Build the 112x32x112 King of the Hill (KOTH) Event Arena."""
    wb = WorldBuilder(sx=112, sy=32, sz=112, name="smp_koth_arena", world_origin=(500, 64, 0))
    cx, cz = 56, 56

    _build_base_and_outer_terrain(wb, cx, cz)
    _build_central_hill_and_platform(wb, cx, cz)
    _build_entry_routes(wb, cx, cz)
    _build_tactical_cover_and_lighting(wb, cx, cz)
    _build_fortified_boundary(wb, cx, cz)

    wb.solve_blockstates()
    return wb


if __name__ == "__main__":
    arena = build()
    report = arena.lint_smp_build(
        require_sealed_perimeter=True,
        min_wall_height=12,
        perimeter_margin=2,
        max_outer_y=6,
        center_pos=(56, 56),
        inner_radius=17.5,
        symmetric_spawn_kinds=["koth_entry"],
    )
    print(report)
    assert report["passed"]
