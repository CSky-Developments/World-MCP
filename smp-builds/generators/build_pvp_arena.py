"""
3. Multipurpose PvP Event Arena Generator (1v1 + 2v2 + FFA in ONE shared arena)
Built with World-MCP WorldBuilder engine.
"""
from __future__ import annotations

import math
import os
import sys
from typing import Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from world_mcp_engine import WorldBuilder

CX, CZ = 37, 37
FLOOR_Y = 2
SPAWN_Y = 3


def _build_foundation_and_floor(wb: WorldBuilder) -> None:
    """Build solid sub-floor (y=0..1) and flat competitive fighting floor (y=2)."""
    # Solid foundation across entire footprint so everything is grounded to y=0
    wb.fill(0, 0, 0, 73, 0, 73, "minecraft:polished_deepslate")
    wb.fill(1, 1, 1, 72, 1, 72, "minecraft:stone_bricks")

    # Flat y=2 fighting floor with concentric duel rings (zero trip hazards inside r<=24)
    for x in range(1, 73):
        for z in range(1, 73):
            dx, dz = x - CX, z - CZ
            d = math.hypot(dx, dz)

            if d <= 5.5:
                blk = "minecraft:polished_andesite"
            elif d <= 13.5:
                # Subtle radial stone_bricks / tuff_bricks pattern
                if abs(d - 9.5) <= 0.65 and ((x + z) % 2 == 0):
                    blk = "minecraft:polished_andesite"
                else:
                    blk = "minecraft:stone_bricks"
            elif d <= 23.5:
                if abs(d - 18.0) <= 0.55:
                    blk = "minecraft:polished_deepslate"
                elif (abs(dx) == abs(dz)) or dx == 0 or dz == 0:
                    blk = "minecraft:polished_andesite"
                else:
                    blk = "minecraft:tuff_bricks"
            else:
                blk = "minecraft:polished_deepslate"

            # Crisp calcite center duel cross & concentric rings (r=5, r=13, r=23)
            if d <= 23.5 and (dx == 0 or dz == 0):
                blk = "minecraft:calcite"
            if any(abs(d - r) <= 0.55 for r in (5.0, 13.0, 23.0)):
                blk = "minecraft:calcite"

            wb.set(x, FLOOR_Y, z, blk)

    # Flush sea_lantern inlays evenly spaced for bright mob-free PvP visibility
    wb.set(CX, FLOOR_Y, CZ, "minecraft:sea_lantern")
    for k in range(8):
        ang9 = math.radians(k * 45.0)
        wb.set(round(CX + 9.0 * math.cos(ang9)), FLOOR_Y, round(CZ + 9.0 * math.sin(ang9)), "minecraft:sea_lantern")

        ang_mid = math.radians(22.5 + k * 45.0)
        wb.set(round(CX + 17.0 * math.cos(ang_mid)), FLOOR_Y, round(CZ + 17.0 * math.sin(ang_mid)), "minecraft:sea_lantern")
        wb.set(round(CX + 25.5 * math.cos(ang_mid)), FLOOR_Y, round(CZ + 25.5 * math.sin(ang_mid)), "minecraft:sea_lantern")


def _stamp_spawns_and_markers(wb: WorldBuilder) -> None:
    """Place flush mode-coded starting pads and register all WorldBuilder markers."""
    protected_centers: Set[Tuple[int, int]] = set()

    # Center marker
    wb.add_marker("arena_center", "Arena_Center", (CX, SPAWN_Y, CZ))

    # --- 1v1 Mode (distance 22.0 from center) ---
    spawns_1v1 = [
        ("1v1_Red", (37, SPAWN_Y, 15), "south", "minecraft:red_concrete", "minecraft:red_wool"),
        ("1v1_Blue", (37, SPAWN_Y, 59), "north", "minecraft:blue_concrete", "minecraft:blue_wool"),
    ]
    for label, (sx, sy, sz), facing, core_blk, accent_blk in spawns_1v1:
        protected_centers.add((sx, sz))
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx == 0 and dz == 0:
                    wb.set(sx + dx, FLOOR_Y, sz + dz, core_blk)
                elif abs(dx) + abs(dz) == 1:
                    wb.set(sx + dx, FLOOR_Y, sz + dz, accent_blk)
                else:
                    wb.set(sx + dx, FLOOR_Y, sz + dz, "minecraft:calcite")
        wb.add_marker("spawn_1v1", label, (sx, sy, sz), {"facing": facing})

    # --- 2v2 Mode (distance 22.09 from center, teammate spacing 4) ---
    spawns_2v2 = [
        ("2v2_TeamA_1", (15, SPAWN_Y, 35), "TeamA", "east", "minecraft:orange_terracotta"),
        ("2v2_TeamA_2", (15, SPAWN_Y, 39), "TeamA", "east", "minecraft:orange_terracotta"),
        ("2v2_TeamB_1", (59, SPAWN_Y, 35), "TeamB", "west", "minecraft:cyan_concrete"),
        ("2v2_TeamB_2", (59, SPAWN_Y, 39), "TeamB", "west", "minecraft:cyan_concrete"),
    ]
    for label, (sx, sy, sz), team, facing, team_blk in spawns_2v2:
        protected_centers.add((sx, sz))
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dz == 0 or (dx == 0 and abs(dz) <= 1):
                    wb.set(sx + dx, FLOOR_Y, sz + dz, team_blk)
                else:
                    wb.set(sx + dx, FLOOR_Y, sz + dz, "minecraft:calcite")
        wb.set(sx, FLOOR_Y, sz, team_blk)
        wb.add_marker("spawn_2v2", label, (sx, sy, sz), {"team": team, "facing": facing})

    # --- FFA Mode (8 balanced radial spawns every 45 deg at radius 21) ---
    for i in range(8):
        ang = math.radians(i * 45.0)
        fx = round(CX + 21.0 * math.cos(ang))
        fz = round(CZ + 21.0 * math.sin(ang))
        is_diagonal = (i % 2 == 1)
        offsets = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)] if is_diagonal else [(-1, 0), (1, 0), (0, -1), (0, 1)]
        for dx, dz in offsets:
            nx, nz = fx + dx, fz + dz
            if (nx, nz) not in protected_centers:
                wb.set(nx, FLOOR_Y, nz, "minecraft:polished_deepslate")
        wb.set(fx, FLOOR_Y, fz, "minecraft:gold_block")
        wb.add_marker("spawn_ffa", f"FFA_{i + 1}", (fx, SPAWN_Y, fz), {"facing_center": True})


def _build_corner_ruins(wb: WorldBuilder) -> None:
    """Place 4 subtle low mossy rock/ruin clusters at r ~ 25.5 (height <= 2)."""
    for sx in (-1, 1):
        for sz in (-1, 1):
            rx, rz = CX + sx * 18, CZ + sz * 18
            # Low ground cluster strictly outside r <= 24.3, height <= 2 (y=3..4)
            base_offsets = [
                (0, 0, "minecraft:mossy_stone_bricks"),
                (sx, 0, "minecraft:mossy_cobblestone"),
                (0, sz, "minecraft:moss_block"),
                (-sx, 0, "minecraft:tuff"),
                (0, -sz, "minecraft:mossy_cobblestone"),
                (sx, sz, "minecraft:mossy_stone_bricks"),
            ]
            for dx, dz, mat in base_offsets:
                px, pz = rx + dx, rz + dz
                if math.hypot(px - CX, pz - CZ) > 24.3:
                    wb.set(px, 3, pz, mat)
            # Second-block accents (y=4) tucked toward outer diagonal
            wb.set(rx + sx, 4, rz + sz, "minecraft:mossy_stone_bricks")
            wb.set(rx, 4, rz, "minecraft:stone_brick_slab[type=bottom,waterlogged=false]")
            wb.set(rx + sx, 4, rz, "minecraft:moss_carpet")


def _build_colonnade_and_balcony(wb: WorldBuilder) -> None:
    """Build outer colonnade (r=28..35), recessed arched bays, and unreachable balcony rim (y=7..8)."""
    # 1. Solid retaining wall & balcony deck (y=2..7) outside fighting ring
    for x in range(2, 72):
        for z in range(2, 72):
            d = math.hypot(x - CX, z - CZ)
            if d > 27.6:
                # Solid structural backing y=2..6 (zero dark voids or floating blocks)
                wb.set(x, 2, z, "minecraft:polished_deepslate")
                wb.set(x, 3, z, "minecraft:polished_deepslate")
                wb.set(x, 4, z, "minecraft:tuff_bricks")
                wb.set(x, 5, z, "minecraft:stone_bricks")
                wb.set(x, 6, z, "minecraft:calcite" if d <= 28.8 else "minecraft:stone_bricks")
                # Balcony floor at y=7
                wb.set(x, 7, z, "minecraft:polished_andesite" if d <= 29.2 else "minecraft:stone_bricks")

                # Decorative stone balcony rim parapet at y=8 (strictly unreachable from y=2)
                if d <= 28.8:
                    wb.set(x, 8, z, "minecraft:stone_brick_wall")

    # 2. Carve 8 recessed arched wall bays along the mid-ring (r ~ 28.0..30.0, y=3..6)
    for k in range(8):
        ang = math.radians(k * 45.0)
        ux, uz = math.cos(ang), math.sin(ang)
        tx, tz = -uz, ux
        # Center of each bay around r=28.6
        for lateral in range(-3, 4):
            for radial in (28.0, 29.0):
                bx = round(CX + radial * ux + lateral * tx)
                bz = round(CZ + radial * uz + lateral * tz)
                if not (2 <= bx <= 71 and 2 <= bz <= 71):
                    continue
                if abs(lateral) <= 2:
                    # Carve recessed niche at y=3..5, arched top at y=5
                    wb.set(bx, 3, bz, "minecraft:air")
                    wb.set(bx, 4, bz, "minecraft:air")
                    if abs(lateral) <= 1:
                        wb.set(bx, 5, bz, "minecraft:air")
                    else:
                        wb.set(bx, 5, bz, "minecraft:stone_bricks")
                else:
                    # Bay frame pilasters
                    wb.set(bx, 4, bz, "minecraft:stone_bricks")
                    wb.set(bx, 5, bz, "minecraft:calcite")

        # Warm hanging lantern in the center of each recessed arched bay (y=5 hanging from y=6 ceiling)
        lx = round(CX + 28.5 * ux)
        lz = round(CZ + 28.5 * uz)
        wb.set(lx, 6, lz, "minecraft:calcite")
        wb.place_lantern(lx, 5, lz, hanging=True)

    # 3. 8 Symmetrical Colonnade Pillars (stone_bricks + spruce_log[axis=y] + calcite + lanterns)
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        px = round(CX + 29.15 * math.cos(ang))
        pz = round(CZ + 29.15 * math.sin(ang))

        # 3x3 cross/square pillar footprint
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                wx, wz = px + dx, pz + dz
                is_center = (dx == 0 and dz == 0)
                is_cardinal = (abs(dx) + abs(dz) == 1)

                wb.set(wx, 2, wz, "minecraft:polished_deepslate")
                wb.set(wx, 3, wz, "minecraft:polished_deepslate")

                if is_center:
                    for y in range(4, 13):
                        wb.set(wx, y, wz, "minecraft:stone_bricks")
                    wb.set(wx, 13, wz, "minecraft:calcite")
                    wb.place_lantern(wx, 14, wz, hanging=False)
                elif is_cardinal:
                    wb.set(wx, 4, wz, "minecraft:calcite")
                    for y in range(5, 10):
                        wb.set(wx, y, wz, "minecraft:spruce_log[axis=y]")
                    wb.set(wx, 10, wz, "minecraft:calcite")
                    wb.set(wx, 11, wz, "minecraft:stone_bricks")
                    wb.set(wx, 12, wz, "minecraft:stone_bricks")
                else:
                    # Corner plinths & capitals
                    wb.set(wx, 4, wz, "minecraft:stone_bricks")
                    wb.set(wx, 7, wz, "minecraft:stone_bricks")
                    wb.set(wx, 8, wz, "minecraft:calcite")
                    wb.set(wx, 12, wz, "minecraft:calcite")
                    # Clear mid-shaft corners for sculpted profile
                    for y in (5, 6, 9, 10, 11):
                        wb.set(wx, y, wz, "minecraft:air")

        # Inner corbel bracket facing arena center with hanging lantern
        vx, vz = CX - px, CZ - pz
        step_x = 1 if vx > 8 else (-1 if vx < -8 else 0)
        step_z = 1 if vz > 8 else (-1 if vz < -8 else 0)
        # Attach strictly 6-connected to a cardinal face of the pillar
        if abs(vx) >= abs(vz):
            cx_in, cz_in = px + step_x * 2, pz
        else:
            cx_in, cz_in = px, pz + step_z * 2
        wb.set(cx_in, 10, cz_in, "minecraft:stone_bricks")
        wb.place_lantern(cx_in, 9, cz_in, hanging=True)

    # 4. Upper gallery corner accent lanterns on balcony corners
    for cx_b, cz_b in ((6, 6), (67, 6), (6, 67), (67, 67)):
        wb.set(cx_b, 8, cz_b, "minecraft:polished_deepslate")
        wb.set(cx_b, 9, cz_b, "minecraft:calcite")
        wb.place_lantern(cx_b, 10, cz_b, hanging=False)


def _build_sealed_perimeter_wall(wb: WorldBuilder) -> None:
    """Build continuous sealed outer arena perimeter wall (perimeter_margin=1, y=0..15)."""
    for x in range(1, 73):
        for z in range(1, 73):
            on_perimeter = (x in (1, 72)) or (z in (1, 72))
            if not on_perimeter:
                continue

            # Solid wall from y=0 to y=13 (zero escape gaps, >= min_wall_height=12)
            for y in range(0, 14):
                if y <= 2:
                    blk = "minecraft:polished_deepslate"
                elif y <= 4:
                    blk = "minecraft:tuff_bricks"
                elif y <= 9:
                    blk = "minecraft:stone_bricks"
                elif y <= 11:
                    blk = "minecraft:tuff_bricks"
                elif y == 12:
                    blk = "minecraft:calcite"
                else:
                    blk = "minecraft:stone_bricks"
                wb.set(x, y, z, blk)

            # Battlements y=14..15
            coord = z if x in (1, 72) else x
            if coord % 2 == 0:
                wb.set(x, 14, z, "minecraft:stone_bricks")
                wb.set(x, 15, z, "minecraft:polished_deepslate_slab[type=bottom,waterlogged=false]")
                if coord % 12 == 0:
                    wb.set(x, 15, z, "minecraft:calcite")
                    wb.place_lantern(x, 16, z, hanging=False)

    # Exterior buttress pilasters on outer margin (x=0,73 / z=0,73) for exterior silhouette
    for i in range(4, 70, 8):
        for bx, bz in ((0, i), (73, i), (i, 0), (i, 73)):
            for y in range(0, 12):
                wb.set(bx, y, bz, "minecraft:polished_deepslate" if y <= 3 else "minecraft:tuff_bricks")
            wb.set(bx, 12, bz, "minecraft:stone_brick_slab[type=bottom,waterlogged=false]")


def build() -> WorldBuilder:
    wb = WorldBuilder(sx=74, sy=24, sz=74, name="smp_pvp_arena", world_origin=(-500, 64, 0))
    _build_foundation_and_floor(wb)
    _stamp_spawns_and_markers(wb)
    _build_corner_ruins(wb)
    _build_colonnade_and_balcony(wb)
    _build_sealed_perimeter_wall(wb)
    wb.solve_blockstates()
    return wb


if __name__ == "__main__":
    arena = build()
    report = arena.lint_smp_build(
        require_sealed_perimeter=True,
        min_wall_height=12,
        perimeter_margin=1,
        center_pos=(37, 37),
        symmetric_spawn_kinds=["spawn_1v1", "spawn_2v2", "spawn_ffa"],
    )
    print(report)
