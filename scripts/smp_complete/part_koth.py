"""King of the Hill (KOTH) Event Arena — Highland Ruined Keep Battlefield (116x116).

Center: (232, 64, 96), Footprint: X=174..290, Z=38..154.
Built strictly to the coordinate contract in config.py with vanilla block
compatibility for BOTH Minecraft 1.21.11 and 26.3:
  - Always minecraft:stone_brick_wall / minecraft:sandstone_wall (never smooth_sandstone_wall)
  - Always minecraft:iron_chain[axis=y] (never chain)
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

import numpy as np

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.organics import place_boulder, place_custom_tree
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    BASE_GROUND_Y,
    KOTH_ARENA_RADIUS,
    KOTH_CAPTURE_BOUNDS,
    KOTH_CAPTURE_CENTER,
    KOTH_CAPTURE_HALF,
    KOTH_CX,
    KOTH_CZ,
    KOTH_FLOOR_Y,
    KOTH_HILL_RADIUS,
    KOTH_HILL_TOP_Y,
    KOTH_SPAWNS,
    KOTH_ZONE_BBOX,
)

# ---------------------------------------------------------------------------
# Local layout constants
# ---------------------------------------------------------------------------
_WALL_INNER_R = 54.0
_WALL_OUTER_R = 56.2
_EMBANK_OUTER_R = 58.0
_HILL_TOP_R_MAX = KOTH_HILL_RADIUS

_BROOK_THETA_MIN = -1.04  # ~ -60 deg (NE outer flank)
_BROOK_THETA_MAX = 1.04   # ~ +60 deg (SE outer flank)
_BRIDGE_EAST_Z = range(94, 99)  # 5-wide bridge carrying East trail across brook

_RUIN_CENTERS: Tuple[Tuple[int, int, str], ...] = (
    (KOTH_CX - 21, KOTH_CZ - 21, "nw"),
    (KOTH_CX + 21, KOTH_CZ - 21, "ne"),
    (KOTH_CX - 21, KOTH_CZ + 21, "sw"),
    (KOTH_CX + 21, KOTH_CZ + 21, "se"),
)


def _in_capture_chamfer(dx: int, dz: int) -> bool:
    adx, adz = abs(dx), abs(dz)
    return adx <= KOTH_CAPTURE_HALF and adz <= KOTH_CAPTURE_HALF and (adx + adz) <= 10


def _brook_center_radius(theta: float) -> float:
    return 38.5 + 3.0 * math.sin(3.0 * theta)


def _is_in_brook(x: int, z: int) -> Tuple[bool, float]:
    """Return (inside_water, signed_dist_from_centerline)."""
    dx, dz = x - KOTH_CX, z - KOTH_CZ
    r = math.hypot(dx, dz)
    theta = math.atan2(dz, dx)
    if theta < _BROOK_THETA_MIN or theta > _BROOK_THETA_MAX:
        return False, 99.0
    # Soft taper at ends so brook terminates cleanly inside rounded pools
    end_t = min(theta - _BROOK_THETA_MIN, _BROOK_THETA_MAX - theta)
    end_scale = min(1.0, end_t / 0.14)
    half_w = 2.05 * end_scale
    if half_w < 0.7:
        return False, 99.0
    d = abs(r - _brook_center_radius(theta))
    return d <= half_w, d


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _is_on_bridge_deck(x: int, z: int) -> bool:
    """True for coordinates belonging to the crisp 5-wide oak plank East bridge."""
    # Single clean 5-wide bridge on the East main trail (Z=94..98, X=265..276)
    return z in _BRIDGE_EAST_Z and 265 <= x <= 276


def _hill_surface_y(dx: int, dz: int) -> int:
    """Smooth organic rounded mound height strictly inside R <= 15.5 (Y=64..70)."""
    if _in_capture_chamfer(dx, dz):
        return KOTH_HILL_TOP_Y
    r = math.hypot(dx, dz)
    if r >= _HILL_TOP_R_MAX:
        return KOTH_FLOOR_Y
    # Distance outside the chamfer edge approximated smoothly by max(adx/6.5, adz/6.5, (adx+adz)/10.5)
    adx, adz = abs(dx), abs(dz)
    edge_metric = max(adx / 6.0, adz / 6.0, (adx + adz) / 10.0)
    # Normalize t in [0, 1] from chamfer lip (t=0) down to hill base R=15.5 (t=1)
    t_inner = max(0.0, (edge_metric - 1.0) * 0.62)
    t_radial = max(0.0, (r - 6.8) / (_HILL_TOP_R_MAX - 6.8))
    t = max(0.0, min(1.0, 0.45 * t_inner + 0.55 * t_radial))
    # Smoothstep dome curve (organic shoulder, no sharp wedding-cake rings!)
    s = t * t * (3.0 - 2.0 * t)
    n = blob_noise_3d_hash(KOTH_CX + dx, 0, KOTH_CZ + dz, scale=4.6, seed=412)
    # Gentle organic variation away from very top and very base
    amp = 0.72 * math.sin(t * math.pi)
    h = KOTH_HILL_TOP_Y - (KOTH_HILL_TOP_Y - KOTH_FLOOR_Y) * s + (n - 0.5) * amp
    return max(KOTH_FLOOR_Y, min(KOTH_HILL_TOP_Y - 1, int(round(h))))


def _is_cardinal_route(x: int, z: int) -> bool:
    dx, dz = x - KOTH_CX, z - KOTH_CZ
    if abs(dx) <= 2 and 12 <= abs(dz) <= 49:
        return True
    if abs(dz) <= 2 and 12 <= abs(dx) <= 49:
        return True
    return False


def _is_near_spawn_pad(x: int, z: int, margin: float = 4.5) -> bool:
    for sx, _, sz, _ in KOTH_SPAWNS.values():
        if math.hypot(x - sx, z - sz) <= margin:
            return True
    return False


def _battlefield_ground_y(x: int, z: int) -> int:
    """Smooth organic battlefield undulation strictly in Y=64..66 (zero boxy bumps)."""
    dx, dz = x - KOTH_CX, z - KOTH_CZ
    r = math.hypot(dx, dz)
    if r <= _HILL_TOP_R_MAX:
        return _hill_surface_y(dx, dz)
    if _is_on_bridge_deck(x, z):
        return KOTH_FLOOR_Y

    # Smooth distance-ramp attenuation around every gameplay feature so terrain
    # NEVER gets sliced off into sharp rectangular/circular plateaus!
    axis_fade = _smoothstep(4.5, 11.5, abs(dx)) * _smoothstep(4.5, 11.5, abs(dz))
    if axis_fade <= 0.0:
        return KOTH_FLOOR_Y

    pad_fade = 1.0
    for sx, _, sz, _ in KOTH_SPAWNS.values():
        pad_fade = min(pad_fade, _smoothstep(5.5, 12.0, math.hypot(x - sx, z - sz)))
    if pad_fade <= 0.0:
        return KOTH_FLOOR_Y

    ruin_fade = 1.0
    for rx, rz, _ in _RUIN_CENTERS:
        ruin_fade = min(ruin_fade, _smoothstep(6.0, 12.5, math.hypot(x - rx, z - rz)))
    if ruin_fade <= 0.0:
        return KOTH_FLOOR_Y

    theta = math.atan2(dz, dx)
    brook_fade = 1.0
    if (_BROOK_THETA_MIN - 0.16) <= theta <= (_BROOK_THETA_MAX + 0.16):
        bd = abs(r - _brook_center_radius(theta))
        brook_fade = _smoothstep(4.2, 9.8, bd)
    if brook_fade <= 0.0:
        return KOTH_FLOOR_Y

    wall_fade = _smoothstep(3.0, 10.5, _WALL_INNER_R - r)
    hill_fade = _smoothstep(_HILL_TOP_R_MAX + 1.0, _HILL_TOP_R_MAX + 8.5, r)

    # Low-frequency sweeping highland meadow swells
    n1 = blob_noise_3d_hash(x, 0, z, scale=18.0, seed=509)
    n2 = blob_noise_3d_hash(x, 1, z, scale=10.5, seed=719)
    v = n1 * 0.76 + n2 * 0.24
    swell = v * axis_fade * pad_fade * ruin_fade * brook_fade * hill_fade * wall_fade

    if r >= 40.0 and swell > 0.72:
        return KOTH_FLOOR_Y + 2  # Y=66 softly tucked inside outer diagonal tree pockets
    if swell > 0.50:
        return KOTH_FLOOR_Y + 1  # Y=65 gentle organic highland roll
    return KOTH_FLOOR_Y


def _place_foundation_column(world: SparseWorld, x: int, z: int, top_y: int, top_block: str, sub_block: str = "minecraft:dirt") -> None:
    """Fill solid terrain column from Y=60 up to top_y so nothing is ever hollow."""
    if top_y >= 60:
        for y in range(60, top_y - 2):
            world.set(x, y, z, "minecraft:stone")
        for y in range(max(60, top_y - 2), top_y):
            world.set(x, y, z, sub_block)
        world.set(x, top_y, z, top_block)


def _hill_slope_block(painter: MaterialPainter, x: int, y: int, z: int, dy_max: int) -> str:
    """Clean lush grass/moss flanks with cohesive mossy stone ONLY near upper collar & stair edges."""
    dx, dz = x - KOTH_CX, z - KOTH_CZ
    n = blob_noise_3d_hash(x, y, z, scale=5.2, seed=821)
    if y >= KOTH_HILL_TOP_Y - 1:
        # Upper ruined-keep stone retaining collar
        if n < 0.30:
            return "minecraft:mossy_cobblestone"
        if n < 0.58:
            return "minecraft:andesite"
        if n < 0.82:
            return "minecraft:stone_bricks"
        return "minecraft:cobblestone"
    # Cluster mossy stone softly right beside the 4 staircase/ramp curbs ONLY
    near_stair_edge = (abs(dx) <= 5 and abs(dz) >= 6) or (abs(dz) <= 5 and abs(dx) >= 6)
    if near_stair_edge:
        if n < 0.36:
            return "minecraft:mossy_cobblestone"
        if n < 0.56:
            return "minecraft:moss_block"
        if n < 0.72 and dy_max >= 2:
            return "minecraft:andesite"
        return "minecraft:grass_block"
    # Open stepped green hill flanks: pure lush grass + soft organic moss patches (ZERO gray confetti!)
    if n < 0.32:
        return "minecraft:moss_block"
    return "minecraft:grass_block"


def _trail_surface_block(x: int, z: int, cross_dist: float) -> str:
    """Smooth, organically blended worn dirt trail (no rigid angular L-shapes or hard stripes)."""
    n1 = blob_noise_3d_hash(x, 0, z, scale=7.6, seed=641)
    n2 = blob_noise_3d_hash(x, 1, z, scale=3.6, seed=677)
    n3 = blob_noise_3d_hash(x, 2, z, scale=2.2, seed=709)
    t = min(1.0, max(0.0, cross_dist / 2.4))
    # Gentle continuous center-biased falloff with multi-octave wobble
    v = 0.48 * n1 + 0.34 * n2 + 0.18 * n3 - 0.16 * (t * t)
    if v > 0.52:
        return "minecraft:dirt_path"
    if v > 0.27:
        return "minecraft:coarse_dirt"
    return "minecraft:rooted_dirt"


def _place_lantern_bollard(world: SparseWorld, x: int, base_y: int, z: int, wall_block: str = "minecraft:stone_brick_wall") -> None:
    """Low waist-high lantern bollard: 1-block wall post + standing lantern."""
    world.set(x, base_y, z, wall_block)
    world.set(x, base_y + 1, z, "minecraft:lantern[hanging=false]")
    for cy in range(base_y + 2, base_y + 5):
        world.set(x, cy, z, AIR)


def _build_capture_platform(world: SparseWorld, painter: MaterialPainter) -> None:
    """Flat 13x13 chamfered high-contrast capture zone at Y=70 with 4 corner beacon pillars."""
    # Solid platform & chamfered edge
    for dz in range(-KOTH_CAPTURE_HALF, KOTH_CAPTURE_HALF + 1):
        for dx in range(-KOTH_CAPTURE_HALF, KOTH_CAPTURE_HALF + 1):
            if not _in_capture_chamfer(dx, dz):
                continue
            wx, wz = KOTH_CX + dx, KOTH_CZ + dz
            # Solid keep masonry foundation below Y=70
            for y in range(60, KOTH_HILL_TOP_Y - 1):
                world.set(wx, y, wz, "minecraft:stone")
            world.set(wx, KOTH_HILL_TOP_Y - 1, wz, "minecraft:deepslate_bricks")

            adx, adz = abs(dx), abs(dz)
            # Crisp high-contrast competitive capture palette at exact Y=70
            if adx == 0 and adz == 0:
                surf = "minecraft:gold_block"
            elif (adx == 3 and adz == 0) or (adx == 0 and adz == 3):
                surf = "minecraft:gold_block"
            elif (adx <= 3 and adz == 0) or (adz <= 3 and adx == 0):
                surf = "minecraft:chiseled_stone_bricks"
            elif adx == 1 and adz == 1:
                surf = "minecraft:chiseled_stone_bricks"
            elif max(adx, adz) == 5:
                surf = "minecraft:red_terracotta"
            elif adx == 6 or adz == 6 or (adx + adz) == 10:
                surf = "minecraft:deepslate_bricks" if ((adx + adz) % 3 == 0) else "minecraft:polished_deepslate"
            elif adx == 4 and adz == 4:
                # Warm submerged golden corner grates flush at Y=70
                world.set(wx, KOTH_HILL_TOP_Y - 1, wz, "minecraft:ochre_froglight")
                surf = "minecraft:iron_trapdoor[facing=north,half=top,open=false,powered=false,waterlogged=false]"
            else:
                surf = "minecraft:polished_deepslate"

            world.set(wx, KOTH_HILL_TOP_Y, wz, surf)
            # Guarantee completely open headroom inside KOTH_CAPTURE_BOUNDS (Y=71..75+)
            for y in range(KOTH_HILL_TOP_Y + 1, KOTH_HILL_TOP_Y + 10):
                world.set(wx, y, wz, AIR)

    # 4 low waist-high corner beacon pillars hugging the chamfer outside KOTH_CAPTURE_BOUNDS
    # Positions (±7, ±7) sit cleanly outside X=226..238, Z=90..102 so Y=71..75 capture box is 100% open air!
    for sx in (-1, 1):
        for sz in (-1, 1):
            bx, bz = KOTH_CX + sx * 7, KOTH_CZ + sz * 7
            for y in range(60, KOTH_HILL_TOP_Y):
                world.set(bx, y, bz, painter.stone_wall_block(bx, y, bz, 63, KOTH_HILL_TOP_Y, damp=0.3))
            world.set(bx, KOTH_HILL_TOP_Y, bz, "minecraft:deepslate_bricks")
            _place_lantern_bollard(world, bx, KOTH_HILL_TOP_Y + 1, bz, "minecraft:stone_brick_wall")


def _build_hill_entry_routes(world: SparseWorld, painter: MaterialPainter) -> None:
    """4 balanced 5-wide sprintable routes climbing smoothly Y=64 -> Y=70 with zero jump needed."""
    # North & South carved stone-brick staircases (X=230..234)
    # 12 steps from outer edge (dist=18 -> Y=64 ground) up to platform lip (dist=6 -> Y=70)
    ns_spec = [
        # (abs_dz, block_y, is_stair)
        (17, 65, True),
        (16, 65, False),
        (15, 66, True),
        (14, 66, False),
        (13, 67, True),
        (12, 67, False),
        (11, 68, True),
        (10, 68, False),
        (9, 69, True),
        (8, 69, False),
        (7, 70, True),
    ]
    for sign_z, stair_facing in ((-1, "south"), (1, "north")):
        # Entry foot approach landing at abs_dz=18 (Y=64)
        az = KOTH_CZ + sign_z * 18
        for dx in range(-2, 3):
            wx = KOTH_CX + dx
            mat = "minecraft:polished_andesite" if abs(dx) <= 1 else "minecraft:stone_bricks"
            _place_foundation_column(world, wx, az, KOTH_FLOOR_Y, mat)
            for cy in range(KOTH_FLOOR_Y + 1, KOTH_FLOOR_Y + 7):
                world.set(wx, cy, az, AIR)

        for adz, by, is_stair in ns_spec:
            wz = KOTH_CZ + sign_z * adz
            for dx in range(-2, 3):
                wx = KOTH_CX + dx
                for fy in range(60, by):
                    world.set(wx, fy, wz, "minecraft:stone_bricks" if fy >= by - 1 else "minecraft:stone")
                if is_stair:
                    n = blob_noise_3d_hash(wx, by, wz, scale=4.0, seed=111)
                    st_name = "minecraft:mossy_stone_brick_stairs" if n < 0.2 else "minecraft:stone_brick_stairs"
                    world.set(wx, by, wz, f"{st_name}[facing={stair_facing},half=bottom,shape=straight]")
                else:
                    n = blob_noise_3d_hash(wx, by, wz, scale=3.8, seed=131)
                    mat = "minecraft:polished_andesite" if n < 0.65 else "minecraft:stone_bricks"
                    world.set(wx, by, wz, mat)
                for cy in range(by + 1, by + 7):
                    world.set(wx, cy, wz, AIR)

            # Low 1-block mossy curb borders at dx = ±3 (kept low for wide flanking!)
            for sdx in (-3, 3):
                cx = KOTH_CX + sdx
                curb_y = by - 1 if is_stair else by
                for fy in range(60, curb_y):
                    world.set(cx, fy, wz, "minecraft:stone")
                n = blob_noise_3d_hash(cx, curb_y, wz, scale=3.5, seed=211)
                cmat = "minecraft:mossy_stone_bricks" if n < 0.45 else "minecraft:stone_bricks"
                world.set(cx, curb_y, wz, cmat)
                world.set(cx, curb_y + 1, wz, "minecraft:stone_brick_slab[type=bottom]" if not is_stair else "minecraft:mossy_stone_brick_slab[type=bottom]")
                for cy in range(curb_y + 2, curb_y + 7):
                    world.set(cx, cy, wz, AIR)

        # Pair of low lantern bollards flanking stair foot
        for sdx in (-3, 3):
            lx = KOTH_CX + sdx
            _place_foundation_column(world, lx, az, KOTH_FLOOR_Y, "minecraft:mossy_stone_bricks")
            _place_lantern_bollard(world, lx, KOTH_FLOOR_Y + 1, az)

    # East & West natural weathered battle ramps (Z=94..98)
    for sign_x, stair_facing in ((-1, "east"), (1, "west")):
        ax = KOTH_CX + sign_x * 18
        for dz in range(-2, 3):
            wz = KOTH_CZ + dz
            n = blob_noise_3d_hash(ax, 0, wz, scale=3.8, seed=313)
            mat = "minecraft:cobblestone" if n < 0.35 else ("minecraft:coarse_dirt" if n < 0.7 else "minecraft:andesite")
            _place_foundation_column(world, ax, wz, KOTH_FLOOR_Y, mat)
            for cy in range(KOTH_FLOOR_Y + 1, KOTH_FLOOR_Y + 7):
                world.set(ax, cy, wz, AIR)

        for adx, by, is_stair in ns_spec:
            wx = KOTH_CX + sign_x * adx
            for dz in range(-2, 3):
                wz = KOTH_CZ + dz
                for fy in range(60, by):
                    world.set(wx, fy, wz, "minecraft:cobblestone" if fy >= by - 1 else "minecraft:stone")
                n = blob_noise_3d_hash(wx, by, wz, scale=3.6, seed=331)
                if is_stair:
                    if n < 0.30:
                        st_name = "minecraft:mossy_cobblestone_stairs"
                    elif n < 0.65:
                        st_name = "minecraft:cobblestone_stairs"
                    else:
                        st_name = "minecraft:andesite_stairs"
                    world.set(wx, by, wz, f"{st_name}[facing={stair_facing},half=bottom,shape=straight]")
                else:
                    if n < 0.36:
                        mat = "minecraft:coarse_dirt"
                    elif n < 0.68:
                        mat = "minecraft:cobblestone"
                    elif n < 0.85:
                        mat = "minecraft:mossy_cobblestone"
                    else:
                        mat = "minecraft:andesite"
                    world.set(wx, by, wz, mat)
                for cy in range(by + 1, by + 7):
                    world.set(wx, cy, wz, AIR)

            # Low mossy stone edge curbs
            for sdz in (-3, 3):
                cz = KOTH_CZ + sdz
                curb_y = by - 1 if is_stair else by
                for fy in range(60, curb_y):
                    world.set(wx, fy, cz, "minecraft:stone")
                n = blob_noise_3d_hash(wx, curb_y, cz, scale=3.5, seed=373)
                world.set(wx, curb_y, cz, "minecraft:mossy_cobblestone" if n < 0.5 else "minecraft:cobblestone")
                world.set(wx, curb_y + 1, cz, "minecraft:cobblestone_slab[type=bottom]" if is_stair else "minecraft:moss_carpet")
                for cy in range(curb_y + 2, curb_y + 7):
                    world.set(wx, cy, cz, AIR)

        # Pair of low lantern bollards flanking ramp foot
        for sdz in (-3, 3):
            lz = KOTH_CZ + sdz
            _place_foundation_column(world, ax, lz, KOTH_FLOOR_Y, "minecraft:mossy_cobblestone")
            _place_lantern_bollard(world, ax, KOTH_FLOOR_Y + 1, lz)


def _build_radial_trails(world: SparseWorld, painter: MaterialPainter) -> None:
    """Wide 5-block worn trails linking all 4 perimeter spawn pads straight to the hill routes."""
    for z in range(KOTH_CZ - 52, KOTH_CZ + 53):
        for x in range(KOTH_CX - 52, KOTH_CX + 53):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r < 18.5 or r > 52.0:
                continue
            if _is_near_spawn_pad(x, z, margin=2.6):
                continue
            if _is_on_bridge_deck(x, z):
                continue
            in_brook, _ = _is_in_brook(x, z)
            if in_brook:
                continue
            on_ns = abs(dx) <= 2
            on_ew = abs(dz) <= 2
            if not (on_ns or on_ew):
                # Soft feathered shoulder blending 1 block outside trail into meadow
                if abs(dx) == 3 or abs(dz) == 3:
                    n = blob_noise_3d_hash(x, 0, z, scale=4.2, seed=601)
                    n2 = blob_noise_3d_hash(x, 1, z, scale=2.3, seed=619)
                    mix = 0.6 * n + 0.4 * n2
                    if mix > 0.58:
                        world.set(x, KOTH_FLOOR_Y, z, "minecraft:coarse_dirt")
                    elif mix > 0.45:
                        world.set(x, KOTH_FLOOR_Y, z, "minecraft:moss_block")
                continue
            cross = abs(dx) if on_ns else abs(dz)
            mat = _trail_surface_block(x, z, float(cross))
            _place_foundation_column(world, x, z, KOTH_FLOOR_Y, mat)
            for cy in range(KOTH_FLOOR_Y + 1, KOTH_FLOOR_Y + 5):
                world.set(x, cy, z, AIR)


def _build_brook_and_bridges(world: SparseWorld) -> int:
    """Shallow 1-block-deep winding brook (Y=63 bed, Y=64 water) + crisp full 5-wide oak bridge."""
    water_count = 0
    for z in range(KOTH_CZ - 52, KOTH_CZ + 53):
        for x in range(KOTH_CX - 10, KOTH_CX + 53):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r > _WALL_INNER_R - 1.5 or _is_near_spawn_pad(x, z, margin=4.5):
                continue
            in_brook, bd = _is_in_brook(x, z)
            if in_brook:
                # Guaranteed solid stone under creek bed so zero gravel ever falls
                world.set(x, 62, z, "minecraft:stone")
                n = blob_noise_3d_hash(x, 63, z, scale=4.2, seed=911)
                bed = "minecraft:clay" if n < 0.25 else ("minecraft:mossy_cobblestone" if n < 0.55 else ("minecraft:cobblestone" if n < 0.80 else "minecraft:dirt"))
                world.set(x, 63, z, bed)
                world.set(x, 64, z, "minecraft:water[level=0]")
                for cy in range(65, 69):
                    world.set(x, cy, z, AIR)
                water_count += 1
            elif bd <= 3.3 and not _is_on_bridge_deck(x, z):
                # Subtle mossy creek bank transition
                n = blob_noise_3d_hash(x, 64, z, scale=3.8, seed=941)
                if n < 0.35:
                    world.set(x, 64, z, "minecraft:moss_block")
                elif n < 0.58:
                    world.set(x, 64, z, "minecraft:mossy_cobblestone")
                elif n < 0.72:
                    world.set(x, 64, z, "minecraft:coarse_dirt")

    # Crisp full 5-block-wide walkable oak bridge carrying East trail (Z=94..98, X=265..276)
    for x in range(265, 277):
        for z in range(94, 99):
            is_end = x in (265, 276)
            if is_end:
                # Smooth half-slab sprint ramp flush onto Y=64 trail!
                world.set(x, 64, z, "minecraft:oak_planks")
                world.set(x, 65, z, "minecraft:oak_slab[type=bottom]")
            else:
                # Cohesive 5-wide plank deck matching N/S/W routes identically
                world.set(x, 64, z, "minecraft:spruce_planks")
                n = blob_noise_3d_hash(x, 65, z, scale=4.2, seed=977)
                world.set(x, 65, z, "minecraft:oak_planks" if n < 0.72 else "minecraft:stripped_oak_log[axis=x]")
            # Clear full unobstructed bridge headspace
            for cy in range(66, 70):
                world.set(x, cy, z, AIR)

    # Outer spruce timber curb stringers, pilings & railings strictly OUTSIDE Z=94..98 (at Z=93, 99)
    for x in range(266, 276):
        for pz in (93, 99):
            if x in (266, 275):
                # Corner pier pilings down into creek bed + low lantern bollards
                for py in range(62, 65):
                    world.set(x, py, pz, "minecraft:spruce_log[axis=y]")
                world.set(x, 65, pz, "minecraft:spruce_planks")
                _place_lantern_bollard(world, x, 66, pz, "minecraft:spruce_fence")
            else:
                world.set(x, 65, pz, "minecraft:spruce_log[axis=x]")
                world.set(x, 66, pz, "minecraft:spruce_fence")
                for cy in range(67, 70):
                    world.set(x, cy, pz, AIR)

    # Occasional lily pads on still brook pockets away from the East bridge
    for z in range(KOTH_CZ - 48, KOTH_CZ + 49):
        for x in range(KOTH_CX + 8, KOTH_CX + 50):
            if _is_on_bridge_deck(x, z):
                continue
            if "water" in world.get(x, 64, z) and world.get(x, 65, z) == AIR:
                if blob_noise_3d_hash(x, 65, z, scale=3.1, seed=997) > 0.89:
                    world.set(x, 65, z, "minecraft:lily_pad")
    return water_count


def _build_ruined_cover_walls(world: SparseWorld, painter: MaterialPainter) -> None:
    """4 low open L-shaped ruined stone cover walls (max 2-3 blocks tall, ZERO roofs/dead ends)."""
    for rx, rz, quad in _RUIN_CENTERS:
        # Orient open mouth toward the central hill & perimeter so every side is passable!
        sx = -1 if "e" in quad else 1
        sz = -1 if "s" in quad else 1
        # Flagstone rubble apron flush at Y=64
        for dz in range(-4, 5):
            for dx in range(-4, 5):
                if abs(dx) + abs(dz) <= 5:
                    n = blob_noise_3d_hash(rx + dx, 64, rz + dz, scale=3.4, seed=401)
                    if n < 0.45:
                        mat = "minecraft:mossy_cobblestone" if n < 0.2 else "minecraft:cobblestone"
                    elif n < 0.65:
                        mat = "minecraft:coarse_dirt"
                    else:
                        continue
                    _place_foundation_column(world, rx + dx, rz + dz, KOTH_FLOOR_Y, mat)
                    for cy in range(65, 69):
                        world.set(rx + dx, cy, rz + dz, AIR)

        # Build broken L-shaped wall arms facing center (gap in corner? Keep solid 2-wide L + low break!)
        wall_blocks: List[Tuple[int, int, int]] = []
        # Arm A (along X, 5 blocks with stepped ruined heights 2..3)
        for i, h in enumerate((2, 3, 2, 1, 2)):
            wx = rx + sx * (i - 2)
            wz = rz - sz * 2
            wall_blocks.append((wx, wz, h))
        # Arm B (along Z, 4 blocks stepped)
        for i, h in enumerate((2, 1, 2, 1)):
            wx = rx - sx * 2
            wz = rz + sz * (i - 1)
            wall_blocks.append((wx, wz, h))

        for wx, wz, h in wall_blocks:
            _place_foundation_column(world, wx, wz, KOTH_FLOOR_Y, "minecraft:deepslate_bricks")
            for dy in range(1, h + 1):
                wy = KOTH_FLOOR_Y + dy
                if dy == h and h >= 2 and blob_noise_3d_hash(wx, wy, wz, scale=2.8, seed=443) < 0.48:
                    world.set(wx, wy, wz, "minecraft:stone_brick_wall")
                elif dy == h and h == 1:
                    world.set(wx, wy, wz, "minecraft:mossy_cobblestone_slab[type=bottom]")
                else:
                    world.set(wx, wy, wz, painter.stone_wall_block(wx, wy, wz, KOTH_FLOOR_Y, KOTH_FLOOR_Y + 3, damp=0.4))
            # Occasional fallen slab next to ruin
            for cy in range(KOTH_FLOOR_Y + h + 1, KOTH_FLOOR_Y + 5):
                world.set(wx, cy, wz, AIR)

        # Warm tactical lantern tucked on the low corner pier facing center
        lx, lz = rx - sx * 2, rz - sz * 2
        world.set(lx, KOTH_FLOOR_Y + 1, lz, "minecraft:mossy_stone_bricks")
        world.set(lx, KOTH_FLOOR_Y + 2, lz, "minecraft:lantern[hanging=false]")
        for cy in range(KOTH_FLOOR_Y + 3, KOTH_FLOOR_Y + 6):
            world.set(lx, cy, lz, AIR)


def _build_spawn_pads(world: SparseWorld) -> None:
    """4 clearly marked flush 5x5 event spawn pads with twin lantern bollards facing center."""
    for name, (sx, sy, sz, yaw) in KOTH_SPAWNS.items():
        pad_y = sy - 1  # Y=64
        for dz in range(-2, 3):
            for dx in range(-2, 3):
                wx, wz = sx + dx, sz + dz
                adx, adz = abs(dx), abs(dz)
                if adx == 0 and adz == 0:
                    mat = "minecraft:chiseled_stone_bricks"
                elif adx <= 1 and adz <= 1:
                    mat = "minecraft:smooth_stone"
                elif (adx == 2 and adz == 2):
                    mat = "minecraft:mossy_stone_bricks"
                else:
                    mat = "minecraft:stone_bricks"
                _place_foundation_column(world, wx, wz, pad_y, mat)
                for cy in range(pad_y + 1, pad_y + 6):
                    world.set(wx, cy, wz, AIR)

        # Direction vector toward central hill (KOTH_CX, KOTH_CZ)
        to_x = KOTH_CX - sx
        to_z = KOTH_CZ - sz
        ln = max(1.0, math.hypot(to_x, to_z))
        fx, fz = int(round(to_x / ln)), int(round(to_z / ln))
        px, pz = -fz, fx
        for side in (-3, 3):
            bx = sx + fx * 2 + px * side
            bz = sz + fz * 2 + pz * side
            _place_foundation_column(world, bx, bz, pad_y, "minecraft:stone_bricks")
            _place_lantern_bollard(world, bx, pad_y + 1, bz)


def _build_boulders_and_trees(world: SparseWorld, painter: MaterialPainter) -> Tuple[int, int]:
    """Low solid mossy rock outcrops (top <= Y=67) + 8 outer diagonal custom trees."""
    boulder_spots = [
        (KOTH_CX - 28, KOTH_CZ - 14, 1.9, 1001),
        (KOTH_CX - 14, KOTH_CZ - 28, 2.0, 1002),
        (KOTH_CX + 26, KOTH_CZ - 31, 1.8, 1003),
        (KOTH_CX + 15, KOTH_CZ - 25, 1.7, 1004),
        (KOTH_CX - 26, KOTH_CZ + 14, 2.1, 1005),
        (KOTH_CX - 15, KOTH_CZ + 28, 1.8, 1006),
        (KOTH_CX + 14, KOTH_CZ + 26, 1.9, 1007),
        (KOTH_CX + 28, KOTH_CZ + 16, 1.7, 1008),
        (KOTH_CX - 36, KOTH_CZ - 25, 2.0, 1009),
        (KOTH_CX - 35, KOTH_CZ + 24, 1.9, 1010),
    ]
    boulder_count = 0
    for bx, bz, rad, seed in boulder_spots:
        if _is_near_spawn_pad(bx, bz, margin=6.0):
            continue
        in_b, bd = _is_in_brook(bx, bz)
        if in_b or bd < 4.0:
            continue
        gy = world.find_ground(bx, bz, ignore_foliage=True) or KOTH_FLOOR_Y
        place_boulder(world, (bx, gy, bz), radius=min(rad, 2.1), seed=seed, painter=painter)
        # Strictly clamp rock outcrop tops to <= Y=67 to preserve open sightlines & fair high-ground
        ri = int(math.ceil(rad + 2.0))
        for wz in range(bz - ri, bz + ri + 1):
            for wx in range(bx - ri, bx + ri + 1):
                for wy in range(68, 74):
                    if world.get(wx, wy, wz) != AIR:
                        world.set(wx, wy, wz, AIR)
        boulder_count += 1

    # 8 outer-perimeter natural custom trees in the 4 diagonal quadrants (R=44..48)
    tree_specs = [
        # (angle_deg, radius, species, scale, seed)
        (-148.0, 46.0, "spruce", 0.78, 2001),
        (-126.0, 45.0, "oak",    0.78, 2002),
        (-54.0,  47.5, "spruce", 0.76, 2003),
        (-34.0,  48.0, "oak",    0.74, 2004),
        (34.0,   48.0, "oak",    0.74, 2005),
        (54.0,   47.5, "oak",    0.78, 2006),
        (126.0,  45.0, "oak",    0.76, 2007),
        (148.0,  46.0, "oak",    0.78, 2008),
    ]
    tree_count = 0
    for ang_deg, rad, sp, sc, seed in tree_specs:
        ang = math.radians(ang_deg)
        tx = int(round(KOTH_CX + rad * math.cos(ang)))
        tz = int(round(KOTH_CZ + rad * math.sin(ang)))
        gy = world.find_ground(tx, tz, ignore_foliage=True) or KOTH_FLOOR_Y
        place_custom_tree(world, (tx, gy, tz), species=sp, scale=sc, seed=seed)
        tree_count += 1

    # Ensure zero tree leaves hang over the fortified wall/barrier ring or block spawn pads
    x0, _, z0, x1, _, z1 = KOTH_ZONE_BBOX
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            r = math.hypot(x - KOTH_CX, z - KOTH_CZ)
            if r >= _WALL_INNER_R - 0.5:
                for y in range(65, 86):
                    st = world.get(x, y, z)
                    if "leaves" in st or "wood" in st or "log" in st:
                        world.set(x, y, z, AIR)
    return boulder_count, tree_count


def _build_ground_cover_and_lighting(world: SparseWorld) -> int:
    """Clustered wildflowers/grass/ferns strictly on grass/moss + buried mob-proof froglights."""
    flowers = (
        "minecraft:dandelion",
        "minecraft:poppy",
        "minecraft:oxeye_daisy",
        "minecraft:azure_bluet",
        "minecraft:cornflower",
    )
    for z in range(KOTH_CZ - 52, KOTH_CZ + 53):
        for x in range(KOTH_CX - 52, KOTH_CX + 53):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r < 16.0 or r > 52.0:
                continue
            if _is_cardinal_route(x, z) or _is_near_spawn_pad(x, z, margin=4.5):
                continue
            if _is_on_bridge_deck(x, z):
                continue
            gy = world.find_ground(x, z, ignore_foliage=True)
            if gy is None or gy > 66:
                continue
            top = world.get(x, gy, z).split("[", 1)[0]
            if top not in ("minecraft:grass_block", "minecraft:moss_block"):
                continue
            if world.get(x, gy + 1, z) != AIR:
                continue
            patch = blob_noise_3d_hash(x, 0, z, scale=6.2, seed=1201)
            detail = blob_noise_3d_hash(x, 1, z, scale=2.1, seed=1237)
            if patch > 0.62 and detail > 0.64:
                fi = int(blob_noise_3d_hash(x, 2, z, scale=8.5, seed=1297) * len(flowers)) % len(flowers)
                world.set(x, gy + 1, z, flowers[fi])
            elif patch > 0.50 and detail > 0.56:
                world.set(x, gy + 1, z, "minecraft:fern" if top == "minecraft:moss_block" else "minecraft:short_grass")

    # ~24 hidden ochre_froglight buried 1 block under moss_carpet for mob-proof illumination
    hidden_lights = 0
    for ring_r, count, offset_deg in ((22.0, 8, 22.5), (33.5, 8, 18.0), (45.0, 8, 0.0)):
        for i in range(count):
            ang = math.radians(offset_deg + i * (360.0 / count))
            lx = int(round(KOTH_CX + ring_r * math.cos(ang)))
            lz = int(round(KOTH_CZ + ring_r * math.sin(ang)))
            if _is_cardinal_route(lx, lz) or _is_near_spawn_pad(lx, lz, margin=4.5):
                continue
            in_b, bd = _is_in_brook(lx, lz)
            if in_b or bd < 3.0 or _is_on_bridge_deck(lx, lz):
                continue
            gy = world.find_ground(lx, lz, ignore_foliage=True)
            if gy is None or gy > 66:
                continue
            top = world.get(lx, gy, lz).split("[", 1)[0]
            if top not in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:coarse_dirt"):
                continue
            above = world.get(lx, gy + 1, lz)
            if above != AIR and not any(k in above for k in ("short_grass", "fern", "dandelion", "poppy", "daisy", "bluet", "cornflower")):
                continue
            world.set(lx, gy, lz, "minecraft:ochre_froglight")
            world.set(lx, gy + 1, lz, "minecraft:moss_carpet")
            hidden_lights += 1
    return hidden_lights


def _build_boundary_wall_and_west_approach(world: SparseWorld, painter: MaterialPainter) -> None:
    """Escape-proof fortified boundary ring (R=54..58) with barrier ring at Y=70..74 & West approach."""
    x0, _, z0, x1, _, z1 = KOTH_ZONE_BBOX
    # Continuous fortified circular wall + outer mossy earth embankment
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r < _WALL_INNER_R:
                continue
            if r <= _WALL_OUTER_R:
                # Solid crenellated masonry wall Y=64..69 (5 blocks above meadow!)
                for y in range(60, 64):
                    world.set(x, y, z, "minecraft:deepslate_bricks" if y == 63 else "minecraft:stone")
                for y in range(64, 70):
                    mat = painter.stone_wall_block(x, y, z, 63, 69, damp=0.36)
                    world.set(x, y, z, mat)
                # Subtle merlon/crenellation rim at Y=70 (outside player reach, visual craft!)
                ang_step = int(round((math.atan2(dz, dx) + math.pi) * 28.0))
                if r <= _WALL_INNER_R + 1.1 and (ang_step % 2 == 0):
                    world.set(x, 70, z, "minecraft:stone_brick_wall")
                else:
                    world.set(x, 70, z, "minecraft:stone_brick_slab[type=bottom]")
                # Continuous invisible barrier ring Y=70..74 (zero escape!)
                for by in range(70, 75):
                    cur = world.get(x, by, z)
                    if cur == AIR:
                        world.set(x, by, z, "minecraft:barrier")
                # Also overwrite slab/wall band outer edge with barrier at Y=70..74 so pearl/jump is 100% blocked
                if _WALL_INNER_R + 0.5 <= r <= _WALL_OUTER_R:
                    for by in range(71, 75):
                        world.set(x, by, z, "minecraft:barrier")
            elif r <= _EMBANK_OUTER_R:
                # Outer sloped highland mossy earth embankment tapering Y=67 -> 64
                t = (r - _WALL_OUTER_R) / (_EMBANK_OUTER_R - _WALL_OUTER_R)
                ey = max(KOTH_FLOOR_Y, int(round(67.0 - 3.0 * t)))
                n = blob_noise_3d_hash(x, ey, z, scale=3.8, seed=1409)
                top = "minecraft:moss_block" if n < 0.32 else ("minecraft:mossy_cobblestone" if (n > 0.78 and ey >= 66) else "minecraft:grass_block")
                _place_foundation_column(world, x, z, ey, top)

    # 8 modest watch-piers symmetrically around R=55.0 (offset 22.5° from cardinal sightlines)
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        wx = int(round(KOTH_CX + 55.0 * math.cos(ang)))
        wz = int(round(KOTH_CZ + 55.0 * math.sin(ang)))
        for dz in range(-1, 2):
            for dx in range(-1, 2):
                px, pz = wx + dx, wz + dz
                if not (x0 <= px <= x1 and z0 <= pz <= z1):
                    continue
                for y in range(64, 71):
                    if abs(dx) == 1 and abs(dz) == 1:
                        world.set(px, y, pz, "minecraft:deepslate_bricks" if y <= 65 else "minecraft:stone_bricks")
                    else:
                        world.set(px, y, pz, painter.stone_wall_block(px, y, pz, 64, 70, damp=0.25))
                if dx == 0 and dz == 0:
                    world.set(px, 71, pz, "minecraft:stone_brick_wall")
                    world.set(px, 72, pz, "minecraft:lantern[hanging=false]")
                else:
                    world.set(px, 71, pz, "minecraft:stone_brick_slab[type=bottom]")

    # Extra belt-and-suspenders barrier collar at exact Y=70..74 along R=54.6..55.4 (zero gaps)
    for deg10 in range(0, 3600, 3):
        ang = math.radians(deg10 / 10.0)
        for rr in (54.7, 55.3):
            bx = int(round(KOTH_CX + rr * math.cos(ang)))
            bz = int(round(KOTH_CZ + rr * math.sin(ang)))
            if x0 <= bx <= x1 and z0 <= bz <= z1:
                for by in range(65, 70):
                    if world.get(bx, by, bz) == AIR:
                        world.set(bx, by, bz, "minecraft:stone_bricks")
                for by in range(70, 75):
                    world.set(bx, by, bz, "minecraft:barrier")

    # Grand framed West Gatehouse archway (X=175..178, Z=93..99) with flush iron_bars
    # portcullis (X=176, Z=95..97, Y=65..68) + escape-proof barrier (X=175)
    for x in range(175, 179):
        for z in range(KOTH_CZ - 3, KOTH_CZ + 4):
            az = abs(z - KOTH_CZ)
            if az >= 2:
                # Heavy projecting stone-brick/deepslate framing piers (Z=93,94,98,99)
                for y in range(60, 64):
                    world.set(x, y, z, "minecraft:deepslate_bricks" if y == 63 else "minecraft:stone")
                for y in range(64, 72):
                    if y <= 65:
                        mat = "minecraft:deepslate_bricks"
                    elif y == 68 and x in (175, 178) and az == 3:
                        mat = "minecraft:chiseled_stone_bricks"
                    else:
                        mat = painter.stone_wall_block(x, y, z, 64, 71, damp=0.28)
                    world.set(x, y, z, mat)
                if az == 3 and x in (175, 178):
                    world.set(x, 72, z, "minecraft:stone_brick_wall")
                    world.set(x, 73, z, "minecraft:lantern[hanging=false]")
                elif x in (175, 178):
                    world.set(x, 72, z, "minecraft:stone_brick_slab[type=bottom]")
                else:
                    world.set(x, 72, z, "minecraft:barrier")
                if x in (176, 177):
                    for by in range(73, 75):
                        world.set(x, by, z, "minecraft:barrier")
            else:
                # Clear arched West opening (Z=95..97)
                for y in range(60, 64):
                    world.set(x, y, z, "minecraft:stone")
                world.set(x, 64, z, "minecraft:polished_deepslate" if x == 176 else "minecraft:stone_bricks")

                if x == 176:
                    # Unmistakable iron_bars portcullis flush inside the framed stone archway
                    for y in range(65, 69):
                        world.set(x, y, z, "minecraft:iron_bars")
                elif x == 175:
                    # Invisible escape-proof barrier flush behind portcullis
                    for y in range(65, 68):
                        world.set(x, y, z, "minecraft:barrier")
                    if az == 1:
                        facing = "north" if z < KOTH_CZ else "south"
                        world.set(x, 68, z, f"minecraft:stone_brick_stairs[facing={facing},half=top,shape=straight]")
                    else:
                        world.set(x, 68, z, "minecraft:barrier")
                elif x == 178:
                    # Inner archway framing stairs & warm hanging keystone lantern
                    for y in range(65, 68):
                        world.set(x, y, z, AIR)
                    if az == 1:
                        facing = "north" if z < KOTH_CZ else "south"
                        world.set(x, 68, z, f"minecraft:stone_brick_stairs[facing={facing},half=top,shape=straight]")
                    else:
                        world.set(x, 68, z, "minecraft:lantern[hanging=true]")
                else:
                    # Recessed shadow depth (X=177) between inner arch and portcullis
                    for y in range(65, 69):
                        world.set(x, y, z, AIR)

                # Solid stone-brick arch lintel (Y=69..71) + continuous barrier overhead
                world.set(x, 69, z, "minecraft:chiseled_stone_bricks" if az == 0 else "minecraft:stone_bricks")
                world.set(x, 70, z, "minecraft:stone_bricks" if x in (175, 178) else "minecraft:barrier")
                world.set(x, 71, z, "minecraft:stone_brick_slab[type=bottom]" if x in (175, 178) else "minecraft:barrier")
                for by in range(72, 75):
                    world.set(x, by, z, "minecraft:barrier")

    # Flush walkway apron linking West spawn pad (X=180) straight into West gatehouse arch (X=179)
    for z in range(KOTH_CZ - 2, KOTH_CZ + 3):
        mat = "minecraft:polished_andesite" if abs(z - KOTH_CZ) <= 1 else "minecraft:stone_bricks"
        _place_foundation_column(world, 179, z, KOTH_FLOOR_Y, mat)
        for cy in range(65, 70):
            world.set(179, cy, z, AIR)

    # Matching subtle recessed stone-brick alcove framing behind North, South & East spawn pads
    alcove_specs = (
        (0, -1, "west", "east"),   # KOTH_Spawn_N (back wall at Z=42)
        (0,  1, "west", "east"),   # KOTH_Spawn_S (back wall at Z=150)
        (1,  0, "north", "south"), # KOTH_Spawn_E (back wall at X=286)
    )
    for ox, oz, neg_face, pos_face in alcove_specs:
        px, pz = -oz, ox
        # Ensure perpendicular axis points positively along +X (for N/S) or +Z (for E)
        if px < 0 or pz < 0:
            px, pz = -px, -pz
        for across in range(-3, 4):
            aa = abs(across)
            # Connect pad back edge (d=52) smoothly into alcove threshold (d=53)
            if aa <= 2:
                wx = KOTH_CX + ox * 53 + px * across
                wz = KOTH_CZ + oz * 53 + pz * across
                mat = "minecraft:polished_andesite" if aa <= 1 else "minecraft:stone_bricks"
                _place_foundation_column(world, wx, wz, KOTH_FLOOR_Y, mat)
                for cy in range(65, 70):
                    world.set(wx, cy, wz, AIR)

            if aa == 3:
                # Subtle flanking buttress pilasters at d=53..54
                for d in (53, 54):
                    wx = KOTH_CX + ox * d + px * across
                    wz = KOTH_CZ + oz * d + pz * across
                    for y in range(64, 70):
                        if y <= 65:
                            mat = "minecraft:deepslate_bricks"
                        elif y == 68 and d == 53:
                            mat = "minecraft:chiseled_stone_bricks"
                        else:
                            mat = painter.stone_wall_block(wx, y, wz, 64, 69, damp=0.25)
                        world.set(wx, y, wz, mat)
                    world.set(wx, 70, wz, "minecraft:stone_brick_slab[type=bottom]" if d == 53 else "minecraft:barrier")
                    for by in range(71, 75):
                        world.set(wx, by, wz, "minecraft:barrier")
            elif aa == 2:
                # Recessed alcove side jambs at d=54
                wx = KOTH_CX + ox * 54 + px * across
                wz = KOTH_CZ + oz * 54 + pz * across
                world.set(wx, 64, wz, "minecraft:deepslate_bricks")
                for y in range(65, 70):
                    world.set(wx, y, wz, "minecraft:stone_bricks")
                world.set(wx, 70, wz, "minecraft:stone_brick_slab[type=bottom]")
                for by in range(71, 75):
                    world.set(wx, by, wz, "minecraft:barrier")
            else:
                # Recessed arched shadow bay at d=54 (across = -1, 0, +1)
                wx = KOTH_CX + ox * 54 + px * across
                wz = KOTH_CZ + oz * 54 + pz * across
                world.set(wx, 64, wz, "minecraft:polished_deepslate")
                for y in range(65, 68):
                    world.set(wx, y, wz, AIR)
                if across == -1:
                    world.set(wx, 68, wz, f"minecraft:stone_brick_stairs[facing={neg_face},half=top,shape=straight]")
                elif across == 1:
                    world.set(wx, 68, wz, f"minecraft:stone_brick_stairs[facing={pos_face},half=top,shape=straight]")
                else:
                    world.set(wx, 68, wz, "minecraft:lantern[hanging=true]")
                world.set(wx, 69, wz, "minecraft:chiseled_stone_bricks" if aa == 0 else "minecraft:stone_bricks")
                world.set(wx, 70, wz, "minecraft:stone_brick_slab[type=bottom]")
                for by in range(71, 75):
                    world.set(wx, by, wz, "minecraft:barrier")

            # Solid escape-proof curtain wall backing at d=55..56 behind the entire alcove
            for d in (55, 56):
                bx = KOTH_CX + ox * d + px * across
                bz = KOTH_CZ + oz * d + pz * across
                for y in range(60, 64):
                    world.set(bx, y, bz, "minecraft:deepslate_bricks" if y == 63 else "minecraft:stone")
                for y in range(64, 70):
                    if d == 55 and y == 67 and aa == 0:
                        mat = "minecraft:chiseled_stone_bricks"
                    elif y <= 65:
                        mat = "minecraft:deepslate_bricks"
                    else:
                        mat = painter.stone_wall_block(bx, y, bz, 64, 69, damp=0.30)
                    world.set(bx, y, bz, mat)
                for by in range(70, 75):
                    world.set(bx, by, bz, "minecraft:barrier")

    # Clean short approach road outside West gate (X=156..174, Z=94..98) with neat continuous curbing
    for x in range(156, 175):
        for z in range(94, 99):
            mat = _trail_surface_block(x, z, float(abs(z - 96)))
            _place_foundation_column(world, x, z, KOTH_FLOOR_Y, mat)
            for cy in range(65, 69):
                world.set(x, cy, z, AIR)
        # Continuous neat stone-brick curbing along both road edges (Z=93, 99)
        for cz in (93, 99):
            n = blob_noise_3d_hash(x, 0, cz, scale=5.5, seed=1511)
            base_mat = "minecraft:mossy_stone_bricks" if n < 0.25 else "minecraft:stone_bricks"
            slab_mat = "minecraft:mossy_stone_brick_slab[type=bottom]" if n < 0.25 else "minecraft:stone_brick_slab[type=bottom]"
            _place_foundation_column(world, x, cz, KOTH_FLOOR_Y, base_mat)
            world.set(x, KOTH_FLOOR_Y + 1, cz, slab_mat)
            for cy in range(66, 69):
                world.set(x, cy, cz, AIR)
    for cz in (93, 99):
        _place_foundation_column(world, 168, cz, KOTH_FLOOR_Y, "minecraft:stone_bricks")
        _place_lantern_bollard(world, 168, KOTH_FLOOR_Y + 1, cz)


def build_koth_arena(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the 116x116 competitive Highland Ruined Keep KOTH Event Arena."""
    x0, y0, z0, x1, y1, z1 = KOTH_ZONE_BBOX

    # 1. Clear airspace above base ground inside KOTH sector for deterministic idempotency
    world.fill_box(x0, KOTH_FLOOR_Y + 1, z0, x1, y1, z1, AIR)

    # 2. Lay down smooth central hill mound (R<=15.5, Y=64..70) + gentle outer battlefield (Y=64..66)
    for z in range(z0, z1 + 1):
        for x in range(x0, x1 + 1):
            dx, dz = x - KOTH_CX, z - KOTH_CZ
            r = math.hypot(dx, dz)
            if r >= _WALL_INNER_R:
                continue
            gy = _battlefield_ground_y(x, z)
            if r <= _HILL_TOP_R_MAX and not _in_capture_chamfer(dx, dz):
                # Measure local height drop to paint steep ribs with mossy stone/andesite
                nb_min = min(
                    _hill_surface_y(dx + 1, dz),
                    _hill_surface_y(dx - 1, dz),
                    _hill_surface_y(dx, dz + 1),
                    _hill_surface_y(dx, dz - 1),
                )
                top_mat = _hill_slope_block(painter, x, gy, z, gy - nb_min)
                sub_mat = "minecraft:stone" if "stone" in top_mat or "andesite" in top_mat else "minecraft:dirt"
                _place_foundation_column(world, x, z, gy, top_mat, sub_block=sub_mat)
            else:
                n = blob_noise_3d_hash(x, 0, z, scale=6.8, seed=557)
                top_mat = "minecraft:moss_block" if n < 0.24 else "minecraft:grass_block"
                _place_foundation_column(world, x, z, gy, top_mat)

    # 3. High-contrast flat 13x13 chamfered Capture Platform (Y=70) + 4 corner beacon pillars
    _build_capture_platform(world, painter)

    # 4. 4 balanced 5-wide sprintable entry routes onto the hill
    _build_hill_entry_routes(world, painter)

    # 5. Radial worn trails connecting spawn pads to hill routes
    _build_radial_trails(world, painter)

    # 6. Shallow ornamental brook (Y=63 bed, Y=64 water) + 2 flat 5-wide oak bridges
    water_blocks = _build_brook_and_bridges(world)

    # 7. 4 low open ruined stone wall cover structures (no roofs, no camping rooms)
    _build_ruined_cover_walls(world, painter)

    # 8. 4 clearly marked perimeter spawn pads at exact KOTH_SPAWNS
    _build_spawn_pads(world)

    # 9. Low mossy rock outcrops (top <= Y=67) + 8 outer diagonal custom trees
    boulders, trees = _build_boulders_and_trees(world, painter)

    # 10. Clustered wildflowers/ferns + buried mob-proof ochre_froglight under moss_carpet
    hidden_lights = _build_ground_cover_and_lighting(world)

    # 11. Escape-proof fortified circular wall (R=54..58) + barrier ring Y=70..74 + West approach
    _build_boundary_wall_and_west_approach(world, painter)

    # 12. Solve connected/directional blockstates (stairs, walls, fences, bars, lanterns)
    solve_stats = solve_blockstates(world, KOTH_ZONE_BBOX, compact=False)
    solve_blockstates(world, (156, 62, 92, 176, 74, 100), compact=False)

    barriers_placed = sum(
        1 for _, _, _, st in world.iter_region_voxels(KOTH_ZONE_BBOX)
        if st.split("[", 1)[0] == "minecraft:barrier"
    )

    # 13. Register semantic zones & validated markers
    world.add_zone(
        "KOTH_Arena",
        "koth_arena",
        KOTH_ZONE_BBOX,
        {"theme": "highland_ruined_keep", "center": [KOTH_CX, KOTH_FLOOR_Y, KOTH_CZ], "radius": KOTH_ARENA_RADIUS},
    )
    world.add_zone(
        "KOTH_Capture_Zone",
        "koth_capture",
        KOTH_CAPTURE_BOUNDS,
        {"platform_y": KOTH_HILL_TOP_Y, "size": "13x13_chamfered"},
    )

    marker_warnings: List[str] = []
    res_cap = world.add_marker(
        Marker(
            name="KOTH_Capture_Center",
            kind="koth_capture",
            pos=KOTH_CAPTURE_CENTER,
            anchor_mode="standing_air",
            bounds=KOTH_CAPTURE_BOUNDS,
            facing_yaw=0.0,
            metadata={"platform_y": KOTH_HILL_TOP_Y},
        ),
        validate=True,
    )
    marker_warnings.extend(res_cap.get("warnings", []))

    for sp_name, (sx, sy, sz, yaw) in KOTH_SPAWNS.items():
        res_sp = world.add_marker(
            Marker(
                name=sp_name,
                kind="spawn",
                pos=(sx, sy, sz),
                anchor_mode="standing_air",
                facing_yaw=yaw,
                metadata={"arena": "KOTH_Arena"},
            ),
            validate=True,
        )
        marker_warnings.extend(res_sp.get("warnings", []))

    return {
        "zone": "KOTH_Arena",
        "center": [KOTH_CX, KOTH_FLOOR_Y, KOTH_CZ],
        "hill_top_y": KOTH_HILL_TOP_Y,
        "capture_bounds": list(KOTH_CAPTURE_BOUNDS),
        "boulders": boulders,
        "trees": trees,
        "brook_water_blocks": water_blocks,
        "hidden_froglights": hidden_lights,
        "barriers_placed": barriers_placed,
        "markers": 1 + len(KOTH_SPAWNS),
        "marker_warnings": marker_warnings,
        "blockstate_updates": solve_stats.get("updated", 0),
    }
