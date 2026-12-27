"""Clean, welcoming Private SMP Main Spawn (West sector: X=32..156, Z=32..160).

Builds:
  1. Main Spawn Platform (37x37 chamfered circle, R=18, X=78..114, Z=78..114, floor Y=65)
     - Crisp radial/concentric smooth_stone, stone_bricks, polished_andesite, smooth_sandstone
     - Clean flush openings on N (NPC), W (AFK), S (arrival path), E (KOTH trail)
     - 4 oak seating nooks, 8 slim lantern posts, arrival medallion at Main_Spawn
  2. Small Attractive Centerpiece Fountain ((96, 65, 96), R=3.8)
     - Low tiered basin, submerged froglight + sea_lantern glow, slim copper-trimmed spout
     - Wide-open 360° sightlines past the fountain straight to all 5 NPC bays
  3. NPC Area (19x11 colonnade, X=87..105, Z=65..75, terrace Y=66)
     - 5 recessed 3-wide bays aligned 1:1 with NPC_1..NPC_5, front-visible survival role props
     - Timber-framed side walls with glass_pane windows, gabled fascia rafters & rhythmic copper ridge
  4. AFK Pit (17x17 inner X=54..70, Z=88..104; 19x19 outer rim X=53..71, Z=87..105)
     - Lowered to Y=61, oak wainscoting, 6 interior lantern plinths, central spring pool
     - Escape-proof 2-block balustrade + Y=68 barriers around every non-stair rim cell
     - Flush moss_block border beds & low clustered flora wrapping exterior base
     - Covered pitched-roof East stair entrance with dark-oak arched portal beam (X=71..77, Z=94..98)
  5. Surrounding Landscaping (X=34..156, Z=34..158)
     - Flat welcoming meadow at Y=64, East & South trails ending in a 5x3 welcome pad + twin lanterns
     - 18 varied natural custom trees (oak, birch, cherry) clear of structures & sightlines
     - Tightly clustered 3-6 block garden beds on flush moss patches + 10 grounded moss_carpet froglights

Strictly vanilla-compatible for BOTH Minecraft 1.21.11 and 26.3:
  - Uses minecraft:sandstone_wall (never smooth_sandstone_wall)
  - Uses minecraft:iron_chain[axis=y] (never chain)
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Set, Tuple

import numpy as np

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.material_painter import MaterialPainter, blob_noise_3d_hash
from world_mcp.organics import _place_leaf_cloud, _place_trunk_seg, place_custom_tree
from world_mcp.registry import parse_blockstate
from world_mcp.sparse_world import AIR, Marker, SparseWorld

from .config import (
    AFK_BOUNDS,
    AFK_CX,
    AFK_CZ,
    AFK_ENTRANCE_POS,
    AFK_FLOOR_Y,
    AFK_INNER_HALF,
    AFK_MARKER_POS,
    AFK_MARKER_YAW,
    AFK_OUTER_HALF,
    AFK_RIM_Y,
    AFK_ZONE_BBOX,
    BASE_GROUND_Y,
    FOUNTAIN_RADIUS,
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    NPC_SLOTS,
    NPC_TERRACE_Y,
    NPC_ZONE_BBOX,
    SPAWN_CX,
    SPAWN_CZ,
    SPAWN_FLOOR_Y,
    SPAWN_RADIUS,
    SPAWN_SECTOR_BBOX,
)

# Platform geometry constants
PLAZA_OUTER_R = SPAWN_RADIUS + 0.35   # 18.35 -> exact X=78..114, Z=78..114
PLAZA_FOUNDATION_Y = 60

# Distinct muted vertical back-wall accent strips per NPC bay (no horizontal white stripes)
NPC_ACCENT_BLOCKS: Dict[str, str] = {
    "NPC_1": "minecraft:gray_terracotta",
    "NPC_2": "minecraft:blue_terracotta",
    "NPC_3": "minecraft:green_terracotta",
    "NPC_4": "minecraft:brown_terracotta",
    "NPC_5": "minecraft:purple_terracotta",
}

# 8 slim plaza lantern posts: (x, z, arm_dx, arm_dz) — arm at Y=69, hanging lantern at Y=68
PLAZA_LAMPS: Tuple[Tuple[int, int, int, int], ...] = (
    (92, 80, 1, 0),
    (100, 80, -1, 0),
    (92, 112, 1, 0),
    (100, 112, -1, 0),
    (112, 92, 0, 1),
    (112, 100, 0, -1),
    (80, 92, 0, 1),
    (80, 100, 0, -1),
)

# Trail flank lantern posts: (x, z, arm_dx, arm_dz) — base at Y=65, arm at Y=68, lantern at Y=67
TRAIL_LAMPS: Tuple[Tuple[int, int, int, int], ...] = (
    (128, 93, 0, 1),
    (128, 99, 0, -1),
    (144, 93, 0, 1),
    (144, 99, 0, -1),
    (92, 128, 1, 0),
    (100, 128, -1, 0),
    (92, 144, 1, 0),
    (100, 144, -1, 0),
)

# 18 well-spaced custom trees (strictly clear of platform, NPC roof, AFK pit, trails & sightline)
SPAWN_TREES: Tuple[Tuple[int, int, str, float, int], ...] = (
    (68, 56, "oak", 1.00, 101),
    (48, 70, "birch", 0.95, 102),
    (124, 62, "cherry", 0.92, 103),
    (142, 54, "oak", 1.02, 104),
    (136, 76, "birch", 0.90, 105),
    (148, 116, "oak", 1.00, 106),
    (128, 120, "cherry", 0.90, 107),
    (136, 144, "birch", 0.96, 108),
    (114, 138, "oak", 0.90, 109),
    (72, 128, "cherry", 0.94, 110),
    (46, 122, "oak", 1.00, 111),
    (58, 146, "birch", 0.95, 112),
    # 6 additional organic meadow-framing trees (all >= 14 blocks apart & clear of footprints)
    (44, 52, "oak", 0.96, 113),
    (108, 48, "birch", 0.94, 114),
    (82, 46, "cherry", 0.88, 115),
    (42, 98, "cherry", 0.90, 116),
    (146, 134, "oak", 0.95, 117),
    (82, 148, "oak", 0.92, 118),
)

# 10 hidden ochre_froglight ground lamps capped with moss_carpet inside soft moss tufts
HIDDEN_GROUND_LIGHTS: Tuple[Tuple[int, int], ...] = (
    (121, 92),
    (135, 100),
    (150, 92),
    (92, 121),
    (100, 136),
    (92, 150),
    (82, 74),
    (112, 72),
    (80, 114),
    (112, 114),
)

# Clustered organic garden beds framing corners, trails, NPC flanks & meadow (strictly grass Y=64!)
GARDEN_BEDS: Tuple[Tuple[int, int, str], ...] = (
    (118, 91, "warm"),
    (118, 101, "cool"),
    (133, 91, "mixed"),
    (142, 102, "warm"),
    (90, 119, "cool"),
    (102, 119, "warm"),
    (90, 134, "mixed"),
    (102, 135, "cool"),
    (81, 76, "warm"),
    (111, 76, "cool"),
    (77, 112, "mixed"),
    (115, 112, "warm"),
    (73, 83, "cool"),
    (49, 89, "mixed"),
    (62, 112, "warm"),
    # Extra lush meadow-framing beds
    (84, 61, "cool"),
    (108, 61, "warm"),
    (123, 84, "mixed"),
    (123, 108, "cool"),
    (78, 138, "warm"),
    (114, 126, "mixed"),
    (90, 152, "cool"),
    (102, 152, "warm"),
)


def _place_slim_lamp(
    world: SparseWorld,
    x: int,
    base_y: int,
    z: int,
    arm_dx: int,
    arm_dz: int,
    post_height: int = 3,
) -> None:
    """Place a slim stone-and-spruce lantern post (zero bulky copper mushroom cap)."""
    world.set(x, base_y, z, "minecraft:stone_brick_wall")
    for dy in range(1, post_height + 1):
        world.set(x, base_y + dy, z, "minecraft:spruce_fence")
    top_y = base_y + post_height
    world.set(x + arm_dx, top_y, z + arm_dz, "minecraft:spruce_fence")
    world.set(x + arm_dx, top_y - 1, z + arm_dz, "minecraft:lantern[hanging=true]")


def _place_birch_tree(
    world: SparseWorld,
    pos: Tuple[int, int, int],
    scale: float = 1.0,
    seed: int = 1,
) -> int:
    """Place a slender natural custom birch tree (real birch_wood + birch_leaves)."""
    rng = np.random.default_rng(seed)
    ox, oy, oz = pos
    h = int(round(rng.integers(11, 15) * scale))
    written = 0

    lean_x = float(rng.uniform(-0.8, 0.8)) * scale
    lean_z = float(rng.uniform(-0.8, 0.8)) * scale
    mid = (ox + lean_x * 0.45, oy + h * 0.50, oz + lean_z * 0.45)
    top = (ox + lean_x, oy + h * 0.82, oz + lean_z)

    # Subtle flared root collar
    world.set(ox, oy - 1, oz, "minecraft:birch_wood")
    _place_trunk_seg(world, (ox, oy, oz), mid, 0.45 * scale, 0.35 * scale, "minecraft:birch_wood")
    _place_trunk_seg(world, mid, top, 0.35 * scale, 0.22, "minecraft:birch_wood")

    leaves = ("minecraft:birch_leaves[persistent=true]",)
    # 4 airy ascending birch leaf lobes
    for i in range(4):
        ang = (i / 4.0) * math.tau + float(rng.uniform(-0.35, 0.35))
        dist = float(rng.uniform(1.6, 2.5)) * scale
        ly = oy + h * float(rng.uniform(0.55, 0.78))
        cx = mid[0] + math.cos(ang) * dist
        cz = mid[2] + math.sin(ang) * dist
        _place_trunk_seg(world, (mid[0], ly - 1.0, mid[2]), (cx, ly, cz), 0.22, 0.12, "minecraft:birch_wood")
        written += _place_leaf_cloud(
            world, cx, ly + 0.5, cz,
            2.3 * scale, 1.9 * scale, 2.3 * scale,
            leaves, rng, density=0.80, core_d=0.68,
        )
    # Soft tapered upper crown
    written += _place_leaf_cloud(
        world, top[0], top[1] + 0.6, top[2],
        2.6 * scale, 2.4 * scale, 2.6 * scale,
        leaves, rng, density=0.84, core_d=0.72,
    )
    written += _place_leaf_cloud(
        world, top[0], top[1] + 2.1, top[2],
        1.6 * scale, 1.5 * scale, 1.6 * scale,
        leaves, rng, density=0.86, core_d=0.76,
    )
    return written


def _build_main_platform(world: SparseWorld) -> int:
    """Build the 37x37 chamfered circular Main Spawn Platform (floor Y=65)."""
    cx, cz, fy = SPAWN_CX, SPAWN_CZ, SPAWN_FLOOR_Y
    r_max = PLAZA_OUTER_R
    blocks = 0

    for z in range(cz - SPAWN_RADIUS - 1, cz + SPAWN_RADIUS + 2):
        for x in range(cx - SPAWN_RADIUS - 1, cx + SPAWN_RADIUS + 2):
            dx = x - cx
            dz = z - cz
            r = math.hypot(dx, dz)
            if r > r_max:
                continue

            # Clear air above the platform so grass/leaves/debris never intrude
            for y in range(fy + 1, fy + 9):
                world.set(x, y, z, AIR)

            # Solid masonry foundation down to Y=60
            for y in range(PLAZA_FOUNDATION_Y, fy):
                world.set(x, y, z, "minecraft:stone_bricks" if r > r_max - 1.2 else "minecraft:stone")
                blocks += 1

            # Calm crisp floor pattern (large coherent bands, zero confetti noise!)
            is_cardinal = abs(dx) <= 1 or abs(dz) <= 1
            is_cardinal_border = (abs(dx) == 2 and abs(dz) >= 5) or (abs(dz) == 2 and abs(dx) >= 5)
            if r > 16.8:
                mat = "minecraft:stone_bricks"
            elif is_cardinal:
                mat = "minecraft:polished_andesite"
            elif is_cardinal_border:
                mat = "minecraft:stone_bricks"
            elif 13.2 <= r < 14.3:
                mat = "minecraft:smooth_sandstone"
            elif 8.8 <= r < 10.6:
                mat = "minecraft:polished_andesite"
            elif 5.6 <= r < 6.4:
                mat = "minecraft:smooth_sandstone"
            else:
                mat = "minecraft:smooth_stone"

            world.set(x, fy, z, mat)
            blocks += 1

    # Perimeter curbing at Y=66 around non-opening edges
    for z in range(cz - SPAWN_RADIUS - 1, cz + SPAWN_RADIUS + 2):
        for x in range(cx - SPAWN_RADIUS - 1, cx + SPAWN_RADIUS + 2):
            dx = x - cx
            dz = z - cz
            r = math.hypot(dx, dz)
            if not (17.2 < r <= r_max):
                continue
            # Check if this rim cell belongs to one of the 4 clean openings (centered on 96)
            in_n_open = dz < -12 and abs(dx) <= 2   # N -> NPC Area (X=94..98)
            in_s_open = dz > 12 and abs(dx) <= 2    # S -> Arrival path (X=94..98)
            in_e_open = dx > 12 and abs(dz) <= 2    # E -> KOTH trail (Z=94..98)
            in_w_open = dx < -12 and abs(dz) <= 2   # W -> AFK entrance (Z=94..98)
            if in_n_open or in_s_open or in_e_open or in_w_open:
                continue

            # Subtle sturdy corner/flank piers right beside each opening, crisp low slab elsewhere
            is_flank = (
                (abs(dx) == 3 and abs(dz) >= 16)
                or (abs(dz) == 3 and abs(dx) >= 16)
            )
            world.set(x, fy + 1, z, "minecraft:stone_bricks" if is_flank else "minecraft:stone_brick_slab[type=bottom]")
            blocks += 1

    # Subtle flush arrival medallion at MAIN_SPAWN_POS = (96, 66, 108) (floor at Y=65)
    mx, my, mz = MAIN_SPAWN_POS
    for dz in range(-1, 2):
        for dx in range(-1, 2):
            if dx == 0 and dz == 0:
                world.set(mx, my - 1, mz, "minecraft:chiseled_stone_bricks")
            elif dx == 0 or dz == 0:
                world.set(mx + dx, my - 1, mz + dz, "minecraft:smooth_sandstone")
            else:
                world.set(mx + dx, my - 1, mz + dz, "minecraft:polished_andesite")

    # 4 cozy oak_stairs seating nooks tucked on the outer diagonals (wide-open center!)
    nooks = [
        # NE
        [(106, 85, "north"), (107, 86, "east"), (108, 87, "east")],
        # NW
        [(86, 85, "north"), (85, 86, "west"), (84, 87, "west")],
        # SE
        [(106, 107, "south"), (107, 106, "east"), (108, 105, "east")],
        # SW
        [(86, 107, "south"), (85, 106, "west"), (84, 105, "west")],
    ]
    nook_pads = [
        (106, 86), (107, 87),
        (86, 86), (85, 87),
        (106, 106), (107, 105),
        (86, 106), (85, 105),
    ]
    for sx, sz, facing in (item for group in nooks for item in group):
        world.set(sx, fy, sz, "minecraft:oak_planks")
        world.set(sx, fy + 1, sz, f"minecraft:oak_stairs[facing={facing},half=bottom]")
        blocks += 1
    for px, pz in nook_pads:
        world.set(px, fy, pz, "minecraft:oak_planks")
    # Small potted accent on the outer end of each nook pair
    for px, pz in ((105, 85), (87, 85), (105, 107), (87, 107)):
        world.set(px, fy + 1, pz, "minecraft:potted_oxeye_daisy")

    # 8 slim lantern posts flanking the 4 cardinal paths
    for lx, lz, adx, adz in PLAZA_LAMPS:
        _place_slim_lamp(world, lx, fy + 1, lz, adx, adz, post_height=3)
        blocks += 6

    return blocks


def _build_fountain(world: SparseWorld) -> int:
    """Build the compact attractive centerpiece fountain at (96, 65, 96), R=3.8."""
    cx, cz, fy = SPAWN_CX, SPAWN_CZ, SPAWN_FLOOR_Y
    r_outer = FOUNTAIN_RADIUS
    r_water = 2.95
    blocks = 0

    for dz in range(-4, 5):
        for dx in range(-4, 5):
            r = math.hypot(dx, dz)
            if r > r_outer:
                continue
            x, z = cx + dx, cz + dz
            if r > r_water:
                # Crisp low circular basin rim (0.5 blocks above plaza for open 360° sightlines)
                world.set(x, fy - 1, z, "minecraft:stone_bricks")
                world.set(x, fy, z, "minecraft:stone_bricks" if (abs(dx) + abs(dz)) % 2 == 0 else "minecraft:smooth_stone")
                # Keep rim cohesive: stone_bricks on outer ring, smooth_stone cardinal highlights
                rim_blk = "minecraft:smooth_stone" if (dx == 0 or dz == 0) else "minecraft:stone_bricks"
                world.set(x, fy, z, rim_blk)
                world.set(x, fy + 1, z, "minecraft:stone_brick_slab[type=bottom]")
                blocks += 2
            else:
                # Submerged glowing basin floor at Y=64 + calm water[level=0] at Y=65
                if (abs(dx) == 2 and dz == 0) or (abs(dz) == 2 and dx == 0):
                    bed = "minecraft:ochre_froglight[axis=y]"
                elif abs(dx) == 1 and abs(dz) == 1:
                    bed = "minecraft:sea_lantern"
                else:
                    bed = "minecraft:polished_andesite"
                world.set(x, fy - 1, z, bed)
                world.set(x, fy, z, "minecraft:water[level=0]")
                world.set(x, fy + 1, z, AIR)
                blocks += 2

    # Slim central pedestal with copper catch bowl & physically supported bubbling spout
    world.set(cx, fy, cz, "minecraft:chiseled_stone_bricks")
    world.set(cx, fy + 1, cz, "minecraft:chiseled_stone_bricks")
    world.set(cx, fy + 2, cz, "minecraft:stone_brick_wall")
    world.set(cx, fy + 3, cz, "minecraft:chiseled_stone_bricks")
    for adx, adz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        world.set(cx + adx, fy + 3, cz + adz, "minecraft:weathered_cut_copper_slab[type=top,waterlogged=true]")
    world.set(cx, fy + 4, cz, "minecraft:stone_brick_wall[waterlogged=true]")
    world.set(cx, fy + 5, cz, "minecraft:weathered_cut_copper_slab[type=bottom]")
    blocks += 10
    return blocks


def _build_npc_area(world: SparseWorld) -> int:
    """Build the clean, intimate 19x11 timber-and-stone NPC colonnade (5 lit bays)."""
    ty = NPC_TERRACE_Y
    blocks = 0

    # Clear volume cleanly before constructing
    world.fill_box(85, ty + 1, 64, 107, 77, 76, AIR)

    # Flush connecting apron (Y=65) between Spawn platform North rim and NPC front stairs
    for z in range(75, 81):
        for x in range(86, 107):
            # Don't overwrite Spawn platform's circular floor inside R=17.2
            if math.hypot(x - SPAWN_CX, z - SPAWN_CZ) < 17.2:
                continue
            for y in range(PLAZA_FOUNDATION_Y, SPAWN_FLOOR_Y):
                world.set(x, y, z, "minecraft:stone_bricks")
            apron_mat = "minecraft:polished_andesite" if x in (88, 92, 96, 100, 104) else "minecraft:smooth_stone"
            world.set(x, SPAWN_FLOOR_Y, z, apron_mat)
            world.set(x, SPAWN_FLOOR_Y + 1, z, AIR)
            blocks += 1

    # Main raised terrace (X=86..106, Z=65..74, Y=66) with solid stone foundation down to Y=60
    for z in range(65, 75):
        for x in range(86, 107):
            for y in range(PLAZA_FOUNDATION_Y, ty):
                world.set(x, y, z, "minecraft:stone_bricks" if (z in (65, 74) or x in (86, 106)) else "minecraft:stone")
            # Floor pattern: stone_bricks border, smooth_stone porch, bay runners in polished_andesite
            if x in (86, 106) or z == 65:
                fmat = "minecraft:stone_bricks"
            elif z == 74:
                fmat = "minecraft:smooth_stone"
            elif x in (88, 92, 96, 100, 104) and 67 <= z <= 73:
                fmat = "minecraft:polished_andesite"
            else:
                fmat = "minecraft:smooth_stone"
            world.set(x, ty, z, fmat)
            blocks += 1

    # Wide smooth front stairs at Z=75 (X=87..105) descending Y=66 -> Y=65
    for x in range(87, 106):
        world.set(x, SPAWN_FLOOR_Y, 75, "minecraft:stone_bricks")
        world.set(x, ty, 75, "minecraft:polished_andesite_stairs[facing=north,half=bottom]")
        blocks += 2
    # Clean end cheek caps on the stairs at X=86 and X=106
    for cx_end in (86, 106):
        world.set(cx_end, SPAWN_FLOOR_Y, 75, "minecraft:stone_bricks")
        world.set(cx_end, ty, 75, "minecraft:stone_brick_slab[type=bottom]")

    # Exterior back wall (Z=65) & inner bay back wall (Z=66)
    for x in range(86, 107):
        # Solid exterior back cladding
        world.set(x, ty + 1, 65, "minecraft:stone_bricks")
        world.set(x, ty + 2, 65, "minecraft:spruce_planks")
        world.set(x, ty + 3, 65, "minecraft:spruce_planks")
        world.set(x, ty + 4, 65, "minecraft:spruce_planks")
        # Inner wall
        world.set(x, ty + 1, 66, "minecraft:stone_bricks")
        world.set(x, ty + 2, 66, "minecraft:spruce_planks")
        world.set(x, ty + 3, 66, "minecraft:spruce_planks")
        world.set(x, ty + 4, 66, "minecraft:spruce_planks")
        blocks += 8

    # Dividing pilasters & back buttresses at X=86, 90, 94, 98, 102, 106
    pilaster_xs = (86, 90, 94, 98, 102, 106)
    for px in pilaster_xs:
        for y in range(ty + 1, ty + 5):
            # Back exterior buttress
            world.set(px, y, 65, "minecraft:stone_bricks" if y == ty + 1 else "minecraft:stripped_spruce_log[axis=y]")
            # Back interior pilaster
            world.set(px, y, 66, "minecraft:stripped_spruce_log[axis=y]")
            # Front colonnade pillar
            world.set(px, y, 70, "minecraft:stripped_spruce_log[axis=y]")
            blocks += 3
        # Solid stone plinth ring at the base of front pillars? Keep Y=67 as timber for crisp openness

    # Textured stone-and-timber side end walls at X=86 and X=106 (Z=67..69) with framed glass_pane windows
    for ex in (86, 106):
        out_x = 85 if ex == 86 else 107
        out_face = "west" if ex == 86 else "east"
        sill_face = "east" if ex == 86 else "west"
        for z in range(67, 70):
            world.set(ex, ty + 1, z, "minecraft:polished_andesite" if z == 68 else "minecraft:stone_bricks")
            if z == 68:
                world.set(ex, ty + 2, z, "minecraft:glass_pane")
                world.set(ex, ty + 3, z, "minecraft:glass_pane")
            else:
                world.set(ex, ty + 2, z, "minecraft:spruce_planks")
                world.set(ex, ty + 3, z, "minecraft:spruce_planks")
            world.set(ex, ty + 4, z, "minecraft:spruce_log[axis=z]")
            blocks += 4
        # Grounded stone sill plinth + subtle open dark-oak shutter accents framing the side window
        for sy in range(BASE_GROUND_Y, ty + 1):
            world.set(out_x, sy, 68, "minecraft:stone_bricks")
        world.set(out_x, ty + 1, 68, f"minecraft:stone_brick_stairs[facing={sill_face},half=bottom]")
        for sz in (67, 69):
            world.set(out_x, ty + 2, sz, f"minecraft:dark_oak_trapdoor[facing={out_face},half=bottom,open=true]")
            world.set(out_x, ty + 3, sz, f"minecraft:dark_oak_trapdoor[facing={out_face},half=bottom,open=true]")
        blocks += 5

    # Front header beam (Y=71, Z=70) + warm ceiling soffit (Y=71, Z=66..69)
    for x in range(86, 107):
        world.set(x, ty + 5, 70, "minecraft:spruce_log[axis=x]")
        world.set(x, ty + 5, 65, "minecraft:spruce_log[axis=x]")
        for z in range(66, 70):
            world.set(x, ty + 5, z, "minecraft:spruce_planks")
        blocks += 6

    # Populate the 5 individual recessed NPC bays 1:1 with NPC_SLOTS
    for name, nx, ny, nz, _yaw, role_prop in NPC_SLOTS:
        # 3x3 crisp podium flush at terrace Y=66
        for dz in range(-1, 2):
            for dx in range(-1, 2):
                pmat = "minecraft:chiseled_stone_bricks" if (dx == 0 and dz == 0) else "minecraft:polished_andesite"
                world.set(nx + dx, ty, nz + dz, pmat)

        # Subtle vertical muted terracotta accent strip on back wall behind each NPC
        accent = NPC_ACCENT_BLOCKS.get(name, "minecraft:gray_terracotta")
        for ay in range(ty + 1, ty + 4):
            world.set(nx, ay, 66, accent)

        # Chamfered timber arch corbels flanking the front bay header
        world.set(nx - 1, ty + 4, 70, "minecraft:spruce_stairs[facing=west,half=top]")
        world.set(nx + 1, ty + 4, 70, "minecraft:spruce_stairs[facing=east,half=top]")

        # Warm hanging lantern directly beneath the solid front beam (Z=70, Y=70)
        world.set(nx, ty + 4, 70, "minecraft:lantern[hanging=true]")

        # Distinct survival role props positioned forward at Z=69 (clearly visible from courtyard!)
        # NEVER blocking NPC standing air (nx, 67..69, 68) or front approach (nx, 67..69, 69)!
        if role_prop == "anvil":
            world.set(nx - 1, ny, 69, "minecraft:anvil[facing=south]")
            world.set(nx + 1, ny, 69, "minecraft:smithing_table")
        elif role_prop == "lectern":
            world.set(nx - 1, ny, 69, "minecraft:lectern[facing=south]")
            world.set(nx + 1, ny, 69, "minecraft:bookshelf")
        elif role_prop == "barrel":
            world.set(nx - 1, ny, 69, "minecraft:barrel[facing=up]")
            world.set_block_entity(nx - 1, ny, 69, {"id": "minecraft:barrel", "Items": []})
            world.set(nx + 1, ny, 69, "minecraft:barrel[facing=up]")
            world.set_block_entity(nx + 1, ny, 69, {"id": "minecraft:barrel", "Items": []})
            world.set(nx + 1, ny + 1, 69, "minecraft:lantern[hanging=false]")
        elif role_prop == "crafting_table":
            world.set(nx - 1, ny, 69, "minecraft:crafting_table")
            world.set(nx + 1, ny, 69, "minecraft:barrel[facing=up]")
            world.set_block_entity(nx + 1, ny, 69, {"id": "minecraft:barrel", "Items": []})
        elif role_prop == "cauldron":
            world.set(nx - 1, ny, 69, "minecraft:water_cauldron[level=3]")
            world.set(nx + 1, ny, 69, "minecraft:composter")

        # Guarantee 100% open, bright standing air for NPC and front approach
        for cy in range(ny, ny + 3):
            world.set(nx, cy, nz, AIR)
            world.set(nx, cy, nz + 1, AIR)
            world.set(nx, cy, 67, AIR)

    # Smooth crisp pitched gable roof (X=85..107, Z=64..71, symmetric 8-deep)
    # Dark-oak bargeboards & bay-aligned rafter ribs break up the shed silhouette!
    roof_rows = (
        (64, 71, "south"),
        (65, 72, "south"),
        (66, 73, "south"),
        (67, 74, "south"),
        (68, 74, "north"),
        (69, 73, "north"),
        (70, 72, "north"),
        (71, 71, "north"),
    )
    rib_xs = {85, 90, 94, 98, 102, 107}
    for rz, ry, rface in roof_rows:
        for x in range(85, 108):
            is_barge = x in (85, 107)
            is_rib = x in rib_xs
            mat = f"minecraft:dark_oak_stairs[facing={rface},half=bottom]" if is_rib else f"minecraft:spruce_stairs[facing={rface},half=bottom]"
            world.set(x, ry, rz, mat)
            blocks += 1
            # Solid watertight backing directly under upper sloped rows so zero sky peeks through
            if ry >= 72 and not is_barge:
                world.set(x, ry - 1, rz, "minecraft:spruce_planks")

    # Overhanging gable fascia rafters & pilaster-aligned eave corbel tails (breaks up horizontal box edge)
    for px in pilaster_xs:
        world.set(px, 70, 71, "minecraft:dark_oak_stairs[facing=north,half=top]")
        world.set(px, 70, 64, "minecraft:dark_oak_stairs[facing=south,half=top]")
        blocks += 2
    for gx in (85, 107):
        world.set(gx, 70, 64, "minecraft:dark_oak_slab[type=top]")
        world.set(gx, 70, 71, "minecraft:dark_oak_slab[type=top]")
        for rz, ry in ((65, 71), (66, 72), (67, 73), (68, 73), (69, 72), (70, 71)):
            world.set(gx, ry, rz, "minecraft:dark_oak_slab[type=top]")
        blocks += 8

    # Rhythmic weathered_cut_copper ridge cap along peak (Z=67..68, Y=75..76)
    # Gable finials at X=85, 107; subtle patina ribs at X=90, 94, 98, 102; hero crest over NPC_3 (X=95..97)
    for x in range(85, 108):
        for rz in (67, 68):
            if x in (85, 107):
                world.set(x, 75, rz, "minecraft:weathered_cut_copper")
                world.set(x, 76, rz, "minecraft:weathered_cut_copper_slab[type=bottom]")
            elif x == 96:
                world.set(x, 75, rz, "minecraft:weathered_cut_copper")
                world.set(x, 76, rz, "minecraft:oxidized_cut_copper_slab[type=bottom]")
            elif x in (95, 97):
                world.set(x, 75, rz, "minecraft:weathered_cut_copper")
            elif x in (90, 94, 98, 102):
                world.set(x, 75, rz, "minecraft:oxidized_cut_copper_slab[type=bottom]")
            else:
                world.set(x, 75, rz, "minecraft:weathered_cut_copper_slab[type=bottom]")
            blocks += 1

    # Solid gable end wall infill at X=86 and X=106 with stripped_spruce_log vertical trim
    for gx in (86, 106):
        for rz in (66, 67, 68, 69):
            gmat = "minecraft:stripped_spruce_log[axis=y]" if rz in (67, 68) else "minecraft:spruce_planks"
            world.set(gx, 72, rz, gmat)
        for rz in (67, 68):
            world.set(gx, 73, rz, "minecraft:stripped_spruce_log[axis=y]")
        world.set(gx, 71, 70, "minecraft:stone_bricks")
        world.set(gx, 71, 65, "minecraft:stone_bricks")

    return blocks


def _build_afk_pit(world: SparseWorld) -> int:
    """Build the 17x17 sunken escape-proof AFK Pit with covered pitched East stairs."""
    cx, cz = AFK_CX, AFK_CZ
    ih, oh = AFK_INNER_HALF, AFK_OUTER_HALF   # 8, 9
    fy, ry = AFK_FLOOR_Y, AFK_RIM_Y           # 61, 65
    x0_out, x1_out = cx - oh, cx + oh         # 53, 71
    z0_out, z1_out = cz - oh, cz + oh         # 87, 105
    blocks = 0

    # Clear pit interior & stair corridor cleanly
    world.fill_box(cx - ih, fy + 1, cz - ih, cx + ih, ry + 5, cz + ih, AIR)
    world.fill_box(71, fy + 1, 95, 77, 70, 97, AIR)

    # Solid masonry foundation down to Y=57 under full 19x19 footprint
    for z in range(z0_out, z1_out + 1):
        for x in range(x0_out, x1_out + 1):
            for y in range(57, fy):
                world.set(x, y, z, "minecraft:stone_bricks" if (x in (x0_out, x1_out) or z in (z0_out, z1_out)) else "minecraft:stone")
                blocks += 1

    # Inner floor (Y=61): crisp oak/smooth_stone/polished_andesite concentric design + 3x3 spring pool
    for z in range(cz - ih, cz + ih + 1):
        for x in range(cx - ih, cx + ih + 1):
            dx, dz = abs(x - cx), abs(z - cz)
            if dx <= 1 and dz <= 1:
                # Central 3x3 glowing shallow spring pool
                bed = "minecraft:ochre_froglight[axis=y]" if (dx == 0 and dz == 0) or (dx == 1 and dz == 1) else "minecraft:polished_andesite"
                world.set(x, fy - 1, z, bed)
                world.set(x, fy, z, "minecraft:water[level=0]")
            elif dx <= 2 and dz <= 2:
                world.set(x, fy, z, "minecraft:stone_bricks")
            elif dx <= 1 or dz <= 1:
                world.set(x, fy, z, "minecraft:polished_andesite")
            elif max(dx, dz) >= 7:
                world.set(x, fy, z, "minecraft:oak_planks")
            else:
                world.set(x, fy, z, "minecraft:smooth_stone")
            blocks += 1

    # 4 corner hidden ochre_froglights capped with moss_carpet for guaranteed mob-proofing
    for fx, fz in ((cx - ih, cz - ih), (cx + ih, cz - ih), (cx - ih, cz + ih), (cx + ih, cz + ih)):
        world.set(fx, fy, fz, "minecraft:ochre_froglight[axis=y]")
        world.set(fx, fy + 1, fz, "minecraft:moss_carpet")

    # Built-in oak_stairs benches tucked along N, S, and W walls (clear corners & stairs!)
    for bx in range(cx - 4, cx + 5):
        world.set(bx, fy + 1, cz - ih, "minecraft:oak_stairs[facing=north,half=bottom]")
        world.set(bx, fy + 1, cz + ih, "minecraft:oak_stairs[facing=south,half=bottom]")
    for bz in range(cz - 4, cz + 5):
        world.set(cx - ih, fy + 1, bz, "minecraft:oak_stairs[facing=west,half=bottom]")

    # Perimeter interior walls (Y=61..65) + escape-proof 2-block balustrade (Y=66..67) + barrier (Y=68)
    for z in range(z0_out, z1_out + 1):
        for x in range(x0_out, x1_out + 1):
            on_edge = x in (x0_out, x1_out) or z in (z0_out, z1_out)
            if not on_edge:
                continue
            # East stair doorway opening (X=71, Z=95..97)
            if x == x1_out and 95 <= z <= 97:
                continue

            world.set(x, fy, z, "minecraft:stone_bricks")
            world.set(x, fy + 1, z, "minecraft:stone_bricks")
            world.set(x, fy + 2, z, "minecraft:oak_planks")
            world.set(x, fy + 3, z, "minecraft:oak_planks")
            world.set(x, ry, z, "minecraft:smooth_stone")
            blocks += 5

            is_corner = x in (x0_out, x1_out) and z in (z0_out, z1_out)
            is_pier = (
                is_corner
                or (x in (x0_out, x1_out) and (z - z0_out) % 6 == 0)
                or (z in (z0_out, z1_out) and (x - x0_out) % 6 == 0)
            )
            if is_corner:
                world.set(x, ry + 1, z, "minecraft:stone_bricks")
                world.set(x, ry + 2, z, "minecraft:stone_bricks")
                world.set(x, ry + 3, z, "minecraft:lantern[hanging=false]")
                world.set(x, ry + 4, z, "minecraft:barrier")
            elif is_pier:
                world.set(x, ry + 1, z, "minecraft:stone_bricks")
                world.set(x, ry + 2, z, "minecraft:stone_bricks")
                world.set(x, ry + 3, z, "minecraft:barrier")
            else:
                world.set(x, ry + 1, z, "minecraft:stone_bricks")
                world.set(x, ry + 2, z, "minecraft:oak_fence")
                world.set(x, ry + 3, z, "minecraft:barrier")
            blocks += 3

    # 6 warm interior lantern plinths flanking the oak benches (zero stubby exterior buttresses!)
    interior_lanterns = (
        (57, cz - ih),
        (67, cz - ih),
        (57, cz + ih),
        (67, cz + ih),
        (cx - ih, 91),
        (cx - ih, 101),
    )
    for lx, lz in interior_lanterns:
        world.set(lx, fy + 1, lz, "minecraft:chiseled_stone_bricks")
        world.set(lx, fy + 2, lz, "minecraft:lantern[hanging=false]")
        world.set(lx, fy + 3, lz, AIR)
        blocks += 2

    # Soft flush moss_block border beds + low clustered flora (<= 1 block tall, zero parkour escape!)
    bed_rng = np.random.default_rng(771)
    afk_flora = (
        "minecraft:azalea",
        "minecraft:flowering_azalea",
        "minecraft:fern",
        "minecraft:short_grass",
        "minecraft:dandelion",
        "minecraft:poppy",
        "minecraft:oxeye_daisy",
        "minecraft:cornflower",
        "minecraft:moss_carpet",
    )
    for z in range(z0_out - 2, z1_out + 3):
        for x in range(x0_out - 2, x1_out + 3):
            # Inside pit or outer walls
            if x0_out <= x <= x1_out and z0_out <= z <= z1_out:
                continue
            # Keep East stair entrance/body clear
            if x >= 71 and 94 <= z <= 98:
                continue
            # Keep Spawn platform rim clear
            if math.hypot(x - SPAWN_CX, z - SPAWN_CZ) <= PLAZA_OUTER_R + 0.5:
                continue
            dx_pit = max(x0_out - x, 0, x - x1_out)
            dz_pit = max(z0_out - z, 0, z - z1_out)
            d_pit = max(dx_pit, dz_pit)
            # Also softly hug the outer cheek walls of the covered East stair corridor
            along_stair = 72 <= x <= 76 and z in (93, 99)
            if not along_stair:
                if d_pit > 2:
                    continue
                if d_pit == 2 and blob_noise_3d_hash(x, BASE_GROUND_Y, z, scale=3.2, seed=131) <= 0.42:
                    continue
            world.set(x, BASE_GROUND_Y, z, "minecraft:moss_block")
            world.set(x, BASE_GROUND_Y + 1, z, AIR)
            world.set(x, BASE_GROUND_Y + 2, z, AIR)
            if along_stair:
                if (x + z) % 2 == 0:
                    world.set(x, BASE_GROUND_Y + 1, z, "minecraft:fern" if x % 2 == 0 else "minecraft:oxeye_daisy")
            elif d_pit == 1:
                if bed_rng.random() < 0.72:
                    world.set(x, BASE_GROUND_Y + 1, z, afk_flora[int(bed_rng.integers(0, len(afk_flora)))])
            else:
                if bed_rng.random() < 0.48:
                    world.set(x, BASE_GROUND_Y + 1, z, afk_flora[int(bed_rng.integers(2, len(afk_flora)))])
            blocks += 1

    # Covered East stair entrance & exit (X=71..77, Z=94..98) connecting flush to Spawn West opening
    # Ensure exact landing tiles at X=78 (Z=94..98) are filled solidly flush at Y=65
    for z in range(94, 99):
        for y in range(PLAZA_FOUNDATION_Y, SPAWN_FLOOR_Y):
            world.set(78, y, z, "minecraft:stone_bricks")
        world.set(78, SPAWN_FLOOR_Y, z, "minecraft:polished_andesite" if 95 <= z <= 97 else "minecraft:stone_bricks")

    # Stair solid foundation & descending steps (0.5-block smooth step each tile!)
    step_spec = {
        77: ("smooth_stone", 65),
        76: ("smooth_stone", 65),
        75: ("stone_brick_stairs[facing=east,half=bottom]", 65),
        74: ("stone_brick_stairs[facing=east,half=bottom]", 64),
        73: ("stone_brick_stairs[facing=east,half=bottom]", 63),
        72: ("stone_brick_stairs[facing=east,half=bottom]", 62),
        71: ("smooth_stone", 61),
    }
    for sx, (sblk, sy) in step_spec.items():
        for sz in (95, 96, 97):
            for y in range(58, sy):
                world.set(sx, y, sz, "minecraft:stone_bricks")
            world.set(sx, sy, sz, f"minecraft:{sblk}")
            for cy in range(sy + 1, 69):
                world.set(sx, cy, sz, AIR)
            blocks += 1

    # Solid cheek walls at Z=94 and Z=98 (X=71..77) + corner timber posts up to roof plate Y=69
    for cz_wall in (94, 98):
        for sx in range(71, 78):
            for y in range(58, 66):
                world.set(sx, y, cz_wall, "minecraft:stone_bricks")
            if sx == 77:
                world.set(sx, 66, cz_wall, "minecraft:stone_bricks")
                world.set(sx, 67, cz_wall, "minecraft:dark_oak_log[axis=y]")
                world.set(sx, 68, cz_wall, "minecraft:dark_oak_log[axis=y]")
                world.set(sx, 69, cz_wall, "minecraft:dark_oak_log[axis=y]")
            elif sx in (71, 74):
                world.set(sx, 66, cz_wall, "minecraft:stone_bricks")
                world.set(sx, 67, cz_wall, "minecraft:stripped_spruce_log[axis=y]")
                world.set(sx, 68, cz_wall, "minecraft:stripped_spruce_log[axis=y]")
                world.set(sx, 69, cz_wall, "minecraft:spruce_log[axis=x]")
            else:
                world.set(sx, 66, cz_wall, "minecraft:stone_bricks")
                world.set(sx, 67, cz_wall, "minecraft:oak_planks")
                world.set(sx, 68, cz_wall, "minecraft:oak_fence")
                world.set(sx, 69, cz_wall, "minecraft:spruce_log[axis=x]")
            blocks += 4

    # Interior crossbeam at X=72 (Y=69) supporting inner hanging lantern
    for sz in (95, 96, 97):
        world.set(72, 69, sz, "minecraft:spruce_log[axis=z]")
    world.set(72, 68, 96, "minecraft:lantern[hanging=true]")

    # Crisp dark-oak arched portal beam + hanging lantern framing East entrance where it meets Spawn
    for sz in (95, 96, 97):
        world.set(77, 69, sz, "minecraft:dark_oak_log[axis=z]")
    world.set(77, 68, 95, "minecraft:dark_oak_stairs[facing=north,half=top]")
    world.set(77, 68, 97, "minecraft:dark_oak_stairs[facing=south,half=top]")
    world.set(77, 68, 96, "minecraft:lantern[hanging=true]")
    # Subtle projecting dark-oak visor lip at X=78 (Y=69) crowning the Spawn platform doorway
    for sz in range(94, 99):
        world.set(78, 69, sz, "minecraft:dark_oak_slab[type=top]")

    # Clean pitched timber gable roof over stairs (X=71..77, Z=93..99, ridge at Z=96)
    stair_roof_rows = (
        (93, 69, "south"),
        (94, 70, "south"),
        (95, 71, "south"),
        (96, 71, None),   # central solid beam under copper ridge
        (97, 71, "north"),
        (98, 70, "north"),
        (99, 69, "north"),
    )
    for rz, ry, rface in stair_roof_rows:
        for sx in range(71, 78):
            if rface is None:
                world.set(sx, ry, rz, "minecraft:dark_oak_planks")
                world.set(sx, ry + 1, rz, "minecraft:weathered_cut_copper_slab[type=bottom]")
            else:
                is_barge = sx in (71, 77)
                mat = f"minecraft:dark_oak_stairs[facing={rface},half=bottom]" if is_barge else f"minecraft:spruce_stairs[facing={rface},half=bottom]"
                world.set(sx, ry, rz, mat)
                if ry == 70 and not is_barge:
                    world.set(sx, 69, rz, "minecraft:spruce_planks")
            blocks += 1

    # Gable triangle infill at X=71 and X=77
    for gx in (71, 77):
        world.set(gx, 70, 95, "minecraft:spruce_planks")
        world.set(gx, 70, 96, "minecraft:spruce_planks")
        world.set(gx, 70, 97, "minecraft:spruce_planks")

    # Guarantee clear air directly around AFK marker & entrance marker
    for mx, my, mz in (AFK_MARKER_POS, AFK_ENTRANCE_POS):
        world.set(mx, my, mz, AIR)
        world.set(mx, my + 1, mz, AIR)

    return blocks


def _is_protected_from_foliage(x: int, y: int, z: int) -> bool:
    """True if voxel lies over/inside any structure, roof, stair, pit, or trail."""
    # NPC area + roof + generous buffer
    if 83 <= x <= 109 and 62 <= z <= 78 and y >= 65:
        return True
    # AFK pit + stair roof + buffer
    if 51 <= x <= 79 and 85 <= z <= 107 and y >= 60:
        return True
    # Main Spawn Platform + openings
    if math.hypot(x - SPAWN_CX, z - SPAWN_CZ) <= PLAZA_OUTER_R + 1.5 and y >= 65:
        return True
    # East trail corridor
    if 114 <= x <= 156 and 92 <= z <= 100 and y <= 72:
        return True
    # South arrival path corridor + welcome landing pad
    if 92 <= x <= 100 and 114 <= z <= 157 and y <= 72:
        return True
    return False


def _build_landscaping(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build flat welcoming trails, 18 varied custom trees, clustered beds, welcome pad & grounded lights."""
    gy = BASE_GROUND_Y  # 64
    rng = np.random.default_rng(2026)

    # Flush step-down threshold stairs at East (X=115) and South (Z=115) openings (Y=65 -> Y=64)
    for z in range(94, 99):
        world.set(115, gy, z, "minecraft:stone_bricks")
        world.set(115, gy + 1, z, "minecraft:stone_brick_stairs[facing=west,half=bottom]")
        world.set(115, gy + 2, z, AIR)
    for x in range(94, 99):
        world.set(x, gy, 115, "minecraft:stone_bricks")
        world.set(x, gy + 1, 115, "minecraft:stone_brick_stairs[facing=north,half=bottom]")
        world.set(x, gy + 2, 115, AIR)

    # Crisp organic dirt_path + coarse_dirt + subtle gravel connector trails (East -> KOTH, South -> Welcome Pad)
    trail_blocks = 0
    for x in range(116, 157):
        for z in range(92, 101):
            dist = abs(z - 96.0)
            edge_n = (blob_noise_3d_hash(x, gy, z, scale=5.5, seed=41) - 0.5) * 1.15
            if dist <= 1.85 + edge_n:
                if x <= 118 and dist <= 1.6:
                    mat = "minecraft:gravel"
                elif dist > 1.35:
                    mat = "minecraft:coarse_dirt"
                else:
                    n = blob_noise_3d_hash(x, gy, z, scale=4.2, seed=73)
                    mat = "minecraft:gravel" if n > 0.78 else ("minecraft:coarse_dirt" if n < 0.24 else "minecraft:dirt_path")
                world.set(x, gy, z, mat)
                world.set(x, gy + 1, z, AIR)
                trail_blocks += 1

    for z in range(116, 154):
        for x in range(92, 101):
            dist = abs(x - 96.0)
            edge_n = (blob_noise_3d_hash(x, gy, z, scale=5.5, seed=53) - 0.5) * 1.15
            if dist <= 2.05 + edge_n:
                if z <= 118 and dist <= 1.8:
                    mat = "minecraft:gravel"
                elif dist > 1.55:
                    mat = "minecraft:coarse_dirt"
                else:
                    n = blob_noise_3d_hash(x, gy, z, scale=4.2, seed=89)
                    mat = "minecraft:gravel" if n > 0.78 else ("minecraft:coarse_dirt" if n < 0.24 else "minecraft:dirt_path")
                world.set(x, gy, z, mat)
                world.set(x, gy + 1, z, AIR)
                trail_blocks += 1

    # Welcoming 5x3 stone_bricks/polished_andesite landing pad terminating South arrival trail cleanly at Z=156
    for pz in range(154, 157):
        for px in range(94, 99):
            if px in (94, 98) or pz == 156:
                pmat = "minecraft:stone_bricks"
            elif px == 96 and pz == 155:
                pmat = "minecraft:chiseled_stone_bricks"
            else:
                pmat = "minecraft:polished_andesite"
            world.set(px, gy, pz, pmat)
            for cy in range(gy + 1, gy + 5):
                world.set(px, cy, pz, AIR)
            trail_blocks += 1
    # Twin flank lanterns welcoming players at the South landing pad
    _place_slim_lamp(world, 93, gy + 1, 155, 1, 0, post_height=2)
    _place_slim_lamp(world, 99, gy + 1, 155, -1, 0, post_height=2)

    # Slim flank trail lamps matching the Spawn platform lamp design
    for lx, lz, adx, adz in TRAIL_LAMPS:
        _place_slim_lamp(world, lx, gy + 1, lz, adx, adz, post_height=2)

    # 18 varied natural custom trees (oak, birch, cherry)
    tree_blocks = 0
    for tx, tz, species, scale, seed in SPAWN_TREES:
        if species == "birch":
            tree_blocks += _place_birch_tree(world, (tx, gy + 1, tz), scale=scale, seed=seed)
        else:
            tree_blocks += place_custom_tree(world, (tx, gy + 1, tz), species=species, scale=scale, seed=seed)

    # Post-tree safety sweep: guarantee ZERO stray leaves, moss_carpet, or pink_petals intrude on roofs, walls, pit, rim, or paths
    cleared_foliage = 0
    for wx, wy, wz, st in list(world.iter_region_voxels((34, gy + 1, 34, 156, 92, 158))):
        nm, _ = parse_blockstate(st)
        if nm.endswith("_leaves") and _is_protected_from_foliage(wx, wy, wz):
            world.set(wx, wy, wz, AIR)
            cleared_foliage += 1
        elif nm == "moss_carpet" and math.hypot(wx - SPAWN_CX, wz - SPAWN_CZ) <= PLAZA_OUTER_R + 2.5:
            below_nm, _ = parse_blockstate(world.get(wx, wy - 1, wz))
            if below_nm != "moss_block":
                world.set(wx, wy, wz, AIR)
                cleared_foliage += 1
        elif nm == "pink_petals":
            below_nm, _ = parse_blockstate(world.get(wx, wy - 1, wz))
            if below_nm not in ("grass_block", "dirt", "moss_block"):
                world.set(wx, wy, wz, AIR)
                cleared_foliage += 1

    # Tightly clustered 3-6 block organic flower/azalea/fern beds on flush moss_block patches
    bed_palettes = {
        "warm": ("minecraft:dandelion", "minecraft:poppy", "minecraft:short_grass", "minecraft:flowering_azalea"),
        "cool": ("minecraft:cornflower", "minecraft:oxeye_daisy", "minecraft:azure_bluet", "minecraft:fern"),
        "mixed": ("minecraft:allium", "minecraft:oxeye_daisy", "minecraft:azalea", "minecraft:short_grass"),
    }
    flora_count = 0
    offsets_3x3 = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)]
    for bx, bz, theme in GARDEN_BEDS:
        pal = bed_palettes[theme]
        n_target = int(rng.integers(3, 7))
        rng.shuffle(offsets_3x3)
        candidates = [(0, 0)] + list(offsets_3x3)
        placed_here = 0
        for dx, dz in candidates:
            if flora_count >= 200 or placed_here >= n_target:
                break
            px, pz = bx + dx, bz + dz
            if not (34 <= px <= 156 and 34 <= pz <= 158):
                continue
            below_nm, _ = parse_blockstate(world.get(px, gy, pz))
            if below_nm not in ("grass_block", "dirt", "moss_block"):
                continue
            if world.get(px, gy + 1, pz) != AIR:
                continue
            # Flush moss_block patch grounds each cluster naturally into the meadow
            world.set(px, gy, pz, "minecraft:moss_block")
            world.set(px, gy + 1, pz, pal[int(rng.integers(0, len(pal)))])
            flora_count += 1
            placed_here += 1

    # 10 hidden ochre_froglight buried under moss_carpet, framed by 2-3 flush moss neighbors (never lonely dots!)
    lights_placed = 0
    companion_flora = ("minecraft:short_grass", "minecraft:fern", "minecraft:oxeye_daisy", "minecraft:dandelion")
    for idx_l, (lx, lz) in enumerate(HIDDEN_GROUND_LIGHTS):
        below_nm, _ = parse_blockstate(world.get(lx, gy, lz))
        if below_nm in ("grass_block", "dirt", "coarse_dirt", "moss_block") and world.get(lx, gy + 1, lz) == AIR:
            world.set(lx, gy, lz, "minecraft:ochre_froglight[axis=y]")
            world.set(lx, gy + 1, lz, "minecraft:moss_carpet")
            for k, (adx, adz) in enumerate(((1, 0), (-1, 0), (0, 1), (0, -1))):
                nx, nz = lx + adx, lz + adz
                nb_nm, _ = parse_blockstate(world.get(nx, gy, nz))
                if nb_nm in ("grass_block", "dirt") and world.get(nx, gy + 1, nz) == AIR:
                    world.set(nx, gy, nz, "minecraft:moss_block")
                    if k < 2:
                        world.set(nx, gy + 1, nz, companion_flora[(idx_l + k) % len(companion_flora)])
            lights_placed += 1

    return {
        "trail_blocks": trail_blocks,
        "trees": len(SPAWN_TREES),
        "tree_blocks": tree_blocks,
        "cleared_foliage": cleared_foliage,
        "flora_placed": flora_count,
        "hidden_ground_lights": lights_placed,
    }


def _register_spawn_metadata(world: SparseWorld) -> List[str]:
    """Register Spawn zones and validate all 7 required markers."""
    warnings: List[str] = []

    world.add_zone(
        "Main_Spawn_Platform",
        "spawn",
        (78, PLAZA_FOUNDATION_Y, 78, 114, 72, 114),
        metadata={"floor_y": SPAWN_FLOOR_Y, "radius": SPAWN_RADIUS, "center": [SPAWN_CX, SPAWN_FLOOR_Y, SPAWN_CZ]},
    )
    world.add_zone(
        "NPC_Area",
        "npc_hall",
        NPC_ZONE_BBOX,
        metadata={"terrace_y": NPC_TERRACE_Y, "bay_count": len(NPC_SLOTS)},
    )
    world.add_zone(
        "AFK_Pit",
        "afk",
        AFK_ZONE_BBOX,
        metadata={"floor_y": AFK_FLOOR_Y, "rim_y": AFK_RIM_Y, "bounds": list(AFK_BOUNDS)},
    )

    # Ensure crystal-clear standing air at every marker before registering
    for mx, my, mz in [MAIN_SPAWN_POS, AFK_MARKER_POS] + [(x, y, z) for _, x, y, z, _, _ in NPC_SLOTS]:
        world.set(mx, my, mz, AIR)
        world.set(mx, my + 1, mz, AIR)

    markers_to_add = [
        Marker(
            name="Main_Spawn",
            kind="spawn",
            pos=MAIN_SPAWN_POS,
            anchor_mode="standing_air",
            facing_yaw=MAIN_SPAWN_YAW,
            metadata={"label": "Main Spawn", "description": "Arrival medallion facing fountain and NPC colonnade"},
        ),
        Marker(
            name="AFK_Pit",
            kind="afk",
            pos=AFK_MARKER_POS,
            anchor_mode="standing_air",
            bounds=AFK_BOUNDS,
            facing_yaw=AFK_MARKER_YAW,
            metadata={"label": "AFK Pit", "entrance": list(AFK_ENTRANCE_POS), "floor_y": AFK_FLOOR_Y},
        ),
    ]
    for name, nx, ny, nz, yaw, role_prop in NPC_SLOTS:
        markers_to_add.append(
            Marker(
                name=name,
                kind="npc",
                pos=(nx, ny, nz),
                anchor_mode="standing_air",
                facing_yaw=yaw,
                metadata={"label": name.replace("_", " "), "role_prop": role_prop},
            )
        )

    for mk in markers_to_add:
        res = world.add_marker(mk, validate=True)
        warnings.extend(res.get("warnings", []))

    return warnings


def build_spawn(world: SparseWorld, painter: MaterialPainter) -> dict:
    """Build the complete Private SMP Main Spawn sector and solve blockstates."""
    platform_blocks = _build_main_platform(world)
    fountain_blocks = _build_fountain(world)
    npc_blocks = _build_npc_area(world)
    afk_blocks = _build_afk_pit(world)
    landscape_stats = _build_landscaping(world, painter)

    # Solve walls, fences, stairs, and lantern states across the Spawn sector
    solve_stats = solve_blockstates(world, bbox=SPAWN_SECTOR_BBOX, compact=False)
    marker_warnings = _register_spawn_metadata(world)

    return {
        "sector_bbox": list(SPAWN_SECTOR_BBOX),
        "platform_blocks": platform_blocks,
        "fountain_blocks": fountain_blocks,
        "npc_blocks": npc_blocks,
        "afk_blocks": afk_blocks,
        "landscape": landscape_stats,
        "solver": solve_stats,
        "markers": ["Main_Spawn", "NPC_1", "NPC_2", "NPC_3", "NPC_4", "NPC_5", "AFK_Pit"],
        "zones": ["Main_Spawn_Platform", "NPC_Area", "AFK_Pit"],
        "marker_warnings": marker_warnings,
    }
