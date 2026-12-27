"""Suncrest Sanctuary Deluxe (v4) — Grand Twin-Eave Copper & Sandstone NPC Cloister
& Circular Sunken SW AFK Spring Grotto Amphitheater.

Crafted strictly to scripts/smp_spawn_v4/config.py with sunlit private-SMP palette:
smooth_sandstone, chiseled_sandstone, stone_bricks, mossy_stone_bricks,
polished_andesite, mud_bricks, oak_planks, birch_planks, spruce_planks,
dark_oak_planks, stripped_oak_log, dark_oak_slab, dark_oak_stairs,
sandstone_wall, and balanced weathered_cut_copper + oxidized_cut_copper patina
(zero stray exposed/raw orange copper patches, zero calcite puddle blobs,
zero invalid blocks across MC 1.21.11 & 26.3).

Exports:
    - build_npc_area(world: SparseWorld, painter: MaterialPainter) -> dict
    - build_afk_pit(world: SparseWorld, painter: MaterialPainter) -> dict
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
    AFK_ENTRANCE_POS,
    AFK_FLOOR_Y,
    AFK_FOUNDATION_Y,
    AFK_INNER_RADIUS,
    AFK_MARKER_POS,
    AFK_MARKER_YAW,
    AFK_OUTER_RADIUS,
    AFK_RIM_Y,
    AFK_ZONE_BBOX,
    NPC_DAIS_Y,
    NPC_FOUNDATION_Y,
    NPC_SLOTS,
    NPC_WALKWAY_Y,
    NPC_ZONE_BBOX,
    PLAZA_CX,
    PLAZA_CZ,
    PLAZA_RADIUS,
    PLAZA_Y,
)

# ---------------------------------------------------------------------------
# NPC Cloister arc geometry aligned 1:1 with NPC_SLOTS in config.py
# ---------------------------------------------------------------------------
_NPC_ARC_CX = 96.0
_NPC_ARC_CZ = 86.0

_NPC_BAY_THEMES: Tuple[Tuple[str, str, int], ...] = (
    # (muted_terracotta_vertical_panel, potted_flower, roof_tier_offset)
    ("minecraft:cyan_terracotta", "minecraft:potted_cornflower", 0),
    ("minecraft:light_blue_terracotta", "minecraft:potted_allium", 1),
    ("minecraft:green_terracotta", "minecraft:potted_oxeye_daisy", 2),
    ("minecraft:orange_terracotta", "minecraft:potted_poppy", 1),
    ("minecraft:purple_terracotta", "minecraft:potted_blue_orchid", 0),
)

# 6 front colonnade columns strictly BETWEEN bays + outer flanks
# (heights tuned strictly BELOW the smooth sweeping crescent copper eave!)
_FRONT_COLUMNS: Tuple[Tuple[int, int, int], ...] = (
    # (x, z, top_log_y) — standing on chiseled/smooth sandstone plinth at Y=68
    (83, 72, 70),   # West outer flank (left of NPC_1)
    (88, 69, 71),   # Between NPC_1 & NPC_2
    (93, 67, 72),   # Left hero column (between NPC_2 & NPC_3)
    (99, 67, 72),   # Right hero column (between NPC_3 & NPC_4)
    (104, 69, 71),  # Between NPC_4 & NPC_5
    (109, 72, 70),  # East outer flank (right of NPC_5)
)

# Visible forward potted flower plinths flanking ALL 5 bays (all 5 species visible from courtyard!)
_BAY_FLOWER_PLINTHS: Tuple[Tuple[int, int, str], ...] = (
    (83, 73, "minecraft:potted_cornflower"),   # Forward of West flank column (Bay 1)
    (88, 70, "minecraft:potted_allium"),       # Forward of Bay 1-2 column
    (93, 68, "minecraft:potted_oxeye_daisy"),  # Forward of Hero left column (Bay 3)
    (99, 68, "minecraft:potted_oxeye_daisy"),  # Symmetrical twin on Hero right column (Bay 3)
    (104, 70, "minecraft:potted_poppy"),       # Forward of Bay 4-5 column
    (109, 73, "minecraft:potted_blue_orchid"), # Forward of East flank column (Bay 5)
)

# Widened glowing lagoon radius for AFK pit (completely unobstructed!)
_AFK_LAGOON_RADIUS = 3.3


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
    if n < 0.24:
        return "minecraft:mossy_cobblestone"
    if n < 0.64:
        return "minecraft:stone_bricks"
    return "minecraft:stone"


def _terrace_wall_block(x: int, y: int, z: int, base_y: int, top_y: int, seed: int) -> str:
    """Clean sandstone + mossy stone brick retaining wall blend (zero calcite speckles)."""
    span = max(1, top_y - base_y)
    h_frac = (y - base_y) / span
    n = blob_noise_3d_hash(x, y, z, scale=4.2, seed=seed)
    if h_frac < 0.30:
        if n < 0.44:
            return "minecraft:mossy_stone_bricks"
        if n < 0.78:
            return "minecraft:stone_bricks"
        return "minecraft:mossy_cobblestone"
    if h_frac < 0.70:
        if n < 0.24:
            return "minecraft:mossy_stone_bricks"
        if n < 0.60:
            return "minecraft:stone_bricks"
        return "minecraft:smooth_sandstone"
    return "minecraft:smooth_sandstone" if n < 0.80 else "minecraft:stone_bricks"


def _balanced_copper_mat(x: int, y: int, z: int, dr_abs: float, seed: int) -> str:
    """Cohesive balanced patina: ONLY weathered_cut_copper & oxidized_cut_copper.

    Strictly zero lone orange exposed_cut_copper or raw cut_copper patches!
    """
    n = blob_noise_3d_hash(x, y, z, scale=4.8, seed=seed)
    if dr_abs < 1.0:
        return "minecraft:oxidized_cut_copper" if n < 0.54 else "minecraft:weathered_cut_copper"
    return "minecraft:weathered_cut_copper" if n < 0.62 else "minecraft:oxidized_cut_copper"


def _is_raw_earth(st: str) -> bool:
    return (
        st == "minecraft:dirt"
        or st.startswith("minecraft:grass_block")
        or st == "minecraft:coarse_dirt"
        or st == "minecraft:rooted_dirt"
        or st == "minecraft:podzol"
    )


def _to_slab(base: str, slab_type: str = "bottom") -> str:
    return f"{base}_slab[type={slab_type}]"


def _to_stairs(base: str, facing: str, half: str = "bottom") -> str:
    return f"{base}_stairs[facing={facing},half={half}]"


# ===========================================================================
# 1. Grand Twin-Eave Copper & Sandstone NPC Cloister
# ===========================================================================
def build_npc_area(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the Grand Twin-Eave Weathered/Oxidized Copper & Sandstone NPC Cloister."""
    x0, y0, z0, x1, y1, z1 = NPC_ZONE_BBOX
    seed = painter.seed + 307

    bay_info: List[Tuple[str, int, int, int, float, float, str, str, int]] = []
    for idx, (name, nx, ny, nz, yaw) in enumerate(NPC_SLOTS):
        accent, flower, tier = _NPC_BAY_THEMES[idx]
        ang = _ang_from_arc_deg(nx, nz)
        bay_info.append((name, nx, ny, nz, yaw, ang, accent, flower, tier))

    terrace_front_r = 15.6
    terrace_back_r = 25.8
    arc_half_deg = 45.5
    apron_inner_r = 9.0

    terrace_cells: Set[Tuple[int, int]] = set()
    apron_cells: Set[Tuple[int, int]] = set()

    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if not (x0 + 1 <= x <= x1 - 1 and z0 + 1 <= z <= z1):
                continue
            if terrace_front_r <= r_arc <= terrace_back_r and abs(ang) <= arc_half_deg:
                terrace_cells.add((x, z))
            elif apron_inner_r <= r_arc < terrace_front_r and abs(ang) <= arc_half_deg + 2.5:
                apron_cells.add((x, z))

    # 1) Clean cohesive sandstone apron (Y=66, foundation down to Y=60) + central runner
    # Zero random calcite puddle blobs and zero stray copper patches!
    for x, z in apron_cells:
        for y in range(NPC_FOUNDATION_Y, PLAZA_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed))
        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        if abs(x - PLAZA_CX) == 0 and z <= 78:
            mat = "minecraft:polished_andesite"
        elif abs(x - PLAZA_CX) == 1 and z <= 78:
            mat = "minecraft:stone_bricks"
        elif r_arc >= terrace_front_r - 1.0:
            mat = "minecraft:stone_bricks"
        else:
            mat = "minecraft:smooth_sandstone"
        world.set(x, PLAZA_Y, z, mat)
        for y in range(PLAZA_Y + 1, y1 + 1):
            world.set(x, y, z, AIR)

    # Extra flush seam sweep across Z=71..79 connecting apron seamlessly to circular plaza rim
    for x in range(84, 109):
        for z in range(71, 80):
            if (x, z) in terrace_cells:
                continue
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            r_plaza = math.hypot(x - PLAZA_CX, z - PLAZA_CZ)
            if r_arc < terrace_front_r and (r_arc >= apron_inner_r - 0.5 or r_plaza <= PLAZA_RADIUS + 0.8):
                if _is_raw_earth(world.get(x, PLAZA_Y, z)):
                    if abs(x - PLAZA_CX) == 0:
                        seam_mat = "minecraft:polished_andesite"
                    elif abs(x - PLAZA_CX) == 1:
                        seam_mat = "minecraft:stone_bricks"
                    else:
                        seam_mat = "minecraft:smooth_sandstone"
                    world.set(x, PLAZA_Y, z, seam_mat)
                for cy in (NPC_WALKWAY_Y, NPC_WALKWAY_Y + 1):
                    if _is_raw_earth(world.get(x, cy, z)):
                        world.set(x, cy, z, AIR)

    # 2) Clean curved terrace floor (Y=67, foundation down to Y=60)
    for x, z in terrace_cells:
        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed))
        for y in range(NPC_WALKWAY_Y + 1, y1 + 1):
            world.set(x, y, z, AIR)

        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        ang = _ang_from_arc_deg(x, z)
        if r_arc < terrace_front_r + 1.0 or r_arc > terrace_back_r - 1.2 or abs(ang) > arc_half_deg - 1.4:
            mat = "minecraft:stone_bricks"
        elif abs(x - PLAZA_CX) == 0 and r_arc < 20.5:
            mat = "minecraft:polished_andesite"
        elif abs(x - PLAZA_CX) == 1 and r_arc < 20.5:
            mat = "minecraft:stone_bricks"
        elif 17.5 <= r_arc < 18.5:
            mat = "minecraft:polished_andesite"
        elif r_arc < 20.0:
            mat = "minecraft:smooth_sandstone"
        else:
            mat = "minecraft:birch_planks" if (int(round(r_arc)) % 2 == 0) else "minecraft:oak_planks"
        world.set(x, NPC_WALKWAY_Y, z, mat)

    # 3) Solid carved cheek retaining walls on BOTH outer apron flanks (zero raw dirt cuts)
    cheek_positions: Set[Tuple[int, int]] = set()
    for x, z in sorted(apron_cells):
        if math.hypot(x - PLAZA_CX, z - PLAZA_CZ) <= PLAZA_RADIUS + 0.5 and z >= 76:
            continue
        ang = _ang_from_arc_deg(x, z)
        if abs(ang) < arc_half_deg - 4.0:
            continue
        for dx, dz in ((-1, 0), (1, 0)):
            nx, nz = x + dx, z + dz
            if (nx, nz) in apron_cells or (nx, nz) in terrace_cells:
                continue
            if not (x0 <= nx <= x1 and z0 <= nz <= z1):
                continue
            cheek_positions.add((nx, nz))

    for x, z in sorted(terrace_cells):
        ang = _ang_from_arc_deg(x, z)
        if abs(ang) < arc_half_deg - 1.6:
            continue
        for dx, dz in ((-1, 0), (1, 0)):
            nx, nz = x + dx, z + dz
            if (nx, nz) in apron_cells or (nx, nz) in terrace_cells:
                continue
            if not (x0 <= nx <= x1 and z0 <= nz <= z1):
                continue
            if _is_raw_earth(world.get(nx, PLAZA_Y + 1, nz)) or _is_raw_earth(world.get(nx, PLAZA_Y, nz)):
                cheek_positions.add((nx, nz))

    for cx, cz in sorted(cheek_positions):
        wall_top = PLAZA_Y + 1
        for check_y in range(PLAZA_Y + 1, PLAZA_Y + 4):
            if any(_is_raw_earth(world.get(cx + ddx, check_y, cz + ddz)) for ddx, ddz in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                wall_top = max(wall_top, check_y)
        for y in range(NPC_FOUNDATION_Y, wall_top + 1):
            if y < PLAZA_Y:
                mat = _foundation_stone(cx, y, cz, seed + 37)
            elif y == PLAZA_Y:
                mat = "minecraft:stone_bricks"
            else:
                mat = "minecraft:smooth_sandstone"
            world.set(cx, y, cz, mat)
        world.set(cx, wall_top + 1, cz, "minecraft:smooth_sandstone_slab[type=bottom]")

    # 4) Grand curved staircase stepping cleanly down from Y=67 terrace -> Y=66 apron
    stair_cells: List[Tuple[int, int]] = []
    for x, z in sorted(terrace_cells):
        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        if r_arc >= terrace_front_r + 1.05:
            continue
        has_lower_adj = any((x + dx, z + dz) in apron_cells for dx, dz in ((0, 1), (-1, 0), (1, 0), (0, -1)))
        if not has_lower_adj:
            continue
        ang = _ang_from_arc_deg(x, z)
        if abs(ang) > 40.0:
            continue
        dx_in = _NPC_ARC_CX - x
        dz_in = _NPC_ARC_CZ - z
        facing = _cardinal_toward(-dx_in, -dz_in)
        if facing == "south":
            facing = "north"
        stair_base = "minecraft:smooth_sandstone" if abs(ang) < 28.0 else "minecraft:stone_brick"
        world.set(x, NPC_WALKWAY_Y, z, f"{stair_base}_stairs[facing={facing},half=bottom]")
        stair_cells.append((x, z))

    # Grounded chiseled_sandstone lantern bollards framing stair flanks AND outer apron corners
    bollard_positions: List[Tuple[int, int]] = []
    for target_ang, target_r in ((-42.0, 16.0), (42.0, 16.0), (-44.5, 11.8), (44.5, 11.8)):
        rad = math.radians(target_ang)
        bx = max(x0 + 1, min(x1 - 1, int(round(_NPC_ARC_CX + target_r * math.sin(rad)))))
        bz = max(z0 + 1, min(z1, int(round(_NPC_ARC_CZ - target_r * math.cos(rad)))))
        base_top = NPC_WALKWAY_Y if target_r >= 15.0 else PLAZA_Y
        for y in range(NPC_FOUNDATION_Y, base_top + 1):
            world.set(bx, y, bz, "minecraft:stone_bricks" if y < base_top else "minecraft:smooth_sandstone")
        world.set(bx, base_top + 1, bz, "minecraft:chiseled_sandstone")
        world.set(bx, base_top + 2, bz, "minecraft:lantern[hanging=false]")
        bollard_positions.append((bx, bz))

    # 5) Warm recessed architectural alcove back walls (ZERO horizontal white calcite stripes!)
    # - stripped_oak_log pilasters
    # - smooth_sandstone vertical side framing
    # - recessed spruce_planks / mud_bricks back walls with subtle VERTICAL terracotta panels
    # - dark_oak_planks shuttered frames flanking glass_pane garden lattice windows + spruce_trapdoor sills
    back_wall_cells: Set[Tuple[int, int]] = set()
    for x in range(x0 + 1, x1):
        for z in range(z0 + 1, z1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if 24.4 <= r_arc <= 25.75 and abs(ang) <= arc_half_deg:
                back_wall_cells.add((x, z))

    def _nearest_bay(ang: float) -> Tuple[float, Tuple[str, int, int, int, float, float, str, str, int]]:
        best = bay_info[0]
        best_d = abs(ang - best[5])
        for bi in bay_info[1:]:
            d = abs(ang - bi[5])
            if d < best_d:
                best = bi
                best_d = d
        return best_d, best

    col_angles = [_ang_from_arc_deg(cx, cz) for cx, cz, _ in _FRONT_COLUMNS]

    for x, z in sorted(back_wall_cells):
        r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
        ang = _ang_from_arc_deg(x, z)
        d_bay, bi = _nearest_bay(ang)
        _, _, _, _, _, _, accent, _, tier = bi
        wall_top = 72 + (1 if tier == 2 else 0)
        d_col = min(abs(ang - ca) for ca in col_angles)
        is_inner_face = r_arc < 24.95

        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y):
            world.set(x, y, z, _foundation_stone(x, y, z, seed + 5))

        # Clean earthy retaining dado base (Y=67..68)
        world.set(x, NPC_WALKWAY_Y, z, "minecraft:stone_bricks")
        world.set(x, NPC_DAIS_Y, z, "minecraft:mud_bricks")

        is_pilaster = d_col < 1.85 or abs(ang) > arc_half_deg - 1.9
        is_vertical_accent = d_bay < 1.05
        is_alcove_recess = 1.05 <= d_bay < 2.25
        is_sandstone_frame = 2.25 <= d_bay < 3.25 and d_col >= 1.85
        is_shutter = 3.25 <= d_bay < 4.15 and d_col >= 1.85
        is_window = 4.15 <= d_bay <= 6.55 and d_col >= 1.85

        for y in range(NPC_DAIS_Y + 1, wall_top + 1):
            if is_pilaster:
                world.set(x, y, z, "minecraft:stripped_oak_log[axis=y]")
            elif y == wall_top:
                world.set(x, y, z, "minecraft:dark_oak_planks")
            elif is_vertical_accent:
                # Subtle vertical bay-colored terracotta accent recessed inside spruce alcove
                if is_inner_face and NPC_DAIS_Y + 1 <= y <= wall_top - 1:
                    world.set(x, y, z, AIR)
                else:
                    world.set(x, y, z, accent)
            elif is_alcove_recess:
                if is_inner_face and NPC_DAIS_Y + 1 <= y <= wall_top - 1:
                    world.set(x, y, z, AIR)
                else:
                    world.set(x, y, z, "minecraft:spruce_planks")
            elif is_sandstone_frame:
                world.set(x, y, z, "minecraft:smooth_sandstone")
            elif is_shutter:
                world.set(x, y, z, "minecraft:dark_oak_planks")
            elif is_window and NPC_DAIS_Y + 1 <= y <= wall_top - 1:
                world.set(x, y, z, "minecraft:glass_pane")
            else:
                world.set(x, y, z, "minecraft:mud_bricks" if y < wall_top - 1 else "minecraft:spruce_planks")

        if is_window:
            world.set(x, NPC_DAIS_Y, z, "minecraft:dark_oak_planks")

    # 6) 5 Raised Individual NPC Alcoves (3x3 Y=68 dais, standing air Y=69) + front steps + role props
    podium_blocks: Set[Tuple[int, int]] = set()
    for name, nx, ny, nz, yaw, ang, accent, flower, tier in bay_info:
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                px, pz = nx + dx, nz + dz
                podium_blocks.add((px, pz))
                world.set(px, NPC_WALKWAY_Y, pz, "minecraft:smooth_sandstone")
                if dx == 0 and dz == 0:
                    tile = "minecraft:chiseled_sandstone"
                elif abs(dx) == 1 and abs(dz) == 1:
                    tile = "minecraft:stone_bricks"
                else:
                    tile = "minecraft:smooth_sandstone"
                world.set(px, NPC_DAIS_Y, pz, tile)
                for cy in (ny, ny + 1, ny + 2):
                    world.set(px, cy, pz, AIR)

        # Smooth front approach stairs facing courtyard
        step_x_offsets = (-1, 0, 1) if tier == 2 else (0,)
        for sdx in step_x_offsets:
            sx, sz = nx + sdx, nz + 2
            if any((sx, sz) == (cx, cz) for cx, cz, _ in _FRONT_COLUMNS):
                continue
            world.set(sx, NPC_DAIS_Y, sz, "minecraft:smooth_sandstone_stairs[facing=north,half=bottom]")
            for cy in (ny, ny + 1):
                world.set(sx, cy, sz, AIR)

        # Distinct survival role props tucked neatly flanking each bay podium
        # (guaranteed outside podium, back wall, standing air, and front steps!)
        role_props: Dict[str, Tuple[List[str], List[str]]] = {
            "NPC_1": (["minecraft:anvil[facing=east]"], ["minecraft:smithing_table"]),
            "NPC_2": (["minecraft:lectern[facing=south]"], ["minecraft:bookshelf"]),
            "NPC_3": (["minecraft:barrel[facing=up]"], ["minecraft:bookshelf", "minecraft:lantern[hanging=false]"]),
            "NPC_4": (["minecraft:crafting_table"], ["minecraft:barrel[facing=up]"]),
            "NPC_5": (["minecraft:composter"], ["minecraft:water_cauldron[level=3]"]),
        }
        left_stack, right_stack = role_props[name]

        for side_sign, stack in ((-1, left_stack), (1, right_stack)):
            placed = False
            for r_try in (23.3, 23.0, 22.7):
                if placed:
                    break
                for a_off in (5.5, 6.2, 4.9, 6.8):
                    prad = math.radians(ang + side_sign * a_off)
                    px = int(round(_NPC_ARC_CX + r_try * math.sin(prad)))
                    pz = int(round(_NPC_ARC_CZ - r_try * math.cos(prad)))
                    if not (x0 + 1 <= px <= x1 - 1 and z0 + 1 <= pz <= z1):
                        continue
                    if (px, pz) in back_wall_cells or (px, pz) in podium_blocks:
                        continue
                    if any((px, pz) == (cx, cz) for cx, cz, _ in _FRONT_COLUMNS):
                        continue
                    if math.hypot(px - nx, pz - nz) < 1.9:
                        continue
                    world.set(px, NPC_WALKWAY_Y, pz, "minecraft:oak_planks")
                    for idx_h, blk in enumerate(stack):
                        world.set(px, NPC_DAIS_Y + idx_h, pz, blk)
                    placed = True
                    break

        # Flush accent inlay bar directly behind podium center
        rad = math.radians(ang)
        rx = int(round(_NPC_ARC_CX + 23.4 * math.sin(rad)))
        rz = int(round(_NPC_ARC_CZ - 23.4 * math.cos(rad)))
        if (rx, rz) not in podium_blocks and (rx, rz) not in back_wall_cells:
            world.set(rx, NPC_WALKWAY_Y, rz, "minecraft:smooth_sandstone")
            world.set(rx, NPC_DAIS_Y, rz, accent)

    # 7) Smooth continuous crescent copper roof height helper (ZERO scallop, ZERO step cliffs!)
    r_eave_in = 17.8
    r_ridge = 22.0
    r_eave_out = 26.8

    def _roof_base_eave(ang: float) -> float:
        t = min(1.0, abs(ang) / arc_half_deg)
        return 72.55 - 1.35 * (t * t)

    def _roof_y_float(r_arc: float, ang: float) -> float:
        dr_abs = abs(r_arc - r_ridge)
        return _roof_base_eave(ang) + 3.55 - dr_abs * 0.78

    # 8) 6 Timber-and-Sandstone Columns strictly BETWEEN bays + arch brackets + radial tie-beams
    # Beam tops computed strictly BELOW the smooth copper roof slope so zero teeth poke up!
    column_tops: List[Tuple[int, int, int]] = []
    for idx, (cx, cz, top_y) in enumerate(_FRONT_COLUMNS):
        is_hero_col = idx in (2, 3)
        ang = _ang_from_arc_deg(cx, cz)
        r_col = math.hypot(cx - _NPC_ARC_CX, cz - _NPC_ARC_CZ)
        ry_col = int(math.floor(_roof_y_float(r_col, ang)))
        beam_y = min(top_y + 1, ry_col - 1)
        actual_top_y = beam_y - 1

        for y in range(NPC_FOUNDATION_Y, NPC_WALKWAY_Y + 1):
            world.set(cx, y, cz, "minecraft:stone_bricks")
        world.set(cx, NPC_DAIS_Y, cz, "minecraft:chiseled_sandstone" if is_hero_col else "minecraft:smooth_sandstone")
        for y in range(NPC_DAIS_Y + 1, actual_top_y + 1):
            world.set(cx, y, cz, "minecraft:stripped_oak_log[axis=y]")
        world.set(cx, beam_y, cz, "minecraft:dark_oak_planks")
        column_tops.append((cx, cz, beam_y))

        # Radial front-to-back timber tie-beam joining column top strictly UNDER roof shell
        rad = math.radians(ang)
        for r_step in range(192, 250, 5):
            r = r_step / 10.0
            bx = int(round(_NPC_ARC_CX + r * math.sin(rad)))
            bz = int(round(_NPC_ARC_CZ - r * math.cos(rad)))
            if x0 <= bx <= x1 and z0 <= bz <= z1:
                ry_here = int(math.floor(_roof_y_float(r, ang)))
                tie_y = min(beam_y, ry_here - 1)
                world.set(bx, tie_y, bz, "minecraft:stripped_oak_log[axis=z]")

        # Upside-down oak_stairs arch brackets tucked cleanly under the front tie-beam
        bracket_y = actual_top_y
        for sign in (-1, 1):
            if idx == 0 and sign == -1:
                continue
            if idx == len(_FRONT_COLUMNS) - 1 and sign == 1:
                continue
            tang = math.radians(ang + sign * 3.0)
            bx = int(round(_NPC_ARC_CX + r_col * math.sin(tang)))
            bz = int(round(_NPC_ARC_CZ - r_col * math.cos(tang)))
            if (bx, bz) == (cx, cz) or not (x0 <= bx <= x1 and z0 <= bz <= z1):
                continue
            world.set(bx, beam_y, bz, "minecraft:dark_oak_planks")
            facing = _cardinal_toward(cx - bx, cz - bz)
            world.set(bx, bracket_y, bz, f"minecraft:oak_stairs[facing={facing},half=top]")

    # Forward potted flower plinths flanking ALL 5 bays (all 5 species visible from courtyard!)
    for fx, fz, flower in _BAY_FLOWER_PLINTHS:
        if any((fx, fz) == (cx, cz) for cx, cz, _ in _FRONT_COLUMNS) or (fx, fz) in podium_blocks:
            continue
        world.set(fx, NPC_WALKWAY_Y, fz, "minecraft:smooth_sandstone")
        world.set(fx, NPC_DAIS_Y, fz, "minecraft:chiseled_sandstone")
        world.set(fx, NPC_DAIS_Y + 1, fz, flower)

    # 9) Smooth Sweeping Continuous Weathered/Oxidized Copper Crescent Roof + Dark-Oak Fascia
    # ZERO scallop spikes, ZERO vertical slab teeth sticking up!
    roof_top_map: Dict[Tuple[int, int], int] = {}

    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if not (r_eave_in <= r_arc <= r_eave_out and abs(ang) <= arc_half_deg + 1.6):
                continue

            dr = r_arc - r_ridge
            dr_abs = abs(dr)
            y_float = _roof_y_float(r_arc, ang)
            ry = min(y1, int(math.floor(y_float)))
            frac = y_float - math.floor(y_float)
            roof_top_map[(x, z)] = ry

            # Warm oak interior ceiling shell strictly BELOW the copper slope
            ceil_y = ry - 1
            if 18.8 <= r_arc <= 25.3 and abs(ang) <= arc_half_deg:
                cur_ceil = world.get(x, ceil_y, z)
                if cur_ceil == AIR or cur_ceil.startswith("minecraft:stripped_oak_log"):
                    world.set(x, ceil_y, z, "minecraft:oak_planks")
            # Guarantee ZERO stray wood/slab teeth protruding above the copper roofline
            for clear_y in range(ry, min(y1, ry + 3) + 1):
                cur_above = world.get(x, clear_y, z)
                if (
                    cur_above.startswith("minecraft:stripped_oak_log")
                    or cur_above in ("minecraft:oak_planks", "minecraft:dark_oak_planks")
                    or cur_above.startswith("minecraft:dark_oak_slab")
                ):
                    world.set(x, clear_y, z, AIR)

            copper_base = _balanced_copper_mat(x, ry, z, dr_abs, seed + 53)
            if dr_abs <= 0.65:
                # Sleek smooth ridge crest (no extra stacked vertical teeth!)
                world.set(x, ry, z, "minecraft:dark_oak_slab[type=bottom]" if frac < 0.45 else "minecraft:oxidized_cut_copper")
            elif dr_abs >= 4.05:
                # Crisp continuous dark-oak fascia + overhanging eave drip lip
                world.set(x, ry, z, "minecraft:dark_oak_slab[type=top]" if frac >= 0.5 else "minecraft:dark_oak_slab[type=bottom]")
            else:
                rx_in = (_NPC_ARC_CX - x) if dr > 0 else (x - _NPC_ARC_CX)
                rz_in = (_NPC_ARC_CZ - z) if dr > 0 else (z - _NPC_ARC_CZ)
                facing = _cardinal_toward(rx_in, rz_in)
                if frac < 0.35:
                    world.set(x, ry, z, _to_slab(copper_base, "bottom"))
                elif frac < 0.72:
                    world.set(x, ry, z, _to_stairs(copper_base, facing, "bottom"))
                else:
                    world.set(x, ry, z, copper_base)

    # Crisp dark-oak bargeboard fascia trims along both outer crescent wing ends
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            r_arc = math.hypot(x - _NPC_ARC_CX, z - _NPC_ARC_CZ)
            ang = _ang_from_arc_deg(x, z)
            if r_eave_in <= r_arc <= r_eave_out and arc_half_deg + 0.6 <= abs(ang) <= arc_half_deg + 2.0:
                dr = r_arc - r_ridge
                y_float = _roof_y_float(r_arc, ang)
                ry = min(y1, int(math.floor(y_float)))
                rx_in = (_NPC_ARC_CX - x) if dr > 0 else (x - _NPC_ARC_CX)
                rz_in = (_NPC_ARC_CZ - z) if dr > 0 else (z - _NPC_ARC_CZ)
                facing = _cardinal_toward(rx_in, rz_in)
                world.set(x, ry, z, _to_stairs("minecraft:dark_oak", facing, "bottom"))

    # 10) Refined Central Lantern Cupola over hero NPC_3 (X=93..99, Z=61..67, Y=74..85)
    # Stepped corner pilasters, recessed clerestory windows, overhanging dark-oak eaves,
    # flared oxidized/weathered copper dome, and slender tapered spire!
    for x in range(94, 99):
        for z in range(62, 67):
            is_corner = (x in (94, 98)) and (z in (62, 66))
            is_wall = (x in (94, 98)) or (z in (62, 66))
            for y in range(74, 77):
                if y == 76:
                    if is_corner:
                        world.set(x, y, z, "minecraft:chiseled_sandstone")
                    elif is_wall:
                        world.set(x, y, z, "minecraft:smooth_sandstone")
                    else:
                        world.set(x, y, z, "minecraft:oak_planks")
                elif world.get(x, y, z) == AIR or world.get(x, y, z).startswith("minecraft:dark_oak_slab"):
                    world.set(x, y, z, "minecraft:smooth_sandstone" if is_wall else "minecraft:oak_planks")

    # Recessed clerestory lantern chamber (Y=77..78) with stepped dark_oak window sills
    for y in (77, 78):
        for x in range(94, 99):
            for z in range(62, 67):
                is_corner = (x in (94, 98)) and (z in (62, 66))
                is_wall = (x in (94, 98)) or (z in (62, 66))
                if is_corner:
                    world.set(x, y, z, "minecraft:stripped_oak_log[axis=y]")
                elif is_wall:
                    world.set(x, y, z, "minecraft:glass_pane")
                else:
                    world.set(x, y, z, AIR)

    # Subtle outer corner stepped pilasters at Y=76..77 framing the clerestory sills
    for x, z in ((94, 61), (98, 61), (94, 67), (98, 67), (93, 62), (99, 62), (93, 66), (99, 66)):
        world.set(x, 76, z, "minecraft:smooth_sandstone_slab[type=bottom]")

    # Warm glowing cupola heart behind clerestory panes
    world.set(96, 76, 64, "minecraft:chiseled_sandstone")
    world.set(96, 77, 64, "minecraft:ochre_froglight")
    world.set(96, 78, 64, "minecraft:lantern[hanging=false]")

    # Upper cornice collar (Y=79) with overhanging sloped dark_oak eaves (X=93..99, Z=61..67)
    for x in range(93, 100):
        for z in range(61, 68):
            is_outer = (x in (93, 99)) or (z in (61, 67))
            is_corner = (x in (93, 99)) and (z in (61, 67))
            if is_corner:
                world.set(x, 79, z, "minecraft:dark_oak_slab[type=top]")
            elif is_outer:
                facing = _cardinal_toward(96 - x, 64 - z)
                world.set(x, 79, z, _to_stairs("minecraft:dark_oak", facing, "top"))
            else:
                world.set(x, 79, z, "minecraft:dark_oak_planks")

    # Flared oxidized/weathered copper hipped dome (Y=80..82)
    for x in range(93, 100):
        for z in range(61, 68):
            is_outer = (x in (93, 99)) or (z in (61, 67))
            is_corner = (x in (93, 99)) and (z in (61, 67))
            if is_corner:
                world.set(x, 80, z, "minecraft:oxidized_cut_copper_slab[type=bottom]")
            elif is_outer:
                facing = _cardinal_toward(96 - x, 64 - z)
                world.set(x, 80, z, _to_stairs("minecraft:oxidized_cut_copper", facing, "bottom"))
            else:
                world.set(x, 80, z, "minecraft:weathered_cut_copper")

    for x in range(94, 99):
        for z in range(62, 67):
            is_outer = (x in (94, 98)) or (z in (62, 66))
            is_corner = (x in (94, 98)) and (z in (62, 66))
            if is_corner:
                world.set(x, 81, z, "minecraft:weathered_cut_copper_slab[type=bottom]")
            elif is_outer:
                facing = _cardinal_toward(96 - x, 64 - z)
                world.set(x, 81, z, _to_stairs("minecraft:weathered_cut_copper", facing, "bottom"))
            else:
                world.set(x, 81, z, "minecraft:oxidized_cut_copper")

    for x in range(95, 98):
        for z in range(63, 66):
            is_corner = (x in (95, 97)) and (z in (63, 65))
            if (x, z) == (96, 64):
                world.set(x, 82, z, "minecraft:oxidized_cut_copper")
            elif is_corner:
                world.set(x, 82, z, "minecraft:oxidized_cut_copper_slab[type=bottom]")
            else:
                facing = _cardinal_toward(96 - x, 64 - z)
                world.set(x, 82, z, _to_stairs("minecraft:oxidized_cut_copper", facing, "bottom"))

    # Slender tapered oxidized copper finial spire (no jarring yellow block!)
    world.set(96, 83, 64, "minecraft:oxidized_cut_copper")
    world.set(96, 84, 64, "minecraft:weathered_cut_copper_slab[type=bottom]")
    world.set(96, 85, 64, "minecraft:lightning_rod[facing=up]")

    # 11) 5 warm hanging bay lanterns anchored directly beneath solid oak tie-beams
    bay_lanterns: List[Tuple[int, int, int]] = []
    for name, nx, ny, nz, yaw, ang, accent, flower, tier in bay_info:
        rad = math.radians(ang)
        lx = int(round(_NPC_ARC_CX + 20.6 * math.sin(rad)))
        lz = int(round(_NPC_ARC_CZ - 20.6 * math.cos(rad)))
        roof_y = roof_top_map.get((lx, lz), 75)
        anchor_y = min(73 + (1 if tier == 2 else 0), roof_y - 1)
        for sy in range(anchor_y, roof_y):
            world.set(lx, sy, lz, "minecraft:oak_planks")
        lantern_y = anchor_y - 1
        world.set(lx, lantern_y, lz, "minecraft:lantern[hanging=true]")
        bay_lanterns.append((lx, lantern_y, lz))

    # 12) Re-verify standing air for ALL 5 exact NPC_SLOTS (0 actual entities!) & register markers + zone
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
                    "style": "twin_eave_copper_cloister",
                },
            ),
            validate=True,
        )

    solve_blockstates(world, NPC_ZONE_BBOX, compact=False)

    world.add_zone(
        "NPC_Area",
        "npc",
        NPC_ZONE_BBOX,
        metadata={"style": "twin_eave_copper_cloister", "npc_count": len(bay_info), "cupola_max_y": 85},
    )

    return {
        "zone": "NPC_Area",
        "npc_count": len(bay_info),
        "terrace_tiles": len(terrace_cells),
        "apron_tiles": len(apron_cells),
        "cheek_wall_tiles": len(cheek_positions),
        "stair_tiles": len(stair_cells),
        "columns": len(column_tops),
        "flower_plinths": len(_BAY_FLOWER_PLINTHS),
        "bay_lanterns": len(bay_lanterns),
        "bollards": len(bollard_positions),
        "cupola_max_y": 85,
    }


# ===========================================================================
# 2. Circular Sunken SW AFK Spring Grotto Amphitheater
# ===========================================================================
def _is_afk_stair_opening(x: int, z: int) -> bool:
    """Wide 5-block East stair corridor connecting SW courtyard rim down to pit floor."""
    return x >= 70 and 100 <= z <= 104


def _is_arch_spout_cell(x: int, z: int) -> bool:
    """Framed stone arch spout recessed cleanly into the solid SW rim wall along Z=107."""
    return 55 <= x <= 57 and z == 107


def build_afk_pit(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the Circular Sunken SW AFK Spring Grotto Amphitheater.

    - 100% continuous unbroken circular masonry rim wall (8.0 < r <= 10.2) except East stairs.
    - Visibly & physically escape-proof upper parapet: Y=67 smooth_sandstone/stone_bricks curb,
      Y=68 continuous sandstone_wall balustrade, 6 copper-capped lantern piers, Y=69 barrier.
    - Exterior mossy waterfall cliff/grotto pulled strictly outside r >= 10.25 feeding through
      a framed stone arch spout recessed at Y=65..67 into a splash basin & widened r <= 3.3 lagoon.
    - Pitched weathered/oxidized copper gable entrance portico with dark_oak fascia trim.
    """
    x0, y0, z0, x1, y1, z1 = AFK_ZONE_BBOX
    seed = painter.seed + 613

    # 1) Foundation & basin excavation strictly inside AFK_OUTER_RADIUS (10.2)
    wall_cols: Set[Tuple[int, int]] = set()
    floor_cols: Set[Tuple[int, int]] = set()
    pond_cols: Set[Tuple[int, int]] = set()

    for x in range(AFK_CX - 11, AFK_CX + 12):
        for z in range(AFK_CZ - 11, AFK_CZ + 12):
            if not (x0 <= x <= x1 and z0 <= z <= z1):
                continue
            r = math.hypot(x - AFK_CX, z - AFK_CZ)
            if r > AFK_OUTER_RADIUS + 0.15:
                continue

            for y in range(AFK_FOUNDATION_Y, AFK_FLOOR_Y):
                world.set(x, y, z, _foundation_stone(x, y, z, seed))

            if not _is_afk_stair_opening(x, z):
                for y in range(AFK_FLOOR_Y + 1, y1 + 1):
                    world.set(x, y, z, AIR)

            if r <= _AFK_LAGOON_RADIUS:
                pond_cols.add((x, z))
                floor_cols.add((x, z))
            elif r <= AFK_INNER_RADIUS:
                floor_cols.add((x, z))
            else:
                wall_cols.add((x, z))

    # 2) Crisp concentric sunlit pit floor (Y=62) — ZERO random white calcite streaks!
    for x, z in floor_cols:
        if (x, z) in pond_cols:
            continue
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        dx, dz = x - AFK_CX, z - AFK_CZ
        if (dx == 0 and abs(dz) == 4) or (dz == 0 and abs(dx) == 4):
            mat = "minecraft:chiseled_sandstone"
        elif r <= 4.15:
            mat = "minecraft:stone_bricks"
        elif r <= 5.25:
            mat = "minecraft:smooth_sandstone"
        elif r <= 5.95:
            mat = "minecraft:stone_bricks"
        else:
            mat = "minecraft:smooth_sandstone"
        world.set(x, AFK_FLOOR_Y, z, mat)

    # 3) Widened, completely unobstructed glowing lagoon (r <= 3.3) centered at (64, 62, 102)
    glow_offsets = {
        (0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1),
        (0, -2), (0, 2), (-2, 0), (2, 0),
        (-2, -2), (2, -2), (-2, 2), (2, 2),
        (0, -3), (0, 3), (-3, 0), (3, 0),
    }
    for x, z in pond_cols:
        dx, dz = x - AFK_CX, z - AFK_CZ
        world.set(x, AFK_FLOOR_Y - 3, z, "minecraft:stone_bricks")
        if (dx, dz) in glow_offsets:
            world.set(x, AFK_FLOOR_Y - 2, z, "minecraft:ochre_froglight")
        else:
            world.set(x, AFK_FLOOR_Y - 2, z, "minecraft:smooth_sandstone" if (dx + dz) % 2 == 0 else "minecraft:moss_block")
        world.set(x, AFK_FLOOR_Y - 1, z, "minecraft:water[level=0]")
        world.set(x, AFK_FLOOR_Y, z, "minecraft:water[level=0]")

    # Floating lily pads resting cleanly on top of Y=62 water[level=0]
    lily_positions = [
        (AFK_CX - 1, AFK_CZ - 2),
        (AFK_CX + 1, AFK_CZ + 2),
        (AFK_CX + 2, AFK_CZ - 1),
        (AFK_CX - 2, AFK_CZ + 1),
        (AFK_CX, AFK_CZ - 3),
    ]
    for lx, lz in lily_positions:
        if (lx, lz) in pond_cols:
            world.set(lx, AFK_FLOOR_Y + 1, lz, "minecraft:lily_pad")

    # 4) 100% Continuous unbroken circular masonry retaining wall (Y=62..66) + pilasters + 6 niches
    for x, z in wall_cols:
        if _is_afk_stair_opening(x, z):
            continue
        for y in range(AFK_FLOOR_Y, AFK_RIM_Y + 1):
            world.set(x, y, z, _terrace_wall_block(x, y, z, AFK_FLOOR_Y, AFK_RIM_Y, seed + 29))

    pilaster_angles = [-170.0, -130.0, -90.0, -52.0, 55.0, 95.0]
    for ang_deg in pilaster_angles:
        rad = math.radians(ang_deg)
        px = int(round(AFK_CX + 8.6 * math.cos(rad)))
        pz = int(round(AFK_CZ + 8.6 * math.sin(rad)))
        if _is_afk_stair_opening(px, pz) or _is_arch_spout_cell(px, pz):
            continue
        if (px, pz) not in wall_cols:
            continue
        world.set(px, AFK_FLOOR_Y, pz, "minecraft:stone_bricks")
        for y in range(AFK_FLOOR_Y + 1, AFK_RIM_Y + 1):
            world.set(px, y, pz, "minecraft:stripped_oak_log[axis=y]")

    # 6 clearly visible recessed warm lantern[hanging=false] wall niches at Y=64 (solidly backed!)
    niche_angles = [-150.0, -110.0, -70.0, -35.0, 35.0, 75.0]
    niche_positions: List[Tuple[int, int]] = []
    for ang_deg in niche_angles:
        rad = math.radians(ang_deg)
        nx = int(round(AFK_CX + 8.6 * math.cos(rad)))
        nz = int(round(AFK_CZ + 8.6 * math.sin(rad)))
        if _is_afk_stair_opening(nx, nz) or _is_arch_spout_cell(nx, nz):
            continue
        if (nx, nz) not in wall_cols:
            continue
        bx = int(round(AFK_CX + 9.7 * math.cos(rad)))
        bz = int(round(AFK_CZ + 9.7 * math.sin(rad)))
        for y in range(AFK_FLOOR_Y, AFK_RIM_Y + 1):
            if (bx, bz) != (nx, nz):
                world.set(bx, y, bz, "minecraft:stone_bricks")
        for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ox, oz = nx + dx, nz + dz
            if math.hypot(ox - AFK_CX, oz - AFK_CZ) > math.hypot(nx - AFK_CX, nz - AFK_CZ) + 0.35:
                world.set(ox, AFK_FLOOR_Y + 2, oz, "minecraft:stone_bricks")
                world.set(ox, AFK_FLOOR_Y + 3, oz, "minecraft:stone_bricks")
        world.set(nx, AFK_FLOOR_Y + 1, nz, "minecraft:smooth_sandstone")   # Solid sill Y=63
        world.set(nx, AFK_FLOOR_Y + 2, nz, "minecraft:lantern[hanging=false]")  # Warm glow Y=64
        world.set(nx, AFK_FLOOR_Y + 3, nz, AIR)                            # Recessed arch air Y=65
        world.set(nx, AFK_RIM_Y, nz, "minecraft:smooth_sandstone")         # Solid lintel Y=66
        niche_positions.append((nx, nz))

    # 5) Curved 2-tier oak lounge benches along N/W/S interior arcs facing inward toward lagoon
    seat_blocks = 0
    for x, z in floor_cols:
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        if r < 6.0 or r > AFK_INNER_RADIUS:
            continue
        # Keep East entrance corridor & AFK_MARKER_POS=(69,63,100) wide open
        if x >= 68 and 98 <= z <= 106:
            continue
        # Keep SW splash basin & spout cascade view completely open
        if x <= 61 and z >= 104:
            continue
        near_niche = any(math.hypot(x - nx, z - nz) <= 1.25 for nx, nz in niche_positions)
        facing = _cardinal_toward(x - AFK_CX, z - AFK_CZ)
        if r < 6.9:
            world.set(x, AFK_FLOOR_Y + 1, z, f"minecraft:oak_stairs[facing={facing},half=bottom]")
            seat_blocks += 1
        elif near_niche:
            world.set(x, AFK_FLOOR_Y + 1, z, f"minecraft:oak_stairs[facing={facing},half=bottom]")
            seat_blocks += 1
        else:
            world.set(x, AFK_FLOOR_Y + 1, z, "minecraft:oak_planks")
            world.set(x, AFK_FLOOR_Y + 2, z, f"minecraft:oak_stairs[facing={facing},half=bottom]")
            seat_blocks += 1

    # 4 grounded lantern pedestals framing the concentric pit floor (Y=62)
    ground_lanterns = [
        (AFK_CX + 4, AFK_CZ - 4),  # (68, 98) NE
        (AFK_CX + 4, AFK_CZ + 4),  # (68, 106) SE
        (AFK_CX - 4, AFK_CZ - 4),  # (60, 98) NW
        (AFK_CX - 2, AFK_CZ + 5),  # (62, 107) SSW framing splash basin
    ]
    for lx, lz in ground_lanterns:
        world.set(lx, AFK_FLOOR_Y, lz, "minecraft:smooth_sandstone")
        world.set(lx, AFK_FLOOR_Y + 1, lz, "minecraft:chiseled_sandstone")
        world.set(lx, AFK_FLOOR_Y + 2, lz, "minecraft:lantern[hanging=false]")

    # Subtle hidden ochre_froglight under moss_carpet in pit corners for guaranteed mob-proof glow
    hidden_lights = [
        (61, 97), (67, 97), (67, 107), (61, 107), (69, 99), (69, 105),
    ]
    for hx, hz in hidden_lights:
        if (hx, hz) in floor_cols and (hx, hz) not in pond_cols and (hx, hz) != (AFK_MARKER_POS[0], AFK_MARKER_POS[2]):
            world.set(hx, AFK_FLOOR_Y, hz, "minecraft:ochre_froglight")
            world.set(hx, AFK_FLOOR_Y + 1, hz, "minecraft:moss_carpet")

    # 6) Splash stone basin & orthogonally connected brook inside pit (zero rim clipping!)
    # Flows cleanly from SW framed spout drop (58, 107) -> splash basin -> lagoon (r <= 3.3)
    brook_cells = [
        (58, 107), (59, 107),
        (58, 106), (59, 106),
        (60, 106), (60, 105),
        (61, 105), (61, 104),
        (62, 104),
    ]
    for bx, bz in brook_cells:
        world.set(bx, AFK_FLOOR_Y - 2, bz, "minecraft:moss_block")
        world.set(bx, AFK_FLOOR_Y - 1, bz, "minecraft:water[level=0]")
        world.set(bx, AFK_FLOOR_Y, bz, "minecraft:water[level=0]")
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = bx + dx, bz + dz
            if (nx, nz) in pond_cols or (nx, nz) in brook_cells or (nx, nz) in wall_cols:
                continue
            cur = world.get(nx, AFK_FLOOR_Y, nz)
            if cur == AIR or cur.startswith("minecraft:water"):
                world.set(nx, AFK_FLOOR_Y, nz, "minecraft:stone_bricks")

    # Low flush-rimmed mossy coping accents right around the splash basin edge (staying Y=62..63!)
    for sx, sz in ((59, 108), (60, 107), (58, 105), (59, 105)):
        if (sx, sz) not in brook_cells and (sx, sz) not in wall_cols and (sx, sz) not in pond_cols:
            world.set(sx, AFK_FLOOR_Y, sz, "minecraft:mossy_cobblestone")

    # 7) Framed Stone Arch Spout recessed cleanly into the SOLID SW rim wall at Y=65..67
    # Flanking solid chiseled/stone_bricks pilasters along Z=106 and Z=108
    for sx in (56, 57):
        for sz in (106, 108):
            for y in range(AFK_FLOOR_Y, AFK_RIM_Y):
                world.set(sx, y, sz, "minecraft:stone_bricks")
            world.set(sx, AFK_FLOOR_Y + 3, sz, "minecraft:chiseled_sandstone")  # Y=65 arch jamb
            world.set(sx, AFK_RIM_Y, sz, "minecraft:chiseled_sandstone")        # Y=66 arch jamb top
            world.set(sx, AFK_RIM_Y + 1, sz, "minecraft:smooth_sandstone")      # Y=67 continuous curb

    # Solid wall backing under spout (Y=62..64), recessed water channel (Y=65), arch opening (Y=66),
    # solid lintel (Y=67), balustrade wall (Y=68), invisible barrier (Y=69)
    for sx in (55, 56, 57):
        for y in range(AFK_FLOOR_Y, AFK_FLOOR_Y + 3):
            world.set(sx, y, 107, "minecraft:stone_bricks")
        world.set(sx, AFK_FLOOR_Y + 3, 107, "minecraft:water[level=0]")  # Y=65 water stream through arch
        world.set(sx, AFK_RIM_Y, 107, AIR)                               # Y=66 recessed arch opening
        world.set(sx, AFK_RIM_Y + 1, 107, "minecraft:chiseled_sandstone" if sx == 57 else "minecraft:smooth_sandstone")

    # Non-enterable barrier tucked inside the 1-block arch opening above water (water flows underneath!)
    world.set(56, AFK_RIM_Y, 107, "minecraft:barrier")

    # Vertical sparkling waterfall dropping cleanly from spout lip (57, 65, 107) into splash basin (58, 62, 107)
    for y in range(AFK_FLOOR_Y + 1, AFK_FLOOR_Y + 4):
        world.set(58, y, 107, "minecraft:water[level=8]")

    # 8) Compact, softly rounded Exterior Mossy Rock Outcrop strictly inside SafeZone (x>=52, max Y=69!)
    exterior_cliff_boulders: List[Tuple[int, int, int]] = [
        (54, 106, 68), (54, 108, 69), (54, 109, 68), (54, 110, 67),
        (53, 105, 67), (53, 106, 68), (53, 107, 69), (53, 108, 69), (53, 109, 68), (53, 110, 67),
        (52, 106, 67), (52, 107, 68), (52, 108, 68), (52, 109, 67),
        (55, 108, 68), (55, 109, 67), (56, 109, 67),
    ]
    placed_boulders = 0
    for bx, bz, top_y in exterior_cliff_boulders:
        if not (x0 <= bx <= x1 and z0 <= bz <= z1):
            continue
        # Hard guard: NEVER allow any exterior boulder inside r < 10.25!
        if math.hypot(bx - AFK_CX, bz - AFK_CZ) < 10.25:
            continue
        for y in range(AFK_FOUNDATION_Y, top_y + 1):
            if y < AFK_FLOOR_Y:
                world.set(bx, y, bz, _foundation_stone(bx, y, bz, seed + 71))
            else:
                n = blob_noise_3d_hash(bx, y, bz, scale=2.6, seed=seed + 77)
                if y == top_y:
                    mat = "minecraft:moss_block" if n > 0.30 else "minecraft:mossy_cobblestone"
                elif n < 0.42:
                    mat = "minecraft:mossy_cobblestone"
                elif n < 0.72:
                    mat = "minecraft:andesite"
                else:
                    mat = "minecraft:stone"
                world.set(bx, y, bz, mat)
        placed_boulders += 1

    # Exterior grotto spring headpool at (54, 65, 107) (r=11.18 >= 10.25) feeding arch spout (55..57, 65, 107)
    for y in range(AFK_FOUNDATION_Y, AFK_FLOOR_Y + 3):
        world.set(54, y, 107, "minecraft:stone_bricks")
    world.set(54, AFK_FLOOR_Y + 3, 107, "minecraft:water[level=0]")  # Y=65 source feeding spout!
    world.set(54, AFK_RIM_Y, 107, AIR)
    world.set(54, AFK_RIM_Y + 1, 107, "minecraft:mossy_cobblestone")  # Natural rocky hood at Y=67
    world.set(54, AFK_RIM_Y + 2, 107, "minecraft:mossy_cobblestone")
    world.set(54, AFK_RIM_Y + 3, 107, "minecraft:moss_block")
    # Seal back/side faces around (54, 65, 107) headpool & spout collar so ZERO water escapes outside
    for sx, sz in ((53, 107), (54, 106), (54, 108), (55, 106), (55, 108)):
        is_rim_side = math.hypot(sx - AFK_CX, sz - AFK_CZ) < 10.25
        seal_mat = "minecraft:stone_bricks" if is_rim_side else "minecraft:mossy_cobblestone"
        for y in range(AFK_FLOOR_Y + 2, AFK_RIM_Y + 2):
            cur = world.get(sx, y, sz)
            if cur == AIR or cur.startswith("minecraft:water"):
                world.set(sx, y, sz, seal_mat)
    # Cap exterior spout collar (55, 107) into the mossy grotto hood (no exposed Y=67 notch)
    world.set(55, AFK_RIM_Y + 1, 107, "minecraft:mossy_cobblestone")
    world.set(55, AFK_RIM_Y + 2, 107, "minecraft:mossy_cobblestone")
    world.set(55, AFK_RIM_Y + 3, 107, "minecraft:moss_block")

    # Lush flowering_azalea_leaves & cherry_leaves draped strictly inside SafeZone (x >= 52, r >= 10.25!)
    cliff_foliage: List[Tuple[int, int, int, str]] = [
        (52, 69, 107, "minecraft:flowering_azalea_leaves[persistent=true]"),
        (52, 69, 108, "minecraft:azalea_leaves[persistent=true]"),
        (53, 70, 107, "minecraft:cherry_leaves[persistent=true]"),
        (53, 70, 108, "minecraft:flowering_azalea_leaves[persistent=true]"),
        (53, 69, 106, "minecraft:azalea_leaves[persistent=true]"),
        (53, 69, 109, "minecraft:flowering_azalea_leaves[persistent=true]"),
        (54, 70, 108, "minecraft:cherry_leaves[persistent=true]"),
        (54, 69, 106, "minecraft:flowering_azalea_leaves[persistent=true]"),
        (54, 69, 109, "minecraft:azalea_leaves[persistent=true]"),
        (55, 69, 108, "minecraft:flowering_azalea_leaves[persistent=true]"),
        (55, 68, 109, "minecraft:cherry_leaves[persistent=true]"),
    ]
    for lx, ly, lz, leaf in cliff_foliage:
        if not (x0 <= lx <= x1 and z0 <= lz <= z1):
            continue
        if math.hypot(lx - AFK_CX, lz - AFK_CZ) < 10.25:
            continue
        if world.get(lx, ly, lz) == AIR:
            world.set(lx, ly, lz, leaf)

    # 9) Visibly & physically escape-proof upper containment parapet everywhere on non-stair rim!
    # Y=67 solid curb + Y=68 continuous sandstone_wall balustrade + 6 copper-capped piers + Y=69 barrier
    rim_ring: Set[Tuple[int, int]] = set()
    for x, z in wall_cols:
        if _is_afk_stair_opening(x, z):
            continue
        r = math.hypot(x - AFK_CX, z - AFK_CZ)
        if 8.55 <= r <= 9.95:
            rim_ring.add((x, z))

    # 6 copper-capped corner lantern piers ALL strictly verified inside rim_ring (8.55 <= r <= 9.85)
    pier_positions: Set[Tuple[int, int]] = {
        (64, 93),   # North  (r=9.00)
        (70, 95),   # NE     (r=9.22)
        (70, 109),  # SE     (r=9.22)
        (64, 111),  # South  (r=9.00)
        (55, 102),  # West   (r=9.00)
        (58, 95),   # NW     (r=9.22)
    }

    for x, z in sorted(rim_ring):
        n = blob_noise_3d_hash(x, AFK_RIM_Y + 1, z, scale=3.8, seed=seed + 91)
        if (x, z) in pier_positions:
            world.set(x, AFK_RIM_Y + 1, z, "minecraft:chiseled_sandstone")
            world.set(x, AFK_RIM_Y + 2, z, "minecraft:weathered_cut_copper")
            world.set(x, AFK_RIM_Y + 3, z, "minecraft:lantern[hanging=false]")
            continue

        # Solid Y=67 curb (preserves arch keystone chiseled_sandstone at (57, 67, 107))
        cur_curb = world.get(x, AFK_RIM_Y + 1, z)
        if cur_curb == AIR:
            world.set(
                x,
                AFK_RIM_Y + 1,
                z,
                "minecraft:stone_bricks" if n < 0.25 else "minecraft:smooth_sandstone",
            )
        # Continuous visible sandstone_wall balustrade at Y=68 (valid in MC 1.21.11 & 26.3!)
        world.set(x, AFK_RIM_Y + 2, z, "minecraft:sandstone_wall")
        # Continuous invisible barrier at Y=69 making parapet 100% escape-proof
        world.set(x, AFK_RIM_Y + 3, z, "minecraft:barrier")

    # 10) Lush exterior ground skirt wrapping sandstone rim base (r >= 10.2, flush <= 0 blocks tall
    # above grass + non-solid flora so ZERO parkour escape!)
    exterior_plants = (
        "minecraft:short_grass",
        "minecraft:short_grass",
        "minecraft:fern",
        "minecraft:dandelion",
        "minecraft:poppy",
        "minecraft:cornflower",
        "minecraft:oxeye_daisy",
    )
    skirt_tiles = 0
    for x in range(AFK_CX - 12, AFK_CX + 13):
        for z in range(AFK_CZ - 12, AFK_CZ + 13):
            if not (x0 <= x <= x1 and z0 <= z <= z1):
                continue
            r = math.hypot(x - AFK_CX, z - AFK_CZ)
            if r < 10.25 or r > 11.55:
                continue
            # Skip East entrance paved pocket & stairs
            if x >= 70 and 97 <= z <= 107:
                continue
            # Skip exterior mossy cliff boulders & grotto spring source
            if x <= 56 and z >= 105:
                continue
            n = blob_noise_3d_hash(x, PLAZA_Y, z, scale=3.2, seed=seed + 131)
            world.set(x, PLAZA_Y, z, "minecraft:moss_block" if n < 0.62 else "minecraft:mossy_stone_bricks")
            # Ensure Y=67+ above skirt stays clear of solid parkour blocks; sprinkle non-solid flora!
            if world.get(x, PLAZA_Y + 1, z) == AIR or _is_raw_earth(world.get(x, PLAZA_Y + 1, z)):
                np = blob_noise_3d_hash(x, PLAZA_Y + 1, z, scale=1.9, seed=seed + 139)
                if np > 0.42:
                    plant_idx = int((np * 100.0)) % len(exterior_plants)
                    world.set(x, PLAZA_Y + 1, z, exterior_plants[plant_idx])
                else:
                    world.set(x, PLAZA_Y + 1, z, AIR)
            skirt_tiles += 1

    # 11) Wide 5-block descending sandstone stairs (X=70..78, Z=100..104) down to AFK_FLOOR_Y=62
    stair_profile: List[Tuple[int, int, str]] = [
        (78, AFK_RIM_Y, "solid"),
        (77, AFK_RIM_Y, "solid"),
        (76, AFK_RIM_Y, "stair"),
        (75, AFK_RIM_Y - 1, "stair"),
        (74, AFK_RIM_Y - 2, "stair"),
        (73, AFK_RIM_Y - 3, "stair"),
        (72, AFK_FLOOR_Y, "solid"),
        (71, AFK_FLOOR_Y, "solid"),
        (70, AFK_FLOOR_Y, "solid"),
    ]
    for sx, sy, kind in stair_profile:
        for sz in range(100, 105):
            for y in range(AFK_FOUNDATION_Y, sy):
                world.set(sx, y, sz, _foundation_stone(sx, y, sz, seed + 41))
            if kind == "stair":
                world.set(sx, sy, sz, "minecraft:smooth_sandstone_stairs[facing=east,half=bottom]")
            else:
                mat = "minecraft:polished_andesite" if sz == 102 else "minecraft:smooth_sandstone"
                world.set(sx, sy, sz, mat)
            for y in range(sy + 1, y1 + 1):
                world.set(sx, y, sz, AIR)

    # Solid stepped sandstone cheek walls flanking stairs on Z=99 & Z=105 with matching balustrade
    for sx in range(70, 78):
        for sz in (99, 105):
            for y in range(AFK_FOUNDATION_Y, AFK_RIM_Y + 1):
                world.set(sx, y, sz, _terrace_wall_block(sx, y, sz, AFK_FLOOR_Y, AFK_RIM_Y, seed + 61))
            if sx in (73, 76):
                world.set(sx, AFK_RIM_Y + 1, sz, "minecraft:chiseled_sandstone")
            else:
                world.set(sx, AFK_RIM_Y + 1, sz, "minecraft:smooth_sandstone")
                world.set(sx, AFK_RIM_Y + 2, sz, "minecraft:sandstone_wall")
                world.set(sx, AFK_RIM_Y + 3, sz, "minecraft:barrier")

    # 12) Smoothly paved transition pocket between portico (X=72..78, Z=97..107) and SW courtyard rim
    pave_pocket_tiles = 0
    for px in range(72, 81):
        for pz in range(95, 110):
            if not (x0 <= px <= x1 and z0 <= pz <= z1):
                continue
            if _is_afk_stair_opening(px, pz):
                continue
            if pz in (99, 105) and 70 <= px <= 77:
                continue
            r_afk = math.hypot(px - AFK_CX, pz - AFK_CZ)
            r_plaza = math.hypot(px - PLAZA_CX, pz - PLAZA_CZ)
            if r_afk <= 9.95 or r_plaza > 24.5:
                continue
            if (px, pz) in rim_ring:
                continue
            for y in range(AFK_FOUNDATION_Y, PLAZA_Y):
                world.set(px, y, pz, _foundation_stone(px, y, pz, seed + 83))
            if pz == 102 and px >= 78:
                mat = "minecraft:polished_andesite"
            elif r_afk < 10.6:
                mat = "minecraft:stone_bricks"
            else:
                mat = "minecraft:smooth_sandstone"
            world.set(px, PLAZA_Y, pz, mat)
            for y in range(PLAZA_Y + 1, PLAZA_Y + 5):
                if _is_raw_earth(world.get(px, y, pz)) or world.get(px, y, pz).startswith("minecraft:short_grass"):
                    world.set(px, y, pz, AIR)
            pave_pocket_tiles += 1

    # Manicured flowering azalea planter accents framing outer portico pocket corners
    for ax, az in ((74, 97), (74, 107)):
        world.set(ax, PLAZA_Y, az, "minecraft:moss_block")
        world.set(ax, PLAZA_Y + 1, az, "minecraft:flowering_azalea")

    # 13) Pitched Weathered/Oxidized Copper Gable Entrance Portico (X=72..78, Z=98..106)
    # Ridge runs E-W along Z=102, sloped copper stairs step smoothly N/S down to Z=98 & Z=106,
    # framed with crisp dark_oak fascia bargeboards, eaves, and ridge cap!
    arbor_posts = [(73, 99), (73, 105), (76, 99), (76, 105)]
    arbor_beam_y = 71
    for px, pz in arbor_posts:
        world.set(px, AFK_RIM_Y + 1, pz, "minecraft:chiseled_sandstone")
        for y in range(AFK_RIM_Y + 2, arbor_beam_y):
            world.set(px, y, pz, "minecraft:stripped_oak_log[axis=y]")

    # Longitudinal dark_oak eave beams along Z=99 and Z=105
    for ax in range(72, 79):
        world.set(ax, arbor_beam_y, 99, "minecraft:stripped_oak_log[axis=x]")
        world.set(ax, arbor_beam_y, 105, "minecraft:stripped_oak_log[axis=x]")

    # Transverse oak rafters + central tie-beams supporting hanging lanterns
    for ax in (73, 74, 76):
        for az in range(99, 106):
            if az in (99, 105):
                continue
            world.set(ax, arbor_beam_y, az, "minecraft:oak_planks" if ax == 74 else "minecraft:stripped_oak_log[axis=z]")

    # Arched oak_fence knee braces tucked against inner corners (headroom at Z=101..103 wide open!)
    for px in (73, 76):
        world.set(px, arbor_beam_y - 1, 100, "minecraft:oak_fence")
        world.set(px, arbor_beam_y - 1, 104, "minecraft:oak_fence")

    # Open timber gable pediment infill at X=73 & X=76 (kingpost + airy lattice)
    for gx in (73, 76):
        world.set(gx, 72, 102, "minecraft:stripped_oak_log[axis=y]")
        world.set(gx, 73, 102, "minecraft:stripped_oak_log[axis=y]")
        world.set(gx, 72, 101, "minecraft:oak_fence")
        world.set(gx, 72, 103, "minecraft:oak_fence")

    # Pitched roof slopes (E-W ridge along Z=102; dark_oak bargeboards at X=72, 78 & eaves at Z=98, 106)
    for ax in range(72, 79):
        is_gable_end = ax in (72, 78)
        for az in range(98, 107):
            dz = az - 102
            dz_abs = abs(dz)
            if dz == 0:
                # Ridge crest along Z=102
                world.set(ax, 74, 102, "minecraft:dark_oak_planks" if is_gable_end else "minecraft:oxidized_cut_copper")
                world.set(ax, 75, 102, "minecraft:dark_oak_slab[type=bottom]")
                continue

            ry = 75 - dz_abs  # |dz|=1 -> 74, |dz|=2 -> 73, |dz|=3 -> 72, |dz|=4 -> 71
            facing = "south" if dz < 0 else "north"
            if is_gable_end or dz_abs == 4:
                mat = "minecraft:dark_oak_stairs"
            else:
                mat = _balanced_copper_mat(ax, ry, az, float(dz_abs), seed + 149)
                mat = f"{mat}_stairs"
            world.set(ax, ry, az, f"{mat}[facing={facing},half=bottom]")

    # Subtle dark_oak drip fascia slab directly beneath N/S eave overhangs
    for ax in (72, 78):
        for az in (98, 106):
            world.set(ax, 70, az, "minecraft:dark_oak_slab[type=top]")

    # 3 warm hanging lanterns anchored directly beneath solid Y=71 oak beams
    world.set(74, arbor_beam_y - 1, 102, "minecraft:lantern[hanging=true]")
    world.set(76, arbor_beam_y - 1, 100, "minecraft:lantern[hanging=true]")
    world.set(76, arbor_beam_y - 1, 104, "minecraft:lantern[hanging=true]")

    # 14) Clear entrance & AFK marker headroom, then register marker + zone
    ex, ey, ez = AFK_ENTRANCE_POS
    for cy in (ey, ey + 1):
        world.set(ex, cy, ez, AIR)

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
                "pool_radius": _AFK_LAGOON_RADIUS,
                "entrance_pos": list(AFK_ENTRANCE_POS),
                "style": "circular_spring_grotto_amphitheater",
            },
        ),
        validate=True,
    )

    solve_blockstates(world, AFK_ZONE_BBOX, compact=False)

    world.add_zone(
        "AFK_Pit",
        "afk",
        AFK_ZONE_BBOX,
        metadata={
            "style": "circular_spring_grotto_amphitheater",
            "inner_radius": AFK_INNER_RADIUS,
            "lagoon_radius": _AFK_LAGOON_RADIUS,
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
        "hidden_lights": len(hidden_lights),
        "copper_piers": len(pier_positions),
        "brook_tiles": len(brook_cells),
        "exterior_boulders": placed_boulders,
        "skirt_tiles": skirt_tiles,
        "pave_pocket_tiles": pave_pocket_tiles,
        "rim_barrier_tiles": len(rim_ring),
    }
