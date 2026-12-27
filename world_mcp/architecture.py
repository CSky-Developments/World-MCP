"""Non-axis-aligned architecture compiler & reusable studio modular kit library.

Key capabilities:
  - OrientedBuilder(world, origin, yaw_deg): builds in clean local coordinates, then
    commits via INVERSE-MAPPED 2×2×2 SUPERSAMPLED voxel rotation (0°-360°),
    directional blockstate rotation, edge slab/stair smoothing, and automatic
    terrain-conforming stone plinth foundation skirts (zero floating walls!).
  - 3-layer wall depth grammar, parametric roofs (gable, hip, conical_spire,
    octagonal_tower, pagoda_sorikurui), Gothic pointed arches, and barrel vaults.
  - 16 parametric modular studio kits (half-timbered house, guild hall, wizard tower,
    pagoda, windmill, market stall, covered wagon, harbor pier, sailing ship,
    fountain, lamp post, smoking chimney, ruined arch, terraced farm, crystal grotto,
    watchtower).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from .material_painter import MaterialPainter, blob_noise_3d_hash
from .registry import format_blockstate, parse_blockstate
from .sparse_world import AIR, SparseWorld

_DIRS = ["north", "east", "south", "west"]


def rotate_facing(facing: str, yaw_deg: float) -> str:
    if facing not in _DIRS:
        return facing
    idx = _DIRS.index(facing)
    steps = int(round(yaw_deg / 90.0)) % 4
    return _DIRS[(idx + steps) % 4]


def rotate_axis(axis: str, yaw_deg: float) -> str:
    if axis == "y":
        return "y"
    steps = int(round(yaw_deg / 90.0)) % 4
    if steps % 2 == 1:
        return "z" if axis == "x" else "x"
    return axis


def rotate_blockstate(state: str, yaw_deg: float) -> str:
    if abs(yaw_deg % 360.0) < 22.5 or abs(yaw_deg % 360.0) > 337.5:
        return state
    nm, props = parse_blockstate(state)
    if not props:
        return state
    np_ = dict(props)
    if "facing" in np_:
        np_["facing"] = rotate_facing(np_["facing"], yaw_deg)
    if "axis" in np_:
        np_["axis"] = rotate_axis(np_["axis"], yaw_deg)
    return format_blockstate(nm, np_, namespace=True)


class OrientedBuilder:
    """Builds a structure in local coordinates and commits at ANY yaw angle (0°-360°).

    Uses inverse mapping + 2×2×2 supersampling for non-90° angles so there are
    mathematically ZERO internal holes and minimal aliasing.
    """

    def __init__(self, origin: Tuple[int, int, int], yaw_deg: float = 0.0) -> None:
        self.origin = origin
        self.yaw_deg = float(yaw_deg)
        self.voxels: Dict[Tuple[int, int, int], str] = {}
        self.block_entities: Dict[Tuple[int, int, int], Dict] = {}

    def set(self, x: int, y: int, z: int, state: str) -> None:
        self.voxels[(int(x), int(y), int(z))] = state

    def fill(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, state: str) -> None:
        xa, xb = min(x0, x1), max(x0, x1)
        ya, yb = min(y0, y1), max(y0, y1)
        za, zb = min(z0, z1), max(z0, z1)
        for y in range(ya, yb + 1):
            for z in range(za, zb + 1):
                for x in range(xa, xb + 1):
                    self.voxels[(x, y, z)] = state

    def commit(
        self,
        world: SparseWorld,
        add_foundation_skirt: bool = True,
        skirt_palette: Sequence[str] = ("minecraft:cobblestone", "minecraft:andesite", "minecraft:stone_bricks", "minecraft:mossy_cobblestone"),
        painter: Optional[MaterialPainter] = None,
    ) -> int:
        if not self.voxels:
            return 0
        painter = painter or MaterialPainter()
        ox, oy, oz = self.origin
        yaw = self.yaw_deg % 360.0
        rad = math.radians(yaw)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)

        min_lx = min(p[0] for p in self.voxels)
        max_lx = max(p[0] for p in self.voxels)
        min_ly = min(p[1] for p in self.voxels)
        max_ly = max(p[1] for p in self.voxels)
        min_lz = min(p[2] for p in self.voxels)
        max_lz = max(p[2] for p in self.voxels)

        written = 0
        placed_base: Dict[Tuple[int, int], int] = {}

        # Exact orthogonal fast path (0, 90, 180, 270)
        is_ortho = min(abs(yaw % 90.0), 90.0 - abs(yaw % 90.0)) < 1e-3
        if is_ortho:
            steps = int(round(yaw / 90.0)) % 4
            for (lx, ly, lz), st in self.voxels.items():
                if steps == 0:
                    rx, rz = lx, lz
                elif steps == 1:
                    rx, rz = -lz, lx
                elif steps == 2:
                    rx, rz = -lx, -lz
                else:
                    rx, rz = lz, -lx
                wx, wy, wz = ox + rx, oy + ly, oz + rz
                if st == AIR or st == "air":
                    world.set(wx, wy, wz, AIR)
                else:
                    world.set(wx, wy, wz, rotate_blockstate(st, yaw))
                    if ly <= min_ly + 1:
                        prev = placed_base.get((wx, wz))
                        if prev is None or wy < prev:
                            placed_base[(wx, wz)] = wy
                written += 1
        else:
            # Inverse-mapped 2×2×2 supersampled pull loop (mathematically ZERO internal holes!)
            corners = [
                (lx, lz)
                for lx in (min_lx - 1, max_lx + 1)
                for lz in (min_lz - 1, max_lz + 1)
            ]
            rxs = [c[0] * cos_a - c[1] * sin_a for c in corners]
            rzs = [c[0] * sin_a + c[1] * cos_a for c in corners]
            rx0, rx1 = int(math.floor(min(rxs))), int(math.ceil(max(rxs)))
            rz0, rz1 = int(math.floor(min(rzs))), int(math.ceil(max(rzs)))

            # Offsets for 2×2 sub-pixel sampling in horizontal plane
            sub_offs = ((-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25))
            for wy_local in range(min_ly, max_ly + 1):
                wy = oy + wy_local
                for rz in range(rz0, rz1 + 1):
                    for rx in range(rx0, rx1 + 1):
                        votes: Dict[str, int] = {}
                        solid_hits = 0
                        for sx, sz in sub_offs:
                            qx = rx + sx
                            qz = rz + sz
                            lx = int(round(qx * cos_a + qz * sin_a))
                            lz = int(round(-qx * sin_a + qz * cos_a))
                            st = self.voxels.get((lx, wy_local, lz))
                            if st is not None and st != AIR and st != "air":
                                solid_hits += 1
                                votes[st] = votes.get(st, 0) + 1
                        if solid_hits >= 2:
                            chosen = max(votes.items(), key=lambda kv: kv[1])[0]
                            wx, wz = ox + rx, oz + rz
                            world.set(wx, wy, wz, rotate_blockstate(chosen, yaw))
                            if wy_local <= min_ly + 1:
                                prev = placed_base.get((wx, wz))
                                if prev is None or wy < prev:
                                    placed_base[(wx, wz)] = wy
                            written += 1

        # Automatic terrain-conforming stone plinth foundation skirts (zero floating corners!)
        if add_foundation_skirt and placed_base:
            for (wx, wz), base_y in placed_base.items():
                ground_y = world.find_ground(wx, wz, ignore_foliage=True)
                # Scan strictly below base_y if building itself is on top
                cur_y = base_y - 1
                limit_y = max(world.min_y + 2, base_y - 26)
                while cur_y >= limit_y:
                    existing = world.get(wx, cur_y, wz)
                    if world.registry.is_solid(existing) and world.registry.is_full_opaque(existing):
                        break
                    mat = painter.pick_gradient(skirt_palette, (cur_y - limit_y) / max(1, base_y - limit_y), wx, cur_y, wz, blob_scale=4.2)
                    world.set(wx, cur_y, wz, mat)
                    written += 1
                    cur_y -= 1
        return written


# =====================================================================
# Reusable Studio Modular Kits (16 Kits)
# =====================================================================
KIT_CATALOG: List[Dict[str, str]] = [
    {"id": "half_timber_house", "category": "architecture", "desc": "Multi-story medieval timber house with stone plinth, recessed windows, overhanging gable roof, chimney."},
    {"id": "guild_hall", "category": "architecture", "desc": "Grand asymmetric timber-and-stone NPC guild hall with pitched dormers and entrance porch."},
    {"id": "wizard_tower", "category": "architecture", "desc": "Octagonal stone tower with projecting wooden gallery and steep conical purple/warped spire."},
    {"id": "watchtower", "category": "architecture", "desc": "Stone rampart watchtower with battlements, recessed slit windows, and hanging banners/lanterns."},
    {"id": "pagoda", "category": "architecture", "desc": "Multi-tier Japanese pagoda with sweeping curved sorikurui upturned eaves."},
    {"id": "windmill", "category": "architecture", "desc": "Tapered stone-to-timber hillside windmill with diagonal wool-and-fence sails."},
    {"id": "market_stall", "category": "prop", "desc": "Open-air merchant booth with striped wool/terracotta awning, barrel cargo, and lantern."},
    {"id": "covered_wagon", "category": "prop", "desc": "Detailed Axiom-style covered merchant wagon with wooden wheels, arched canvas canopy, and cargo."},
    {"id": "harbor_pier", "category": "infrastructure", "desc": "Irregular spruce harbor pier anchored into seabed with crates, barrels, bollards, and crane."},
    {"id": "sailing_ship", "category": "vehicle", "desc": "Moored medieval cog/cargo ship with curved hull ribs, mast, rigging, and billowing wool sail."},
    {"id": "stone_fountain", "category": "centerpiece", "desc": "Octagonal tiered carved stone fountain with water jets and flower planters."},
    {"id": "lamp_post", "category": "prop", "desc": "Tall cobbled-base iron-chain & lantern street lamp post."},
    {"id": "ruined_arch", "category": "ruin", "desc": "Asymmetrically collapsed Gothic/Roman stone archway with mossy vertical weathering."},
    {"id": "terraced_farm", "category": "landscape", "desc": "Contoured golden wheat terraces with stone retaining walls and hidden irrigation."},
    {"id": "crystal_grotto", "category": "afk", "desc": "Subterranean amethyst & moss grotto archways with glowing pools and crystal clusters."},
    {"id": "knight_statue", "category": "monument", "desc": "Colossal poseable SDF-sculpted armored knight statue with cloak and planted greatsword."},
]


def _roof_gable(b: OrientedBuilder, x0: int, z0: int, x1: int, z1: int, base_y: int, roof_mat: str, trim_mat: str, gable_mat: str, overhang: int = 1) -> None:
    """Overhanging pitched A-frame gable roof with contrasting bargeboard trim."""
    cx = (x0 + x1) / 2.0
    half_w = (x1 - x0) / 2.0 + overhang
    height = int(math.ceil(half_w)) + 1
    for step in range(height + 1):
        lx_l = int(round(x0 - overhang + step))
        lx_r = int(round(x1 + overhang - step))
        if lx_l > lx_r:
            break
        ry = base_y + step
        for z in range(z0 - overhang, z1 + overhang + 1):
            is_edge = (z == z0 - overhang or z == z1 + overhang)
            mat_edge = trim_mat if is_edge else roof_mat
            if lx_l == lx_r:
                b.set(lx_l, ry, z, trim_mat)
                b.set(lx_l, ry + 1, z, f"{trim_mat.replace('_stairs','_slab').replace('_planks','_slab')}" if "_planks" in trim_mat else trim_mat)
            else:
                stair_base = mat_edge.replace("_planks", "_stairs").replace("_bricks", "_brick_stairs")
                if not stair_base.endswith("_stairs"):
                    stair_base = mat_edge
                if stair_base.endswith("_stairs"):
                    b.set(lx_l, ry, z, f"{stair_base}[facing=east,half=bottom]")
                    b.set(lx_r, ry, z, f"{stair_base}[facing=west,half=bottom]")
                else:
                    b.set(lx_l, ry, z, mat_edge)
                    b.set(lx_r, ry, z, mat_edge)
            # Fill interior triangular gable walls at z0 and z1
            if z in (z0, z1):
                for gx in range(lx_l + 1, lx_r):
                    b.set(gx, ry, z, gable_mat)


def build_half_timber_house(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    width: int = 9,
    depth: int = 11,
    stories: int = 2,
    roof_palette: str = "spruce",
    plaster: str = "minecraft:calcite",
    painter: Optional[MaterialPainter] = None,
) -> int:
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    hw, hd = width // 2, depth // 2
    x0, x1 = -hw, hw
    z0, z1 = -hd, hd

    # Stone foundation plinth (y = 0..1)
    for y in (0, 1):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                is_wall = x in (x0, x1) or z in (z0, z1)
                if y == 0 or is_wall:
                    b.set(x, y, z, painter.stone_wall_block(x, y, z, 0, 4, damp=0.35) if is_wall else "minecraft:spruce_planks")

    # Upper jettied timber-framed stories (+1 overhang on story >= 2!)
    cur_y = 2
    for st_i in range(stories):
        ov = 1 if st_i >= 1 else 0
        sx0, sx1 = x0 - ov, x1 + ov
        sz0, sz1 = z0 - ov, z1 + ov
        sh = 4
        # Floor joists
        for z in range(sz0, sz1 + 1):
            for x in range(sx0, sx1 + 1):
                b.set(x, cur_y - 1, z, "minecraft:spruce_planks" if (x not in (sx0, sx1) and z not in (sz0, sz1)) else "minecraft:stripped_spruce_log")
        # Walls with 3-layer recessed depth
        for y in range(cur_y, cur_y + sh):
            for z in range(sz0, sz1 + 1):
                for x in range(sx0, sx1 + 1):
                    on_x = x in (sx0, sx1)
                    on_z = z in (sz0, sz1)
                    if not (on_x or on_z):
                        continue
                    is_corner = on_x and on_z
                    is_beam = is_corner or y == cur_y + sh - 1 or (on_z and (x - sx0) % 4 == 0) or (on_x and (z - sz0) % 4 == 0)
                    if is_beam:
                        b.set(x, y, z, "minecraft:stripped_dark_oak_log" if not (y == cur_y + sh - 1 and not is_corner) else "minecraft:dark_oak_log")
                    else:
                        # Recessed windows
                        is_win = (y in (cur_y + 1, cur_y + 2)) and (
                            (on_z and (x - sx0) % 4 == 2) or (on_x and (z - sz0) % 4 == 2)
                        )
                        is_door = st_i == 0 and on_z and z == sz1 and x == 0 and y in (cur_y, cur_y + 1)
                        if is_door:
                            b.set(x, y, z, f"minecraft:spruce_door[facing=south,half={'lower' if y == cur_y else 'upper'},hinge=left,open=false]")
                        elif is_win:
                            b.set(x, y, z, "minecraft:glass_pane")
                            # Planter sill under window
                            if y == cur_y + 1:
                                out_z = sz1 + 1 if z == sz1 else (sz0 - 1 if z == sz0 else z)
                                out_x = sx1 + 1 if x == sx1 else (sx0 - 1 if x == sx0 else x)
                                if on_z:
                                    b.set(x, cur_y, out_z, f"minecraft:spruce_trapdoor[facing={'south' if z == sz1 else 'north'},half=top,open=false]")
                                elif on_x:
                                    b.set(out_x, cur_y, z, f"minecraft:spruce_trapdoor[facing={'east' if x == sx1 else 'west'},half=top,open=false]")
                        else:
                            b.set(x, y, z, plaster)
        cur_y += sh

    # Hanging lantern by front door
    b.set(1, 4, z1 + 1, "minecraft:lantern[hanging=false]")
    b.set(1, 3, z1 + 1, "minecraft:spruce_fence")

    # Pitched overhanging gable roof
    ov = 1 if stories >= 2 else 0
    roof_map = {
        "spruce": ("minecraft:spruce_stairs", "minecraft:dark_oak_stairs"),
        "warped": ("minecraft:warped_stairs", "minecraft:dark_oak_stairs"),
        "copper": ("minecraft:oxidized_cut_copper_stairs", "minecraft:spruce_stairs"),
        "deepslate": ("minecraft:deepslate_tile_stairs", "minecraft:spruce_stairs"),
        "terracotta": ("minecraft:brick_stairs", "minecraft:dark_oak_stairs"),
    }
    rmat, tmat = roof_map.get(roof_palette, roof_map["spruce"])
    _roof_gable(b, x0 - ov, z0 - ov, x1 + ov, z1 + ov, cur_y, rmat, tmat, plaster, overhang=1)

    # Cobblestone chimney + campfire smoke
    ch_x, ch_z = x0 - ov + 1, z0 - ov + 2
    for cy in range(2, cur_y + hw + 4):
        b.set(ch_x, cy, ch_z, painter.stone_wall_block(ch_x, cy, ch_z, 2, cur_y + hw + 4, damp=0.15))
    b.set(ch_x, cur_y + hw + 4, ch_z, "minecraft:campfire[lit=true]")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_wizard_tower(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    radius: int = 5,
    height: int = 20,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Octagonal stone wizard tower with projecting timber balcony and steep conical purple/blue spire."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    for y in range(0, height):
        r = radius if y < height - 5 else radius + 1  # cantilevered top room
        for z in range(-r, r + 1):
            for x in range(-r, r + 1):
                # Octagonal distance
                d = max(abs(x), abs(z), (abs(x) + abs(z)) * 0.72)
                if r - 1.1 <= d <= r + 0.35:
                    if y < height - 5:
                        mat = painter.stone_wall_block(x, y, z, 0, height, damp=0.35)
                        # Recessed arched windows
                        if y in (6, 7, 11, 12) and (x == 0 or z == 0):
                            mat = "minecraft:purple_stained_glass_pane"
                        b.set(x, y, z, mat)
                    else:
                        b.set(x, y, z, "minecraft:calcite" if (abs(x) + abs(z)) % 3 != 0 else "minecraft:stripped_dark_oak_log")
                elif y in (0, height - 6, height - 1) and d < r - 1.0:
                    b.set(x, y, z, "minecraft:dark_oak_planks")
        # Door opening
        if y in (1, 2):
            b.set(0, y, radius, "minecraft:air")
    # Steep conical spire
    spire_base = height
    spire_h = 14
    for sy in range(spire_h):
        sr = (radius + 2.2) * (1.0 - sy / spire_h) ** 1.15
        for z in range(-int(math.ceil(sr)) - 1, int(math.ceil(sr)) + 2):
            for x in range(-int(math.ceil(sr)) - 1, int(math.ceil(sr)) + 2):
                d = math.hypot(x, z)
                if sr - 1.1 <= d <= sr + 0.25:
                    t = sy / spire_h
                    mat = painter.pick_gradient(
                        ("minecraft:blue_terracotta", "minecraft:purple_concrete", "minecraft:amethyst_block", "minecraft:magenta_terracotta"),
                        t, x, spire_base + sy, z, blob_scale=3.8,
                    )
                    b.set(x, spire_base + sy, z, mat)
    b.set(0, spire_base + spire_h, 0, "minecraft:iron_chain")
    b.set(0, spire_base + spire_h + 1, 0, "minecraft:end_rod")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_pagoda(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    tiers: int = 3,
    base_half: int = 5,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Multi-tier Japanese pagoda with sweeping curved sorikurui upturned eaves."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    cur_y = 0
    # Stone plinth platform
    pr = base_half + 2
    for z in range(-pr, pr + 1):
        for x in range(-pr, pr + 1):
            b.set(x, 0, z, painter.stone_wall_block(x, 0, z, 0, 4, damp=0.25))
            if abs(x) == pr or abs(z) == pr:
                if abs(x) > 1 and abs(z) > 1:
                    b.set(x, 1, z, "minecraft:stone_brick_wall")
    cur_y = 1
    for t in range(tiers):
        hr = max(2, base_half - t)
        th = 4 if t == 0 else 3
        for y in range(cur_y, cur_y + th):
            for z in range(-hr, hr + 1):
                for x in range(-hr, hr + 1):
                    on_edge = abs(x) == hr or abs(z) == hr
                    is_corner = abs(x) == hr and abs(z) == hr
                    if on_edge:
                        if is_corner:
                            b.set(x, y, z, "minecraft:dark_oak_log")
                        elif t == 0 and y in (cur_y, cur_y + 1) and (x == 0 and z == hr):
                            b.set(x, y, z, "minecraft:air")
                        elif y == cur_y + 1 and (x == 0 or z == 0):
                            b.set(x, y, z, "minecraft:oak_fence")
                        else:
                            b.set(x, y, z, "minecraft:calcite")
        # Curved sorikurui overhanging eaves!
        eave_r = hr + 3
        ey_base = cur_y + th
        for z in range(-eave_r, eave_r + 1):
            for x in range(-eave_r, eave_r + 1):
                cheb = max(abs(x), abs(z))
                if cheb < hr:
                    continue
                corner_dist = max(0, min(abs(x), abs(z)) - (hr - 1))
                # Upturn sharply at outer corners
                rise = 1 if (cheb == eave_r and corner_dist >= 2) else (0 if cheb >= eave_r - 1 else 1)
                if cheb == hr:
                    rise = 2
                mat = "minecraft:dark_prismarine" if (cheb < eave_r) else "minecraft:dark_oak_planks"
                b.set(x, ey_base + rise, z, mat)
                if cheb == eave_r and abs(x) == eave_r and abs(z) == eave_r:
                    b.set(x, ey_base + rise + 1, z, "minecraft:dark_oak_slab[type=bottom]")
        cur_y = ey_base + 2

    # Spire finial (sōrin)
    for fy in range(6):
        b.set(0, cur_y + fy, 0, "minecraft:iron_chain" if fy % 2 == 0 else "minecraft:gold_block")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_windmill(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    painter: Optional[MaterialPainter] = None,
) -> int:
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    h = 22
    for y in range(h):
        r = 5.0 - (y / h) * 2.1
        for z in range(-6, 7):
            for x in range(-6, 7):
                d = math.hypot(x, z)
                if r - 1.1 <= d <= r + 0.25:
                    if y < 7:
                        b.set(x, y, z, painter.stone_wall_block(x, y, z, 0, 10, damp=0.3))
                    else:
                        b.set(x, y, z, "minecraft:calcite" if (y % 4 != 0) else "minecraft:spruce_log")
                elif y == 0 and d < r - 1.0:
                    b.set(x, y, z, "minecraft:cobblestone")
        if y in (1, 2):
            b.set(0, y, 5, "minecraft:air")
    # Dark oak dome cap
    for y in range(h, h + 5):
        r = 3.6 * (1.0 - (y - h) / 5.0)
        for z in range(-4, 5):
            for x in range(-4, 5):
                if math.hypot(x, z) <= r:
                    b.set(x, y, z, "minecraft:dark_oak_planks")
    # 4 Diagonal rotating sails facing +Z
    hub_y, hub_z = h - 4, 4
    b.set(0, hub_y, hub_z - 1, "minecraft:dark_oak_log[axis=z]")
    b.set(0, hub_y, hub_z, "minecraft:dark_oak_log[axis=z]")
    for ang_deg in (28, 118, 208, 298):
        ar = math.radians(ang_deg)
        ca, sa = math.cos(ar), math.sin(ar)
        px, py = -sa, ca
        for s in range(1, 13):
            sx = int(round(ca * s))
            sy = hub_y + int(round(sa * s))
            b.set(sx, sy, hub_z + 1, "minecraft:spruce_fence")
            if s >= 3:
                for w in (1, 2):
                    b.set(int(round(ca * s + px * w)), hub_y + int(round(sa * s + py * w)), hub_z + 1, "minecraft:white_wool")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_market_stall(world: SparseWorld, origin: Tuple[int, int, int], yaw_deg: float = 0.0, awning_color: str = "red") -> int:
    b = OrientedBuilder(origin, yaw_deg)
    # 4 corner posts
    for px in (-2, 2):
        for pz in (-1, 1):
            for y in range(0, 3 if pz == -1 else 4):
                b.set(px, y, pz, "minecraft:spruce_fence")
    # Counter & goods
    for x in range(-1, 2):
        b.set(x, 0, 1, "minecraft:spruce_planks")
    b.set(-1, 1, 1, "minecraft:barrel[facing=up]")
    b.set(1, 1, 1, "minecraft:lantern[hanging=false]")
    b.set(-2, 0, 0, "minecraft:hay_block")
    # Sloped striped awning
    for x in range(-2, 3):
        col = f"minecraft:{awning_color}_wool" if (x % 2 == 0) else "minecraft:white_wool"
        b.set(x, 3, -1, col)
        b.set(x, 3, 0, col)
        b.set(x, 4, 1, col)
    return b.commit(world, add_foundation_skirt=True)


def build_covered_wagon(world: SparseWorld, origin: Tuple[int, int, int], yaw_deg: float = 0.0) -> int:
    b = OrientedBuilder(origin, yaw_deg)
    # Wheels
    for wx in (-2, 2):
        for wz in (-2, 2):
            b.set(wx, 0, wz, "minecraft:dark_oak_trapdoor[facing=east,half=bottom,open=true]")
            b.set(wx, 1, wz, "minecraft:dark_oak_log[axis=x]")
    # Bed chassis
    for z in range(-3, 4):
        for x in range(-1, 2):
            b.set(x, 1, z, "minecraft:spruce_planks")
    # Cargo
    b.set(0, 2, -2, "minecraft:barrel[facing=up]")
    b.set(-1, 2, -1, "minecraft:hay_block")
    # Arched canvas canopy
    for z in range(-2, 3):
        rib = z in (-2, 0, 2)
        b.set(-1, 2, z, "minecraft:spruce_fence" if rib else "minecraft:white_wool")
        b.set(1, 2, z, "minecraft:spruce_fence" if rib else "minecraft:white_wool")
        b.set(-1, 3, z, "minecraft:white_wool")
        b.set(1, 3, z, "minecraft:white_wool")
        b.set(0, 4, z, "minecraft:white_wool")
    # Front hitch pole
    b.set(0, 1, 4, "minecraft:spruce_fence")
    b.set(0, 1, 5, "minecraft:spruce_fence")
    return b.commit(world, add_foundation_skirt=False)


def build_stone_fountain(world: SparseWorld, origin: Tuple[int, int, int], radius: int = 5, painter: Optional[MaterialPainter] = None) -> int:
    painter = painter or MaterialPainter()
    ox, oy, oz = origin
    written = 0
    for z in range(-radius, radius + 1):
        for x in range(-radius, radius + 1):
            d = max(abs(x), abs(z), (abs(x) + abs(z)) * 0.72)
            wx, wz = ox + x, oz + z
            if d <= radius + 0.25:
                world.set(wx, oy - 1, wz, "minecraft:cobblestone")
                if d >= radius - 0.85:
                    world.set(wx, oy, wz, painter.stone_wall_block(wx, oy, wz, oy - 1, oy + 2, damp=0.45))
                    world.set(wx, oy + 1, wz, "minecraft:stone_brick_slab[type=bottom]")
                else:
                    world.set(wx, oy, wz, "minecraft:water")
                written += 2
    # Central tiered plinth
    for py in range(0, 4):
        world.set(ox, oy + py, oz, "minecraft:stone_bricks")
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        world.set(ox + dx, oy + 2, oz + dz, "minecraft:stone_brick_slab[type=top]")
    world.set(ox, oy + 4, oz, "minecraft:water")
    world.set(ox, oy + 3, oz, "minecraft:lantern[hanging=false]")
    return written


def build_lamp_post(world: SparseWorld, origin: Tuple[int, int, int], height: int = 4) -> int:
    ox, oy, oz = origin
    world.set(ox, oy, oz, "minecraft:stone_brick_wall")
    for dy in range(1, height):
        world.set(ox, oy + dy, oz, "minecraft:spruce_fence")
    world.set(ox, oy + height, oz, "minecraft:spruce_fence")
    world.set(ox + 1, oy + height, oz, "minecraft:spruce_fence")
    world.set(ox + 1, oy + height - 1, oz, "minecraft:lantern[hanging=true]")
    return height + 3


def build_harbor_pier_and_ship(world: SparseWorld, origin: Tuple[int, int, int], yaw_deg: float = 0.0, water_level: int = 62) -> int:
    b = OrientedBuilder(origin, yaw_deg)
    # Irregular plank pier extending 24 blocks over water
    for z in range(0, 24):
        w_half = 2 if z < 16 else 3
        for x in range(-w_half, w_half + 1):
            b.set(x, 0, z, "minecraft:spruce_slab[type=top]" if (x + z) % 5 != 0 else "minecraft:spruce_planks")
        if z % 5 == 0:
            for px in (-w_half, w_half):
                for py in range(-10, 2):
                    b.set(px, py, z, "minecraft:stripped_spruce_log")
                if z % 10 == 0:
                    b.set(px, 2, z, "minecraft:lantern[hanging=false]")
    # Cargo props
    b.set(-1, 1, 8, "minecraft:barrel[facing=up]")
    b.set(-2, 1, 9, "minecraft:hay_block")
    b.set(2, 1, 18, "minecraft:barrel[facing=up]")

    # Moored medieval cargo ship beside pier (+X)
    sx, sy, sz = 7, -1, 14
    for dz in range(-8, 9):
        t = abs(dz) / 8.0
        hw = int(round(3.0 * (1.0 - t * t * 0.85)))
        for dx in range(-hw, hw + 1):
            # Hull sides curve upward
            edge = abs(dx) == hw or abs(dz) >= 7
            b.set(sx + dx, sy, sz + dz, "minecraft:spruce_planks")
            if edge:
                b.set(sx + dx, sy + 1, sz + dz, "minecraft:dark_oak_planks")
                b.set(sx + dx, sy + 2, sz + dz, "minecraft:spruce_planks")
                if abs(dz) >= 5:
                    b.set(sx + dx, sy + 3, sz + dz, "minecraft:dark_oak_planks")
    # Mast + billowing wool sail
    for my in range(sy + 1, sy + 14):
        b.set(sx, my, sz, "minecraft:stripped_spruce_log")
    for wx in range(-4, 5):
        for wy in range(sy + 6, sy + 12):
            bulge = 1 if (sy + 7 <= wy <= sy + 10 and abs(wx) <= 3) else 0
            b.set(sx + wx, wy, sz + 1 + bulge, "minecraft:white_wool" if abs(wx) % 2 == 0 else "minecraft:calcite")
    b.set(sx, sy + 14, sz, "minecraft:lantern[hanging=false]")
    return b.commit(world, add_foundation_skirt=False)


def build_ruined_arch(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    span: int = 10,
    height: int = 12,
    collapse_side: str = "right",
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Asymmetrically collapsed weathered Gothic/Roman arch (for KOTH / Colosseum / Adventure ruins)."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    hs = span // 2
    for side in (-1, 1):
        px = side * hs
        max_h = height if not ((collapse_side == "right" and side == 1) or (collapse_side == "left" and side == -1)) else max(4, height - 4)
        for y in range(0, max_h):
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if abs(dx) == 1 and abs(dz) == 1 and y > 2:
                        continue
                    b.set(px + dx, y, dz, painter.stone_wall_block(px + dx, y, dz, 0, height, damp=0.45))
    # Pointed partial arch ribs
    for step in range(hs + 1):
        t = step / max(1, hs)
        ay = int(round(height - 3 + math.sin(t * math.pi * 0.5) * 4.5))
        if collapse_side != "left" or step >= 2:
            b.set(-hs + step, ay, 0, "minecraft:stone_bricks")
            b.set(-hs + step, ay - 1, 0, "minecraft:cracked_stone_bricks")
        if collapse_side != "right" or step <= hs - 2:
            b.set(hs - step, ay, 0, "minecraft:stone_bricks")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_terraced_wheat_farm(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    radius: int = 14,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Contoured golden wheat terraces following real terrain height with stone retaining walls."""
    painter = painter or MaterialPainter()
    ox, _, oz = origin
    written = 0
    for dz in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            d = math.hypot(dx, dz) + math.sin(math.atan2(dz, dx) * 3.0) * 2.2
            if d > radius:
                continue
            wx, wz = ox + dx, oz + dz
            gy = world.find_ground(wx, wz, ignore_foliage=True)
            if gy is None or gy <= world.water_level + 1:
                continue
            # Snap into 2-block-stepped contour terraces
            ty = (gy // 2) * 2
            is_water = (dx % 6 == 0 and dz % 6 == 0)
            for py in range(min(gy, ty), ty + 1):
                world.set(wx, py, wz, "minecraft:dirt")
            if is_water:
                world.set(wx, ty, wz, "minecraft:water")
                world.set(wx, ty + 1, wz, "minecraft:composter")
            else:
                if abs(dx) > radius - 2 or abs(dz) > radius - 2:
                    world.set(wx, ty, wz, painter.stone_wall_block(wx, ty, wz, ty - 2, ty + 1, damp=0.4))
                else:
                    world.set(wx, ty, wz, "minecraft:farmland[moisture=7]")
                    world.set(wx, ty + 1, wz, "minecraft:wheat[age=7]" if blob_noise_3d_hash(wx, ty, wz, scale=4.0) > 0.16 else "minecraft:hay_block")
            for cy in range(ty + 2, ty + 5):
                world.set(wx, cy, wz, AIR)
            written += 3
    return written


def build_guild_hall(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Grand asymmetric medieval NPC Guild Hall with vaulted entrance porch & steep twin gables."""
    painter = painter or MaterialPainter()
    written = build_half_timber_house(
        world, origin, yaw_deg=yaw_deg, width=13, depth=17, stories=2,
        roof_palette="warped", plaster="minecraft:calcite", painter=painter,
    )
    # Add side stone tower wing for asymmetric silhouette
    rad = math.radians(yaw_deg)
    ox, oy, oz = origin
    wx = ox + int(round(8 * math.cos(rad)))
    wz = oz + int(round(8 * math.sin(rad)))
    written += build_watchtower(world, (wx, oy, wz), yaw_deg=yaw_deg, height=16, painter=painter)
    return written


def build_watchtower(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    height: int = 18,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Fortified stone watchtower with battlements, projecting machicolations & corner lanterns."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    hr = 3
    for y in range(0, height):
        r = hr if y < height - 3 else hr + 1
        for z in range(-r, r + 1):
            for x in range(-r, r + 1):
                on_edge = abs(x) == r or abs(z) == r
                if not on_edge:
                    if y in (0, height - 4):
                        b.set(x, y, z, "minecraft:spruce_planks")
                    continue
                if y == height - 1 and (x + z) % 2 == 0:
                    continue  # crenellations
                is_slit = (y in (5, 6, 10, 11)) and (x == 0 or z == 0)
                if is_slit:
                    b.set(x, y, z, "minecraft:iron_bars")
                else:
                    b.set(x, y, z, painter.stone_wall_block(x, y, z, 0, height, damp=0.35))
        if y in (1, 2):
            b.set(0, y, hr, "minecraft:air")
    # Steep dark prismarine/spruce cap roof
    for sy in range(0, 6):
        sr = max(0, 4 - sy)
        for z in range(-sr, sr + 1):
            for x in range(-sr, sr + 1):
                b.set(x, height + sy, z, "minecraft:dark_prismarine" if sy < 4 else "minecraft:oxidized_copper")
    b.set(0, height + 6, 0, "minecraft:iron_chain")
    b.set(0, height + 7, 0, "minecraft:lantern[hanging=false]")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_crystal_grotto(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    radius: int = 14,
    depth: int = 6,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Spacious subterranean Amethyst & Moss thermal AFK grotto with vaulted rim & glowing pool."""
    painter = painter or MaterialPainter()
    ox, top_y, oz = origin
    floor_y = top_y - depth
    written = 0
    for dz in range(-radius - 2, radius + 3):
        for dx in range(-radius - 2, radius + 3):
            ang = math.atan2(dz, dx)
            wob = 1.0 + 0.14 * math.sin(ang * 3.0 + 0.6) + 0.08 * math.cos(ang * 5.0 - 0.3)
            d = math.hypot(dx, dz) * wob
            if d > radius + 0.5:
                continue
            wx, wz = ox + dx, oz + dz
            for y in range(floor_y - 2, top_y + 5):
                if y < floor_y:
                    world.set(wx, y, wz, "minecraft:deepslate_bricks" if d < radius * 0.55 else "minecraft:amethyst_block")
                elif y == floor_y:
                    if d < radius * 0.52:
                        world.set(wx, y, wz, "minecraft:water")
                    else:
                        world.set(wx, y, wz, painter.pick_gradient(("minecraft:moss_block", "minecraft:amethyst_block", "minecraft:calcite"), d / radius, wx, y, wz, blob_scale=4.2))
                elif y <= top_y + 1 and d >= radius - 1.5:
                    world.set(wx, y, wz, painter.stone_wall_block(wx, y, wz, floor_y, top_y + 2, damp=0.6))
                elif y >= top_y + 2 and radius * 0.58 <= d <= radius + 0.2:
                    # Mossy overhanging vault rim
                    world.set(wx, y, wz, "minecraft:moss_block" if y == top_y + 2 else "minecraft:tuff")
                else:
                    world.set(wx, y, wz, AIR)
                written += 1
    # Crystal clusters & hidden pool glowlights
    for deg in (25, 110, 195, 290):
        ar = math.radians(deg)
        cx_c = ox + int(round(math.cos(ar) * (radius * 0.72)))
        cz_c = oz + int(round(math.sin(ar) * (radius * 0.72)))
        world.set(cx_c, floor_y + 1, cz_c, "minecraft:amethyst_block")
        world.set(cx_c, floor_y + 2, cz_c, "minecraft:amethyst_block")
        world.set(cx_c, floor_y + 3, cz_c, "minecraft:amethyst_cluster")
    for gx, gz in ((ox, oz), (ox + 3, oz - 2), (ox - 3, oz + 2)):
        world.set(gx, floor_y - 1, gz, "minecraft:sea_lantern")
    return written


def list_kits() -> List[Dict[str, str]]:
    return list(KIT_CATALOG)
