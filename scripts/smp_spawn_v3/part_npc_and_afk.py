"""Suncrest Grove SMP Spawn v3 — Curved 5-Bay Copper & Oak NPC Garden Cloister
& Circular Sunken SW AFK Spring Amphitheater.

Designed 100% fresh from scripts/smp_spawn_v3/config.py with sunlit modern survival
palette: smooth_sandstone, calcite, smooth_stone, stone_bricks, mossy_stone_bricks,
oak_planks, birch_planks, stripped_oak_log, weathered_cut_copper & oxidized_cut_copper.

Exports:
    - build_npc_area(world, painter) -> dict
    - build_afk_pit(world, painter) -> dict
"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    AFK_BOUNDS,
    AFK_CX,
    AFK_CZ,
    AFK_FLOOR_Y,
    AFK_FOUNDATION_Y,
    AFK_INNER_RADIUS,
    AFK_MARKER_POS,
    AFK_MARKER_YAW,
    AFK_OUTER_RADIUS,
    AFK_POND_RADIUS,
    AFK_RIM_Y,
    AFK_ZONE_BBOX,
    NPC_DAIS_Y,
    NPC_FOUNDATION_Y,
    NPC_SLOTS,
    NPC_WALKWAY_Y,
    NPC_ZONE_BBOX,
    PLAZA_CX,
    PLAZA_CZ,
    PLAZA_Y,
)

# ---------------------------------------------------------------------------
# Bay metadata aligned 1:1 with NPC_SLOTS in config.py
# ---------------------------------------------------------------------------
_NPC_ARC_CX = 80.0
_NPC_ARC_CZ = 72.0

_NPC_BAY_THEMES: Tuple[Tuple[str, str, int], ...] = (
    # (accent_terracotta, potted_flower, roof_tier_offset)
    ("minecraft:cyan_terracotta", "minecraft:potted_cornflower", 0),
    ("minecraft:light_blue_terracotta", "minecraft:potted_allium", 1),
    ("minecraft:lime_terracotta", "minecraft:potted_oxeye_daisy", 2),
    ("minecraft:orange_terracotta", "minecraft:potted_poppy", 1),
    ("minecraft:magenta_terracotta", "minecraft:potted_blue_orchid", 0),
)

# Colonnade posts strictly BETWEEN bays + outer flanks (100% open sightlines to (80, 80))
# Angles relative to (_NPC_ARC_CX, _NPC_ARC_CZ), 0° = due North (-Z)
_FRONT_COLUMNS: Tuple[Tuple[int, int, int], ...] = (
    # (x, z, top_log_y) — resting on smooth_sandstone plinth at Y=68
    (66, 57, 71),  # West outer flank (left of NPC_1)
    (72, 54, 72),  # Between NPC_1 & NPC_2
    (77, 53, 73),  # Left hero column (between NPC_2 & NPC_3)
    (83, 53, 73),  # Right hero column (between NPC_3 & NPC_4)
    (88, 54, 72),  # Between NPC_4 & NPC_5
    (94, 57, 71),  # East outer flank (right of NPC_5)
)


def _ang_from_arc_deg(x: float, z: float) -> float:
    """Angle in degrees from (_NPC_ARC_CX, _NPC_ARC_CZ): 0° = North (-Z), - West, + East."""
    return math.degrees(math.atan2(x - _NPC_ARC_CX, _NPC_ARC_CZ - z))


def _cardinal_toward(dx: float, dz: float) -> str:
    """Closest cardinal facing direction along vector (dx, dz)."""
    if abs(dx) >= abs(dz):
        return "east" if dx >= 0 else "west"
    return "south" if dz >= 0 else "north"


def _foundation_stone(x: int, y: int, z: int, seed: int) -> str:
    n = blob_noise_3d_hash(x, y, z, scale=5.0, seed=seed)
    if n < 0.25:
        return "minecraft:mossy_cobblestone"
    if n < 0.62:
        return "minecraft:stone_bricks"
    return "minecraft:stone"


def _terrace_wall_block(x: int, y: int, z: int, base_y: int, top_y: int, seed: int) -> str:
    """Warm sunlit sandstone + mossy stone brick blend (no dark deepslate dungeon look)."""
    span = max(1, top_y - base_y)
    h_frac = (y - base_y) / span
    n = blob_noise_3d_hash(x, y, z, scale=4.2, seed=seed)
    if h_frac < 0.30:
        if n < 0.42:
            return "minecraft:mossy_stone_bricks"
        if n < 0.72:
            return "minecraft:stone_bricks"
        return "minecraft:mossy_cobblestone"
    if h_frac < 0.70:
        if n < 0.28:
            return "minecraft:mossy_stone_bricks"
        if n < 0.62:
            return "minecraft:stone_bricks"
        return "minecraft:smooth_sandstone"
    return "minecraft:smooth_sandstone" if n < 0.68 else "minecraft:calcite"


def _copper_roof_mat(x: int, y: int, z: int, dr_abs: float, seed: int) -> str:
    """Organic patina blend of weathered, oxidized, and sunlit exposed copper."""
    n = blob_noise_3d_hash(x, y, z, scale=4.6, seed=seed)
    if dr_abs < 0.9:
        # Crest highlights lean oxidized verdigris
        return "minecraft:oxidized_cut_copper" if n < 0.55 else "minecraft:weathered_cut_copper"
    if n < 0.24:
        return "minecraft:oxidized_cut_copper"
    if n < 0.80:
        return "minecraft:weathered_cut_copper"
    if n < 0.93:
        return "minecraft:exposed_cut_copper"
    return "minecraft:cut_copper"


def _to_slab(base: str, slab_type: str = "bottom") -> str:
    return f"{base}_slab[type={slab_type}]"


def _to_stairs(base: str, facing: str, half: str = "bottom") -> str:
    return f"{base}_stairs[facing={facing},half={half}]"


# ===========================================================================
# 1. Curved 5-Bay Weathered Copper & Oak NPC Garden Cloister
# ===========================================================================
def build_npc_area(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the sunlit curved 5-bay copper & oak NPC Garden Cloister along the North crescent."""
    x0, y0, z0, x1, y1, z1 = NPC_ZONE_BBOX
    seed = painter.seed + 307

    # Precompute bay centers and angles for harmonic roof scallops & rear accent inlays
    bay_info: List[Tuple[str, int, int, int, float, float, str, str, int]] = []
    for idx, (name, nx, ny, nz, yaw) in enumerate(NPC_SLOTS):
        accent, flower, tier = _NPC_BAY_THEMES[idx]
        ang = _ang_from_arc_deg(nx, nz)
        bay_info.append((name, nx, ny, nz, yaw, ang, accent, flower, tier))

    # 1) Clear airspace inside cloister footprint & lay solid curved foundation + terrace floor
    terrace_front_r = 15.6
    terrace_back_r = 25.4
    arc_half_deg = 44.5

    terrace_cells: Set[Tuple[int, int]] = set()
    apron_cells: Set[Tuple[int, int]] = set()

    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            in_bounds_pad = (x0 + 1 <= x <= x1 - 1) and (z0 + 1 <= z <= z1)
            if not in_bounds_pad or abs(ang) > arc_half_deg + 4.0:
                continue

            if terrace_front_r <= r_arc <= terrace_back_r and abs(ang) <= arc_half_deg:
                terrace_cells.add((x, z))
            elif 9.0 <= r_arc < terrace_front_r and abs(ang) <= arc_half_deg + 3.0:
                # Sunlit apron connecting seamlessly onto circular plaza North edge (Y=66)
                apron_cells.add((x, z))

    # Solid foundation + clearing above floor for both apron and terrace
    for x, z in apron_cells:
        for y in range(NPC_FOUNDATION_Y, PLAZA_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed))
        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        n = blob_noise_3d_hash(x, PLAZA_Y, z, scale=4.5, seed=seed + 11)
        if r_arc >= terrace_front_r - 1.2:
            mat = "minecraft:calcite" if n < 0.58 else "minecraft:smooth_sandstone"
        else:
            mat = "minecraft:smooth_sandstone" if n < 0.65 else "minecraft:calcite"
        world.set(x, PLAZA_Y, z, mat)
        for y in range(PLAZA_Y + 1, y1 + 1):
            world.set(x, y, z, AIR)

    for x, z in terrace_cells:
        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed))
        for y in range(NPC_WALKWAY_Y + 1, y1 + 1):
            world.set(x, y, z, AIR)

        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        ang = _ang_from_arc_deg(x, z)
        n = blob_noise_3d_hash(x, NPC_WALKWAY_Y, z, scale=4.2, seed=seed + 23)

        # Warm curved banding: stone_bricks rim -> smooth_sandstone + calcite ribbon -> birch_planks interior
        if r_arc < terrace_front_r + 1.0 or r_arc > terrace_back_r - 1.2 or abs(ang) > arc_half_deg - 1.4:
            mat = "minecraft:mossy_stone_bricks" if n < 0.24 else "minecraft:stone_bricks"
        elif 17.6 <= r_arc < 18.6:
            mat = "minecraft:calcite" if n < 0.72 else "minecraft:smooth_sandstone"
        elif r_arc < 20.1:
            mat = "minecraft:smooth_sandstone" if n < 0.78 else "minecraft:calcite"
        else:
            mat = "minecraft:birch_planks" if n < 0.76 else "minecraft:oak_planks"
        world.set(x, NPC_WALKWAY_Y, z, mat)

    # Ensure the transition apron between the circular plaza and Cloister stairs (Z=59..63) has ZERO dirt/grass lip
    for x in range(66, 95):
        for z in range(59, 64):
            if (x, z) not in terrace_cells and math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ) <= terrace_front_r - 0.1:
                if world.get(x, PLAZA_Y, z) in ("minecraft:dirt", "minecraft:grass_block", "minecraft:grass_block[snowy=false]"):
                    world.set(x, PLAZA_Y, z, "minecraft:calcite" if x == 80 else "minecraft:smooth_sandstone")
                if world.get(x, NPC_WALKWAY_Y, z) in ("minecraft:dirt", "minecraft:grass_block", "minecraft:grass_block[snowy=false]"):
                    world.set(x, NPC_WALKWAY_Y, z, AIR)

    # Line outer apron side flanks cleanly with smooth_sandstone retaining walls so zero raw dirt cuts in!
    for x, z in sorted(apron_cells):
        for dx, dz in ((-1, 0), (1, 0)):
            nx, nz = x + dx, z + dz
            if (nx, nz) not in apron_cells and (nx, nz) not in terrace_cells:
                if world.get(nx, PLAZA_Y + 1, nz) in ("minecraft:grass_block", "minecraft:grass_block[snowy=false]", "minecraft:dirt"):
                    world.set(nx, PLAZA_Y, nz, "minecraft:stone_bricks")
                    world.set(nx, PLAZA_Y + 1, nz, "minecraft:smooth_sandstone")

    # 2) Grand curved staircase along the front edge of the Y=67 terrace stepping down to Y=66 apron
    stair_cells: List[Tuple[int, int]] = []
    for x, z in sorted(terrace_cells):
        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        if r_arc >= terrace_front_r + 1.05:
            continue
        # Only place stairs on edge cells adjacent to the lower apron (or south of terrace)
        has_lower_adj = any((x + dx, z + dz) in apron_cells for dx, dz in ((0, 1), (-1, 0), (1, 0), (0, -1)))
        if not has_lower_adj:
            continue
        ang = _ang_from_arc_deg(x, z)
        # Keep short solid cheek piers at the very far West/East outer wing ends
        if abs(ang) > 40.0:
            continue
        dx_in = _NPC_ARC_CX - x
        dz_in = _NPC_ARC_CZ - z
        # Stair high side points radially North/back toward the cloister (opposite of toward-plaza)
        facing = _cardinal_toward(-dx_in, -dz_in)
        if facing == "south":
            facing = "north"
        stair_base = "minecraft:smooth_sandstone" if abs(ang) < 28.0 else "minecraft:stone_brick"
        world.set(x, NPC_WALKWAY_Y, z, f"{stair_base}_stairs[facing={facing},half=bottom]")
        stair_cells.append((x, z))

    # Flanking grounded lantern bollards at the two outer ends of the grand curved staircase
    bollard_positions: List[Tuple[int, int]] = []
    for target_ang in (-41.5, 41.5):
        rad = math.radians(target_ang)
        bx = int(round(_NPC_ARC_CX + 16.0 * math.sin(rad)))
        bz = int(round(_NPC_ARC_CZ - 16.0 * math.cos(rad)))
        bx = max(x0 + 1, min(x1 - 1, bx))
        bz = max(z0 + 1, min(z1, bz))
        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y + 1):
            world.set(bx, y, bz, "minecraft:stone_bricks" if y < NPC_WALKWAY_Y else "minecraft:smooth_sandstone")
        world.set(bx, NPC_WALKWAY_Y + 1, bz, "minecraft:chiseled_sandstone")
        world.set(bx, NPC_WALKWAY_Y + 2, bz, "minecraft:lantern[hanging=false]")
        bollard_positions.append((bx, bz))

    # 3) Curved retaining back wall with unique bay terracotta inlays & framed garden lattice windows
    back_wall_cells: Set[Tuple[int, int]] = set()
    for x in range(x0 + 1, x1):
        for z in range(z0 + 1, z1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if 24.0 <= r_arc <= 25.35 and abs(ang) <= arc_half_deg:
                back_wall_cells.add((x, z))

    # Identify nearest bay for every back wall column
    def _nearest_bay(ang: float) -> Tuple[float, Tuple[str, int, int, int, float, float, str, str, int]]:
        best = bay_info[0]
        best_d = abs(ang - best[5])
        for bi in bay_info[1:]:
            d = abs(ang - bi[5])
            if d < best_d:
                best = bi
                best_d = d
        return best_d, best

    # Also locate rear pilaster angles aligned with front columns
    col_angles = [_ang_from_arc_deg(cx, cz) for cx, cz, _ in _FRONT_COLUMNS]

    for x, z in sorted(back_wall_cells):
        ang = _ang_from_arc_deg(x, z)
        d_bay, bi = _nearest_bay(ang)
        _, _, _, _, _, _, accent, _, tier = bi
        wall_top = 72 + (1 if tier == 2 else 0)
        d_col = min(abs(ang - ca) for ca in col_angles)

        # Grounded plinth foundation
        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed + 5))

        # Retaining dado base (Y=67..68) always solid stone/sandstone
        world.set(x, NPC_WALKWAY_Y, z, "minecraft:stone_bricks")
        world.set(x, NPC_DAIS_Y, z, _terrace_wall_block(x, NPC_DAIS_Y, z, NPC_WALKWAY_Y, wall_top, seed + 19))

        # Wall body Y=69..wall_top
        is_pilaster = d_col < 1.9 or abs(ang) > arc_half_deg - 2.0
        is_center_inlay = d_bay < 2.2
        is_window = (3.4 <= d_bay <= 6.2) and (d_col >= 2.2)

        for y in range(NPC_DAIS_Y + 1, wall_top + 1):
            if is_pilaster:
                world.set(x, y, z, "minecraft:stripped_oak_log[axis=y]")
            elif y == wall_top:
                world.set(x, y, z, "minecraft:oak_planks")
            elif is_center_inlay:
                if y == NPC_DAIS_Y + 1:
                    world.set(x, y, z, accent)
                elif y == NPC_DAIS_Y + 2:
                    world.set(x, y, z, "minecraft:calcite" if d_bay > 1.2 else accent)
                else:
                    world.set(x, y, z, accent)
            elif is_window and NPC_DAIS_Y + 1 <= y <= wall_top - 1:
                # Framed garden lattice window looking onto lush trees planted behind!
                world.set(x, y, z, "minecraft:glass_pane")
            else:
                world.set(x, y, z, _terrace_wall_block(x, y, z, NPC_WALKWAY_Y, wall_top, seed + 31))

        # Subtle oak windowsill ledge under lattice windows (solid support below)
        if is_window:
            world.set(x, NPC_DAIS_Y, z, "minecraft:oak_planks")

    # 4) 5 Individual Raised +1 Podium Dais (Y=68, standing air Y=69) + Front Steps + Potted Flower Accents
    bay_centers_set: Set[Tuple[int, int]] = set()
    podium_blocks: Set[Tuple[int, int]] = set()
    for name, nx, ny, nz, yaw, ang, accent, flower, tier in bay_info:
        bay_centers_set.add((nx, nz))
        # Ensure 3x3 solid podium at Y=68 (foundation already grounded below)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                px, pz = nx + dx, nz + dz
                podium_blocks.add((px, pz))
                world.set(px, NPC_WALKWAY_Y, pz, "minecraft:smooth_sandstone")
                if dx == 0 and dz == 0:
                    tile = "minecraft:chiseled_sandstone"
                elif dx == 0 or dz == 0:
                    tile = "minecraft:calcite"
                else:
                    tile = "minecraft:smooth_sandstone"
                world.set(px, NPC_DAIS_Y, pz, tile)
                # Ensure crisp 3+ blocks standing headroom directly over every podium tile
                for cy in (ny, ny + 1, ny + 2):
                    world.set(px, cy, pz, AIR)

        # Subtle front approach step(s) facing courtyard so walking up is effortless
        step_x_offsets = (-1, 0, 1) if tier == 2 else (0,)
        for sdx in step_x_offsets:
            sx, sz = nx + sdx, nz + 2
            # Do not overwrite front colonnade columns
            if any((sx, sz) == (cx, cz) for cx, cz, _ in _FRONT_COLUMNS):
                continue
            world.set(sx, NPC_DAIS_Y, sz, "minecraft:smooth_sandstone_stairs[facing=north,half=bottom]")
            for cy in (ny, ny + 1):
                world.set(sx, cy, sz, AIR)

        # Flush accent trim bar at rear edge of podium (just behind NPC, still inside wall)
        rad = math.radians(ang)
        rx = int(round(_NPC_ARC_CX + 23.2 * math.sin(rad)))
        rz = int(round(_NPC_ARC_CZ - 23.2 * math.cos(rad)))
        if (rx, rz) not in podium_blocks and (rx, rz) not in back_wall_cells:
            world.set(rx, NPC_WALKWAY_Y, rz, "minecraft:smooth_sandstone")
            world.set(rx, NPC_DAIS_Y, rz, accent)

    # 5) Front Colonnade Columns strictly BETWEEN bays + Structural Tie-Beams + Potted Flower Plinths
    column_tops: List[Tuple[int, int, int]] = []
    for idx, (cx, cz, top_y) in enumerate(_FRONT_COLUMNS):
        is_hero_col = idx in (2, 3)
        # Solid ground under plinth
        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y + 1):
            world.set(cx, y, cz, "minecraft:stone_bricks")
        world.set(cx, NPC_DAIS_Y, cz, "minecraft:chiseled_sandstone" if is_hero_col else "minecraft:smooth_sandstone")
        for y in range(NPC_DAIS_Y + 1, top_y + 1):
            world.set(cx, y, cz, "minecraft:stripped_oak_log[axis=y]")
        # Beam cap sitting solidly on top of column
        world.set(cx, top_y + 1, cz, "minecraft:oak_planks")
        column_tops.append((cx, cz, top_y + 1))

        # Structural front-to-back timber tie-beam joining column top straight to rear wall pilaster
        ang = _ang_from_arc_deg(cx, cz)
        rad = math.radians(ang)
        beam_y = top_y + 1
        for r_step in range(195, 250, 5):
            r = r_step / 10.0
            bx = int(round(_NPC_ARC_CX + r * math.sin(rad)))
            bz = int(round(_NPC_ARC_CZ - r * math.cos(rad)))
            if x0 <= bx <= x1 and z0 <= bz <= z1:
                world.set(bx, beam_y, bz, "minecraft:stripped_oak_log[axis=z]")

        # Subtle oak fence side brackets tucked flush under outer beam eaves (attached to solid column log)
        for ox, oz in ((-1, 0), (1, 0)):
            fx, fz = cx + ox, cz + oz
            if (fx, fz) in terrace_cells and abs(fx - _NPC_ARC_CX) > 0:
                # Only place bracket if solid beam/roof exists directly above or beside
                if world.get(fx, beam_y, fz) != AIR or world.get(cx, beam_y - 1, cz) != AIR:
                    pass  # Keep front sightlines ultra-clean & uncluttered!

    # Potted flower pedestals perched strictly on solid oak/sandstone plinths flanking bays (outside NPC 1.5r clearance!)
    flower_placements = [
        (67, 56, _NPC_BAY_THEMES[0][1]),  # Bay 1 outer left (dist 2.24 from NPC_1)
        (72, 53, _NPC_BAY_THEMES[1][1]),  # Between Bay 1 & 2 (dist 2.83 from NPC_2)
        (77, 52, _NPC_BAY_THEMES[2][1]),  # Left of hero Bay 3 (dist 3.61 from NPC_3)
        (88, 53, _NPC_BAY_THEMES[3][1]),  # Between Bay 4 & 5 (dist 2.83 from NPC_4)
        (93, 56, _NPC_BAY_THEMES[4][1]),  # Bay 5 outer right (dist 2.24 from NPC_5)
    ]
    for fx, fz, flower in flower_placements:
        # Check we don't collide with any front column or podium
        if any((fx, fz) == (cx, cz) for cx, cz, _ in _FRONT_COLUMNS) or (fx, fz) in podium_blocks:
            continue
        world.set(fx, NPC_WALKWAY_Y, fz, "minecraft:smooth_sandstone")
        world.set(fx, NPC_DAIS_Y, fz, "minecraft:oak_planks")
        world.set(fx, NPC_DAIS_Y + 1, fz, flower)

    # 6) Curved Pitched Weathered & Oxidized Copper Crescent Roof (with warm oak ceiling & dark oak ridge trim)
    r_eave_in = 18.2
    r_ridge = 22.0
    r_eave_out = 26.2

    def _roof_base_eave(ang: float) -> float:
        a = abs(ang)
        if a <= 8.5:
            return 73.2  # Hero central bay rises highest
        if a <= 25.0:
            return 72.1
        return 71.1

    def _roof_scallop(ang: float) -> float:
        # Gentle individual bay gable peaks centered at each NPC angle
        best = 0.0
        for _, _, _, _, _, bang, _, _, _ in bay_info:
            d = abs(ang - bang)
            if d < 8.5:
                v = 0.65 * math.cos((d / 8.5) * (math.pi * 0.5))
                if v > best:
                    best = v
        return best

    roof_top_map: Dict[Tuple[int, int], int] = {}

    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if not (r_eave_in <= r_arc <= r_eave_out and abs(ang) <= arc_half_deg + 1.5):
                continue

            dr = r_arc - r_ridge
            dr_abs = abs(dr)
            eave = _roof_base_eave(ang) + _roof_scallop(ang)
            # Pitched profile peaking at ridge (height ~3.4 above eave)
            slope_drop = dr_abs * 0.85
            y_float = eave + 3.4 - slope_drop
            ry = min(y1, int(math.floor(y_float)))
            frac = y_float - math.floor(y_float)
            roof_top_map[(x, z)] = ry

            # Warm oak interior ceiling shell strictly BELOW the copper slope (never pokes through!)
            ceil_y = ry - 1
            if 19.2 <= r_arc <= 24.9 and abs(ang) <= arc_half_deg:
                cur_ceil = world.get(x, ceil_y, z)
                if cur_ceil == AIR or cur_ceil.startswith("minecraft:stripped_oak_log"):
                    world.set(x, ceil_y, z, "minecraft:oak_planks")
                # Solid front frieze board tying column line into roof eave
                if 19.2 <= r_arc <= 20.1:
                    world.set(x, ceil_y, z, "minecraft:oak_planks")
            # Clear any tie-beam wood that accidentally protruded above ceil_y into the copper layer
            for clear_y in range(ry, min(y1, ry + 2) + 1):
                cur_above = world.get(x, clear_y, z)
                if cur_above.startswith("minecraft:stripped_oak_log") or cur_above == "minecraft:oak_planks":
                    world.set(x, clear_y, z, AIR)

            # Outer roof shell (weathered / oxidized cut copper + dark_oak_slab ridge trim)
            copper_base = _copper_roof_mat(x, ry, z, dr_abs, seed + 53)
            if dr_abs <= 0.65:
                # Graceful ridge crest
                world.set(x, ry, z, copper_base)
                if ry + 1 <= y1:
                    world.set(x, ry + 1, z, "minecraft:dark_oak_slab[type=bottom]")
            elif dr_abs >= 3.45:
                # Crisp thin overhanging eave drip lip
                world.set(x, ry, z, _to_slab(copper_base, "top" if frac >= 0.5 else "bottom"))
            else:
                # Facing points uphill toward ridge (r = 22.0)
                rx_in = (_NPC_ARC_CX - x) if dr > 0 else (x - _NPC_ARC_CX)
                rz_in = (_NPC_ARC_CZ - z) if dr > 0 else (z - _NPC_ARC_CZ)
                facing = _cardinal_toward(rx_in, rz_in)
                if frac < 0.35:
                    world.set(x, ry, z, _to_slab(copper_base, "bottom"))
                elif frac < 0.72:
                    world.set(x, ry, z, _to_stairs(copper_base, facing, "bottom"))
                else:
                    world.set(x, ry, z, copper_base)

    # Delicate dark_oak_slab bargeboard trim along the two outer crescent wing ends
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if r_eave_in <= r_arc <= r_eave_out and arc_half_deg + 0.5 <= abs(ang) <= arc_half_deg + 1.8:
                dr_abs = abs(r_arc - r_ridge)
                y_float = _roof_base_eave(ang) + 3.4 - dr_abs * 0.85
                ry = min(y1, int(math.floor(y_float)))
                world.set(x, ry, z, "minecraft:dark_oak_slab[type=bottom]")

    # 7) Warm hanging lanterns anchored directly beneath solid timber beams (never poking through copper!)
    bay_lanterns: List[Tuple[int, int, int]] = []
    for name, nx, ny, nz, yaw, ang, accent, flower, tier in bay_info:
        # Place lantern slightly forward of NPC podium center so it illuminates the NPC cleanly
        rad = math.radians(ang)
        lx = int(round(_NPC_ARC_CX + 20.6 * math.sin(rad)))
        lz = int(round(_NPC_ARC_CZ - 20.6 * math.cos(rad)))
        roof_y = roof_top_map.get((lx, lz), 75)
        anchor_y = min(73 + (1 if tier == 2 else 0), roof_y - 1)
        # Ensure solid oak support beam immediately above the hanging lantern AND tie it up to roof_y - 1
        for sy in range(anchor_y, roof_y):
            world.set(lx, sy, lz, "minecraft:oak_planks")
        lantern_y = anchor_y - 1
        world.set(lx, lantern_y, lz, "minecraft:lantern[hanging=true]")
        bay_lanterns.append((lx, lantern_y, lz))

    # 8) Re-verify standing clearance for all 5 exact NPC_SLOTS & register markers + zone
    for name, nx, ny, nz, yaw, ang, accent, flower, tier in bay_info:
        world.set(nx, ny, nz, AIR)
        world.set(nx, ny + 1, nz, AIR)
        world.add_marker(
            Marker(
                name=name,
                kind="npc",
                pos=(nx, ny, nz),
                anchor_mode="standing_air",
                facing_yaw=yaw,
                min_clearance_radius=1.5,
                metadata={
                    "bay_accent": accent,
                    "flower": flower,
                    "tier": tier,
                    "style": "curved_copper_cloister",
                },
            ),
            validate=True,
        )

    # Solve directional stairs, glass panes, and fences inside NPC zone
    solve_blockstates(world, NPC_ZONE_BBOX, compact=False)

    world.add_zone(
        "NPC_Area",
        "npc",
        NPC_ZONE_BBOX,
        metadata={"style": "curved_copper_cloister", "npc_count": len(bay_info)},
    )

    return {
        "zone": "NPC_Area",
        "npc_count": len(bay_info),
        "terrace_tiles": len(terrace_cells),
        "apron_tiles": len(apron_cells),
        "stair_tiles": len(stair_cells),
        "columns": len(column_tops),
        "bay_lanterns": len(bay_lanterns),
        "bollards": len(bollard_positions),
    }


# ===========================================================================
# 2. Circular Sunken SW AFK Spring Amphitheater
# ===========================================================================
def _is_afk_stair_opening(x: int, z: int) -> bool:
    """East/NE stair corridor opening connecting plaza SW edge down to pit floor."""
    return x >= 56 and 83 <= z <= 87


def _is_waterfall_sector(x: int, z: int) -> bool:
    """SW rim pocket reserved for the mossy rock spring waterfall & recessed brook."""
    dx = x - AFK_CX
    dz = z - AFK_CZ
    return dx <= -3 and dz >= 2 and (dx * dz < 0) and math.hypot(dx, dz) >= 2.8


def build_afk_pit(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the circular sunken SW AFK Spring Amphitheater with cascading waterfall & oak arbor."""
    x0, y0, z0, x1, y1, z1 = AFK_ZONE_BBOX
    seed = painter.seed + 613

    # 1) Foundation & basin excavation inside outer radius (preserving stair corridor separately)
    wall_cols: Set[Tuple[int, int]] = set()
    floor_cols: Set[Tuple[int, int]] = set()
    pond_cols: Set[Tuple[int, int]] = set()

    for x in range(AFK_CX - 11, AFK_CX + 12):
        for z in range(AFK_CZ - 11, AFK_CZ + 12):
            if not (x0 <= x <= x1 and z0 <= z <= z1):
                continue
            r = math.hypot(x - AFK_CX, z - AFK_CZ)
            if r > AFK_OUTER_RADIUS + 0.35:
                continue

            # Solid foundation down to Y=58
            for y in range(AFK_FOUNDATION_Y, AFK_FLOOR_Y):
                world.set(x, y, z, _foundation_stone(x, y, z, seed))

            # Clear interior basin air up to rim + 6
            if not _is_afk_stair_opening(x, z):
                for y in range(AFK_FLOOR_Y + 1, y1 + 1):
                    world.set(x, y, z, AIR)

            if r <= AFK_POND_RADIUS:
                pond_cols.add((x, z))
                floor_cols.add((x, z))
            elif r <= AFK_INNER_RADIUS:
                floor_cols.add((x, z))
            else:
                wall_cols.add((x, z))

    # 2) Clean concentric amphitheater floor (Y=62) — zero sea lanterns, zero trapdoor freckles!
    for x, z in floor_cols:
        if (x, z) in pond_cols:
            continue
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        n = blob_noise_3d_hash(x, AFK_FLOOR_Y, z, scale=4.0, seed=seed + 17)
        if r <= 3.45:
            # Pond coping ring
            mat = "minecraft:mossy_stone_bricks" if n < 0.36 else "minecraft:smooth_sandstone"
        elif r <= 4.75:
            mat = "minecraft:calcite" if n < 0.68 else "minecraft:smooth_stone"
        elif r <= 5.85:
            mat = "minecraft:smooth_sandstone" if n < 0.72 else "minecraft:stone_bricks"
        else:
            mat = "minecraft:smooth_stone" if n < 0.58 else "minecraft:stone_bricks"
        world.set(x, AFK_FLOOR_Y, z, mat)

    # 3) Central glowing circular lily-pad spring pond (r <= 2.5 at (50, 62, 86))
    glow_offsets = {(0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)}
    for x, z in pond_cols:
        dx, dz = x - AFK_CX, z - AFK_CZ
        world.set(x, AFK_FLOOR_Y - 3, z, "minecraft:stone_bricks")
        if (dx, dz) in glow_offsets:
            world.set(x, AFK_FLOOR_Y - 2, z, "minecraft:ochre_froglight")
        else:
            world.set(x, AFK_FLOOR_Y - 2, z, "minecraft:moss_block" if (dx + dz) % 3 != 0 else "minecraft:smooth_sandstone")
        world.set(x, AFK_FLOOR_Y - 1, z, "minecraft:water[level=0]")
        world.set(x, AFK_FLOOR_Y, z, "minecraft:water[level=0]")

    # Floating lily pads resting cleanly on top of Y=62 water[level=0]
    lily_positions = [(AFK_CX - 1, AFK_CZ - 1), (AFK_CX + 1, AFK_CZ + 1), (AFK_CX, AFK_CZ - 2)]
    for lx, lz in lily_positions:
        if (lx, lz) in pond_cols:
            world.set(lx, AFK_FLOOR_Y + 1, lz, "minecraft:lily_pad")

    # 4) Curved retaining walls (Y=62..66) with vertical stripped oak pilasters & recessed lantern niches
    pilaster_angles = [-160.0, -125.0, -85.0, -45.0, 45.0, 85.0]
    niche_angles = [-145.0, -105.0, -65.0, 62.0, 102.0]

    for x, z in wall_cols:
        if _is_afk_stair_opening(x, z):
            continue
        for y in range(AFK_FLOOR_Y, AFK_RIM_Y + 1):
            world.set(x, y, z, _terrace_wall_block(x, y, z, AFK_FLOOR_Y, AFK_RIM_Y, seed + 29))

    # Add stripped oak vertical pilasters along inner curved wall face
    for ang_deg in pilaster_angles:
        rad = math.radians(ang_deg)
        px = int(round(AFK_CX + 8.55 * math.cos(rad)))
        pz = int(round(AFK_CZ + 8.55 * math.sin(rad)))
        if _is_afk_stair_opening(px, pz) or _is_waterfall_sector(px, pz):
            continue
        if (px, pz) not in wall_cols:
            continue
        world.set(px, AFK_FLOOR_Y, pz, "minecraft:stone_bricks")
        for y in range(AFK_FLOOR_Y + 1, AFK_RIM_Y + 1):
            world.set(px, y, pz, "minecraft:stripped_oak_log[axis=y]")

    # Carve recessed 1x1 warm lantern niches at Y=64 (backed strictly by solid rock at r >= 9.0!)
    niche_positions: List[Tuple[int, int]] = []
    for ang_deg in niche_angles:
        rad = math.radians(ang_deg)
        nx = int(round(AFK_CX + 8.55 * math.cos(rad)))
        nz = int(round(AFK_CZ + 8.55 * math.sin(rad)))
        if _is_afk_stair_opening(nx, nz) or _is_waterfall_sector(nx, nz):
            continue
        if (nx, nz) not in wall_cols:
            continue
        # Ensure solid stone backing behind niche (never creates a leak!)
        bx = int(round(AFK_CX + 9.55 * math.cos(rad)))
        bz = int(round(AFK_CZ + 9.55 * math.sin(rad)))
        for y in range(AFK_FLOOR_Y, AFK_RIM_Y + 1):
            if (bx, bz) != (nx, nz):
                world.set(bx, y, bz, "minecraft:stone_bricks")
        world.set(nx, AFK_FLOOR_Y + 1, nz, "minecraft:smooth_sandstone")  # Solid sill at Y=63
        world.set(nx, AFK_FLOOR_Y + 2, nz, "minecraft:lantern[hanging=false]")  # Grounded at Y=64
        world.set(nx, AFK_FLOOR_Y + 3, nz, AIR)  # Recessed arch opening at Y=65
        world.set(nx, AFK_RIM_Y, nz, "minecraft:smooth_sandstone")  # Solid lintel at Y=66
        niche_positions.append((nx, nz))

    # 5) Curved oak amphitheater seating (two smooth tiers along N, W, S arcs facing inward)
    seat_blocks = 0
    for x, z in floor_cols:
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        if r < 5.85 or r > AFK_INNER_RADIUS:
            continue
        # Keep East entrance approach & marker (55, 63, 84) completely open
        if x >= 54 and 81 <= z <= 89:
            continue
        # Keep SW waterfall brook & boulder cascade completely open
        if x <= 47 and z >= 87:
            continue

        # Backrest faces radially outward so player sits looking inward at the glowing spring pond
        facing = _cardinal_toward(x - AFK_CX, z - AFK_CZ)
        if r < 6.85:
            world.set(x, AFK_FLOOR_Y + 1, z, f"minecraft:oak_stairs[facing={facing},half=bottom]")
            seat_blocks += 1
        else:
            world.set(x, AFK_FLOOR_Y + 1, z, "minecraft:oak_planks")
            world.set(x, AFK_FLOOR_Y + 2, z, f"minecraft:oak_stairs[facing={facing},half=bottom]")
            seat_blocks += 1

    # Grounded warm corner lanterns perched on subtle smooth_sandstone plinths around promenade
    ground_lanterns = [(AFK_CX + 4, AFK_CZ - 4), (AFK_CX + 4, AFK_CZ + 4), (AFK_CX - 4, AFK_CZ - 4)]
    for lx, lz in ground_lanterns:
        world.set(lx, AFK_FLOOR_Y, lz, "minecraft:smooth_sandstone")
        world.set(lx, AFK_FLOOR_Y + 1, lz, "minecraft:chiseled_sandstone")
        world.set(lx, AFK_FLOOR_Y + 2, lz, "minecraft:lantern[hanging=false]")

    # 6) Mossy rock spring waterfall on SW outer rim dropping into recessed brook -> central pond
    # Recessed brook at Y=61 (water surface Y=62) — 100% contained by solid Y=62 floor blocks on all sides!
    brook_cells = [
        (44, 90),
        (45, 90),
        (45, 89),
        (46, 89),
        (46, 88),
        (47, 88),
        (47, 87),
        (48, 87),
    ]
    for bx, bz in brook_cells:
        world.set(bx, AFK_FLOOR_Y - 2, bz, "minecraft:moss_block")
        world.set(bx, AFK_FLOOR_Y - 1, bz, "minecraft:water[level=0]")
        world.set(bx, AFK_FLOOR_Y, bz, "minecraft:water[level=0]")
        # Guarantee solid containment border around every brook cell at Y=62 (if not pond/brook/cascade)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = bx + dx, bz + dz
            if (nx, nz) in pond_cols or (nx, nz) in brook_cells:
                continue
            if world.get(nx, AFK_FLOOR_Y, nz) in (AIR, "minecraft:water[level=0]"):
                world.set(nx, AFK_FLOOR_Y, nz, "minecraft:mossy_cobblestone")

    # Tight mossy boulder backing enclosing the SW spring source headpool (zero escape outside wall!)
    boulder_solid = [
        (41, 90, 68), (41, 91, 69), (41, 92, 68),
        (42, 89, 68), (42, 90, 68), (42, 91, 67), (42, 92, 68), (42, 93, 68),
        (43, 89, 67), (43, 92, 68), (43, 93, 67),
        (44, 91, 67), (44, 92, 68),
        (45, 91, 66),
    ]
    for bx, bz, top_y in boulder_solid:
        if not (x0 <= bx <= x1 and z0 <= bz <= z1):
            continue
        for y in range(AFK_FLOOR_Y, top_y + 1):
            n = blob_noise_3d_hash(bx, y, bz, scale=2.8, seed=seed + 77)
            if y == top_y and n > 0.52:
                mat = "minecraft:moss_block"
            elif n < 0.45:
                mat = "minecraft:mossy_cobblestone"
            else:
                mat = "minecraft:stone_bricks"
            world.set(bx, y, bz, mat)

    # Low mossy flanking boulder framing the waterfall drop inside the pit
    for bx, bz, top_y in [(43, 89, 65), (45, 91, 64), (44, 88, 63), (46, 90, 63)]:
        for y in range(AFK_FLOOR_Y, top_y + 1):
            world.set(bx, y, bz, "minecraft:mossy_cobblestone" if y < top_y else "minecraft:moss_block")

    # Spring source headpool at Y=66 + vertical cascade column dropping right into (44, 62, 90) brook!
    # Seal directly below (43, 91) at Y=65 and surround (43, 91) on outer sides by boulders
    world.set(43, 65, 91, "minecraft:mossy_cobblestone")
    world.set(43, 66, 91, "minecraft:water[level=0]")
    world.set(43, 66, 90, "minecraft:mossy_cobblestone")
    world.set(44, 66, 90, "minecraft:water[level=0]")
    for y in range(AFK_FLOOR_Y + 1, 66):
        world.set(44, y, 90, "minecraft:water[level=8]")

    # Seal side/back faces of (44, 63..66, 90) so zero water spreads laterally out of the pit
    for sx, sz in ((43, 90), (44, 91), (45, 90)):
        for y in range(AFK_FLOOR_Y + 1, 66):
            if world.get(sx, y, sz) == AIR:
                world.set(sx, y, sz, "minecraft:mossy_cobblestone")
    # Re-open front NE face of the brook at Y=62..64 so waterfall visibly spills forward into pond
    for y in range(AFK_FLOOR_Y + 1, 66):
        if world.get(45, y, 89) == "minecraft:mossy_cobblestone":
            world.set(45, y, 89, AIR)

    # Lush persistent azalea canopy draped softly over the mossy waterfall boulders
    for lx, ly, lz, flw in [
        (42, 69, 91, False),
        (42, 69, 90, True),
        (43, 69, 92, False),
        (42, 68, 92, True),
        (43, 68, 93, False),
        (41, 69, 91, False),
        (43, 67, 89, True),
    ]:
        if x0 <= lx <= x1 and z0 <= lz <= z1:
            mat = "minecraft:flowering_azalea_leaves[persistent=true]" if flw else "minecraft:azalea_leaves[persistent=true]"
            world.set(lx, ly, lz, mat)

    # 7) Continuous curved escape-proof balustrade at Y=67 + invisible minecraft:barrier at Y=68
    rim_ring: Set[Tuple[int, int]] = set()
    for x, z in wall_cols:
        if _is_afk_stair_opening(x, z):
            continue
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        if 8.55 <= r <= 9.65:
            rim_ring.add((x, z))

    for x, z in sorted(rim_ring):
        # Skip positions buried under high waterfall boulders (keep barrier sealing top!)
        cur_67 = world.get(x, AFK_RIM_Y + 1, z)
        if cur_67 == AIR:
            # Check straight orthogonal neighbors in rim ring to avoid spiky diagonal stubs
            ortho_n = (x, z - 1) in rim_ring
            ortho_s = (x, z + 1) in rim_ring
            ortho_e = (x + 1, z) in rim_ring
            ortho_w = (x - 1, z) in rim_ring
            straight_ns = ortho_n and ortho_s and not (ortho_e or ortho_w)
            straight_ew = ortho_e and ortho_w and not (ortho_n or ortho_s)
            if straight_ns or straight_ew:
                world.set(x, AFK_RIM_Y + 1, z, "minecraft:sandstone_wall")
            else:
                # Diagonal curve turn or pier: solid smooth_sandstone (zero spiky stubs & zero climbable slab ledges!)
                world.set(x, AFK_RIM_Y + 1, z, "minecraft:smooth_sandstone")

        # Continuous invisible barrier ring at Y=68 around 100% of the non-stair rim
        if world.get(x, AFK_RIM_Y + 2, z) == AIR:
            world.set(x, AFK_RIM_Y + 2, z, "minecraft:barrier")

    # 8) Wide East/NE staircase corridor descending from circular plaza (Y=66) down to pit floor (Y=62)
    # Corridor opening: Z=83..87, X=58..64
    stair_profile = [
        (64, AFK_RIM_Y, "solid"),
        (63, AFK_RIM_Y, "solid"),
        (62, AFK_RIM_Y, "stair"),
        (61, AFK_RIM_Y - 1, "stair"),
        (60, AFK_RIM_Y - 2, "stair"),
        (59, AFK_RIM_Y - 3, "stair"),
        (58, AFK_FLOOR_Y, "solid"),
        (57, AFK_FLOOR_Y, "solid"),
        (56, AFK_FLOOR_Y, "solid"),
    ]
    for sx, sy, kind in stair_profile:
        for sz in range(83, 88):
            for y in range(AFK_FOUNDATION_Y, sy):
                world.set(sx, y, sz, _foundation_stone(sx, y, sz, seed + 41))
            if kind == "stair":
                world.set(sx, sy, sz, "minecraft:smooth_sandstone_stairs[facing=east,half=bottom]")
            else:
                mat = "minecraft:calcite" if sz == 85 else "minecraft:smooth_sandstone"
                world.set(sx, sy, sz, mat)
            # Clear wide generous headroom above stairs
            for y in range(sy + 1, y1 + 1):
                world.set(sx, y, sz, AIR)

    # Solid stepped cheek walls flanking the stair corridor on Z=82 and Z=88 (sealed tightly to rim!)
    for sx in range(57, 64):
        for sz in (82, 88):
            for y in range(AFK_FOUNDATION_Y, AFK_RIM_Y + 1):
                world.set(sx, y, sz, _terrace_wall_block(sx, y, sz, AFK_FLOOR_Y, AFK_RIM_Y, seed + 61))
            world.set(sx, AFK_RIM_Y + 1, sz, "minecraft:smooth_sandstone" if sx in (59, 62) else "minecraft:sandstone_wall")
            if sx != 59 and sx != 62:
                world.set(sx, AFK_RIM_Y + 2, sz, "minecraft:barrier")

    # 9) Lightweight Copper-Trimmed Oak Garden Arbor framing the stair entrance (X=59..62, Z=82..88)
    arbor_posts = [(59, 82), (59, 88), (62, 82), (62, 88)]
    arbor_beam_y = 70
    for px, pz in arbor_posts:
        world.set(px, AFK_RIM_Y + 1, pz, "minecraft:chiseled_sandstone")
        for y in range(AFK_RIM_Y + 2, arbor_beam_y + 1):
            world.set(px, y, pz, "minecraft:stripped_oak_log[axis=y]")

    # Longitudinal oak beams along Z=82 and Z=88
    for ax in range(58, 64):
        world.set(ax, arbor_beam_y, 82, "minecraft:stripped_oak_log[axis=x]")
        world.set(ax, arbor_beam_y, 88, "minecraft:stripped_oak_log[axis=x]")

    # Transverse oak rafters + delicate corner fence knee-braces
    for ax in (59, 60, 62):
        for az in range(81, 90):
            if az in (82, 88):
                world.set(ax, arbor_beam_y, az, "minecraft:stripped_oak_log[axis=z]")
            else:
                world.set(ax, arbor_beam_y, az, "minecraft:oak_planks" if ax == 60 else "minecraft:stripped_oak_log[axis=z]")
    # Delicate knee braces tucked against inner corners (headroom at Z=84..86 remains 100% wide open!)
    for px in (59, 62):
        world.set(px, arbor_beam_y - 1, 83, "minecraft:oak_fence")
        world.set(px, arbor_beam_y - 1, 87, "minecraft:oak_fence")

    # Thin weathered & oxidized copper pergola slats resting cleanly on the oak rafters
    for ax in range(58, 64):
        is_oxidized_strip = ax in (60, 61)
        slab_mat = (
            "minecraft:oxidized_cut_copper_slab[type=bottom]"
            if is_oxidized_strip
            else "minecraft:weathered_cut_copper_slab[type=bottom]"
        )
        for az in range(81, 90):
            if ax in (58, 63) or az in (81, 89) or az % 2 == 0:
                world.set(ax, arbor_beam_y + 1, az, slab_mat)

    # Two warm hanging lanterns anchored directly beneath the solid X=60 beam
    world.set(60, arbor_beam_y - 1, 83, "minecraft:lantern[hanging=true]")
    world.set(60, arbor_beam_y - 1, 87, "minecraft:lantern[hanging=true]")

    # 10) Re-verify AFK marker standing clearance & register marker + zone
    mx, my, mz = AFK_MARKER_POS
    world.set(mx, my, mz, AIR)
    world.set(mx, my + 1, mz, AIR)

    world.add_marker(
        Marker(
            name="AFK_Pit",
            kind="afk",
            pos=AFK_MARKER_POS,
            anchor_mode="standing_air",
            bounds=AFK_BOUNDS,
            facing_yaw=AFK_MARKER_YAW,
            metadata={
                "pit_floor_y": AFK_FLOOR_Y,
                "pool_center": [AFK_CX, AFK_FLOOR_Y, AFK_CZ],
                "entrance_pos": [62, 67, 85],
                "style": "circular_spring_amphitheater",
            },
        ),
        validate=True,
    )

    # Solve Java-parity connections for stairs, walls, and fences inside AFK zone
    solve_blockstates(world, AFK_ZONE_BBOX, compact=False)

    world.add_zone(
        "AFK_Pit",
        "afk",
        AFK_ZONE_BBOX,
        metadata={
            "style": "circular_spring_amphitheater",
            "inner_radius": AFK_INNER_RADIUS,
            "floor_y": AFK_FLOOR_Y,
        },
    )

    return {
        "zone": "AFK_Pit",
        "floor_tiles": len(floor_cols),
        "pond_tiles": len(pond_cols),
        "wall_columns": len(wall_cols),
        "seating_blocks": seat_blocks,
        "lantern_niches": len(niche_positions),
        "ground_lanterns": len(ground_lanterns),
        "brook_tiles": len(brook_cells),
        "rim_barrier_tiles": len(rim_ring),
    }
