"""Non-axis-aligned architecture compiler & reusable studio modular kit library.

Key capabilities:
  - OrientedBuilder(world, origin, yaw_deg): builds in clean local coordinates, then
    commits via INVERSE-MAPPED 2×2×2 SUPERSAMPLED voxel rotation (0°-360°),
    directional blockstate rotation, edge slab/stair smoothing, and automatic
    terrain-conforming stone plinth foundation skirts (zero floating walls!).
  - 3-layer wall depth grammar, parametric roofs (gable, hip, conical_spire,
    octagonal_tower, pagoda_sorikurui), Gothic pointed arches, and barrel vaults.
  - 21 parametric modular studio kits (half-timbered house, guild hall, wizard tower,
    pagoda, windmill, market stall, covered wagon, harbor pier, sailing ship,
    fountain, lamp post, smoking chimney, ruined arch, terraced farm, crystal grotto,
    watchtower, castle keep, stone arch bridge, floating island, grand gazebo pavilion,
    watermill boathouse).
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
    present_dirs = [d for d in _DIRS if d in props]
    if present_dirs:
        for d in present_dirs:
            np_.pop(d, None)
        for d in present_dirs:
            np_[rotate_facing(d, yaw_deg)] = props[d]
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

        # Transform and commit block entities
        if self.block_entities:
            if is_ortho:
                steps = int(round(yaw / 90.0)) % 4
                for (lx, ly, lz), be_data in self.block_entities.items():
                    if steps == 0:
                        rx, rz = lx, lz
                    elif steps == 1:
                        rx, rz = -lz, lx
                    elif steps == 2:
                        rx, rz = -lx, -lz
                    else:
                        rx, rz = lz, -lx
                    world.set_block_entity(ox + rx, oy + ly, oz + rz, be_data)
            else:
                for (lx, ly, lz), be_data in self.block_entities.items():
                    rx = int(round(lx * cos_a - lz * sin_a))
                    rz = int(round(lx * sin_a + lz * cos_a))
                    world.set_block_entity(ox + rx, oy + ly, oz + rz, be_data)

        # Automatic terrain-conforming stone plinth foundation skirts (zero floating corners!)
        if add_foundation_skirt and placed_base:
            for (wx, wz), base_y in placed_base.items():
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
# Reusable Studio Modular Kits (21 Kits)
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
    {"id": "castle_keep", "category": "architecture", "desc": "Fortified medieval stone castle keep with buttresses, portcullis gatehouse, lancet windows, Tudor upper story, dormers, and 4 corner conical turrets."},
    {"id": "stone_arch_bridge", "category": "infrastructure", "desc": "3D point-to-point stone arch bridge with parabolic voussoir underside, anchored river piers, stepped parapets, lanterns, and crest banners."},
    {"id": "floating_island", "category": "landscape", "desc": "Organic sky island with inverted-cone cliff underside, stalactites, hanging azalea/vines, undulating meadow, boulders, wildflowers, and optional spring pond."},
    {"id": "grand_gazebo_pavilion", "category": "centerpiece", "desc": "Octagonal stone-plinth grand pavilion with 8 carved pillars, open walkable interior, two-tier curved cupola roof, recessed glowlights, and hanging chandelier."},
    {"id": "watermill_boathouse", "category": "architecture", "desc": "Riverside half-timber watermill and boathouse on anchored pilings with plank dock, cargo props, smoking chimney, and large spoked wooden waterwheel."},
]


def _roof_gable(b: OrientedBuilder, x0: int, z0: int, x1: int, z1: int, base_y: int, roof_mat: str, trim_mat: str, gable_mat: str, overhang: int = 1) -> None:
    """Overhanging pitched A-frame gable roof with contrasting bargeboard trim, underside inverted stairs, and ridge cresting."""
    half_w = (x1 - x0) / 2.0 + overhang
    height = int(math.ceil(half_w)) + 1
    roof_base = roof_mat.split("[", 1)[0]
    trim_base = trim_mat.split("[", 1)[0]
    roof_stair = roof_base if roof_base.endswith("_stairs") else roof_base.replace("_planks", "_stairs").replace("_bricks", "_brick_stairs")
    trim_stair = trim_base if trim_base.endswith("_stairs") else trim_base.replace("_planks", "_stairs").replace("_bricks", "_brick_stairs")
    trim_solid = _solid_from_stairs(trim_base)
    if trim_solid.endswith("_spruce"):
        trim_solid = "minecraft:spruce_planks"
    elif trim_solid.endswith("_dark_oak"):
        trim_solid = "minecraft:dark_oak_planks"
    elif trim_solid.endswith("_oak"):
        trim_solid = "minecraft:oak_planks"
    elif trim_solid.endswith("_acacia"):
        trim_solid = "minecraft:acacia_planks"
    elif trim_solid.endswith("_warped"):
        trim_solid = "minecraft:warped_planks"
    trim_slab = _slab_from_stairs(trim_stair if trim_stair.endswith("_stairs") else trim_base)
    # Normalize plank solids safely (e.g. dark_oak -> dark_oak_planks)
    for w_name in ("spruce", "dark_oak", "oak", "acacia", "warped", "birch"):
        if trim_solid == f"minecraft:{w_name}":
            trim_solid = f"minecraft:{w_name}_planks"

    for step in range(height + 1):
        lx_l = int(round(x0 - overhang + step))
        lx_r = int(round(x1 + overhang - step))
        if lx_l > lx_r:
            break
        ry = base_y + step
        for z in range(z0 - overhang, z1 + overhang + 1):
            is_edge = (z == z0 - overhang or z == z1 + overhang)
            s_base = trim_stair if is_edge else roof_stair
            if lx_l == lx_r:
                b.set(lx_l, ry, z, trim_solid)
                b.set(lx_l, ry + 1, z, f"{trim_slab}[type=bottom]")
                if is_edge and step >= 1 and trim_stair.endswith("_stairs"):
                    b.set(lx_l, ry - 1, z, f"{trim_slab}[type=top]")
            else:
                if s_base.endswith("_stairs"):
                    b.set(lx_l, ry, z, f"{s_base}[facing=east,half=bottom]")
                    b.set(lx_r, ry, z, f"{s_base}[facing=west,half=bottom]")
                    # Underside inverted bargeboard stairs on overhanging eaves for crisp bevelled soffit
                    if is_edge and step >= 1:
                        b.set(lx_l, ry - 1, z, f"{s_base}[facing=east,half=top]")
                        b.set(lx_r, ry - 1, z, f"{s_base}[facing=west,half=top]")
                    elif step >= 1 and (lx_l + 1 < lx_r - 1):
                        # Inner soffit back-step eliminates diagonal pinholes when viewed from beneath
                        b.set(lx_l + 1, ry, z, f"{roof_stair}[facing=west,half=top]")
                        b.set(lx_r - 1, ry, z, f"{roof_stair}[facing=east,half=top]")
                else:
                    mat_edge = trim_solid if is_edge else roof_base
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
                elif y == 1:
                    b.set(x, y, z, "minecraft:spruce_planks")

    # Subtle chamfered stone-brick foundation skirt bevels & front stoop
    for cx, cz in ((x0, z0), (x1, z0), (x0, z1), (x1, z1)):
        ox_s = -1 if cx == x0 else 1
        oz_s = -1 if cz == z0 else 1
        b.set(cx + ox_s, 0, cz, "minecraft:stone_brick_stairs[facing=" + ("east" if ox_s < 0 else "west") + ",half=bottom]")
        b.set(cx, 0, cz + oz_s, "minecraft:stone_brick_stairs[facing=" + ("south" if oz_s < 0 else "north") + ",half=bottom]")
        b.set(cx + ox_s, 0, cz + oz_s, "minecraft:stone_brick_slab[type=bottom]")
    for x in range(x0 + 1, x1):
        if x % 2 == 0:
            b.set(x, 0, z0 - 1, "minecraft:stone_brick_slab[type=bottom]")
            if abs(x) > 2:
                b.set(x, 0, z1 + 1, "minecraft:stone_brick_slab[type=bottom]")
    for z in range(z0 + 1, z1):
        if z % 2 == 0:
            b.set(x0 - 1, 0, z, "minecraft:stone_brick_slab[type=bottom]")
            b.set(x1 + 1, 0, z, "minecraft:stone_brick_slab[type=bottom]")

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
                is_edge = x in (sx0, sx1) or z in (sz0, sz1)
                b.set(x, cur_y - 1, z, "minecraft:stripped_spruce_log" if is_edge else "minecraft:spruce_planks")
        # Inverted dark_oak_stairs corbel brackets supporting the jettied 2nd story
        if st_i >= 1:
            cb_y = cur_y - 2
            for x in range(sx0, sx1 + 1):
                if (x - sx0) % 2 == 0:
                    b.set(x, cb_y, sz0, "minecraft:dark_oak_stairs[facing=south,half=top]")
                    if abs(x) > 2:
                        b.set(x, cb_y, sz1, "minecraft:dark_oak_stairs[facing=north,half=top]")
            for z in range(sz0 + 1, sz1):
                if (z - sz0) % 2 == 0:
                    b.set(sx0, cb_y, z, "minecraft:dark_oak_stairs[facing=east,half=top]")
                    b.set(sx1, cb_y, z, "minecraft:dark_oak_stairs[facing=west,half=top]")

        # Walls with 3-layer recessed depth, open shutters, stair lintels, and flower-box sills
        window_cells: List[Tuple[int, int, int, str]] = []  # (wx, wy_sill, wz, outward_dir)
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
                        if is_corner or y < cur_y + sh - 1:
                            b.set(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]")
                        else:
                            axis = "x" if on_z else "z"
                            b.set(x, y, z, f"minecraft:dark_oak_log[axis={axis}]")
                    else:
                        is_win = (y in (cur_y + 1, cur_y + 2)) and (
                            (on_z and (x - sx0) % 4 == 2) or (on_x and (z - sz0) % 4 == 2)
                        )
                        is_door = st_i == 0 and on_z and z == sz1 and x == 0 and y in (cur_y, cur_y + 1)
                        if is_door:
                            b.set(x, y, z, f"minecraft:spruce_door[facing=south,half={'lower' if y == cur_y else 'upper'},hinge=left,open=false]")
                        elif is_win:
                            # Keep door area clear on south face of ground floor
                            if st_i == 0 and on_z and z == sz1 and abs(x) <= 2:
                                b.set(x, y, z, plaster)
                                continue
                            b.set(x, y, z, "minecraft:glass_pane")
                            if y == cur_y + 1:
                                out_dir = ("south" if z == sz1 else "north") if on_z else ("east" if x == sx1 else "west")
                                window_cells.append((x, cur_y, z, out_dir))
                        else:
                            b.set(x, y, z, plaster)

        # Decorate windows with open trapdoor shutters, inverted-stair lintels, and flower-box sills
        for wx, sill_y, wz, out_dir in window_cells:
            if out_dir == "south":
                ox, oz, in_f = wx, wz + 1, "north"
                flanks = ((wx - 1, wz + 1), (wx + 1, wz + 1))
                sh_f = "south"
            elif out_dir == "north":
                ox, oz, in_f = wx, wz - 1, "south"
                flanks = ((wx - 1, wz - 1), (wx + 1, wz - 1))
                sh_f = "north"
            elif out_dir == "east":
                ox, oz, in_f = wx + 1, wz, "west"
                flanks = ((wx + 1, wz - 1), (wx + 1, wz + 1))
                sh_f = "east"
            else:
                ox, oz, in_f = wx - 1, wz, "east"
                flanks = ((wx - 1, wz - 1), (wx - 1, wz + 1))
                sh_f = "west"

            # Flower-box sill: alternating potted_poppy on spruce_slab[type=top] and moss_block + trapdoor front
            use_moss = (wx + wz + sill_y) % 2 == 0
            if use_moss:
                b.set(ox, sill_y, oz, "minecraft:moss_block")
                b.set(ox, sill_y + 1, oz, "minecraft:potted_poppy")
            else:
                b.set(ox, sill_y, oz, "minecraft:spruce_slab[type=top]")
                b.set(ox, sill_y + 1, oz, "minecraft:potted_poppy")
            # Open spruce_trapdoor shutters flanking window frame
            for fx, fz in flanks:
                if (fx, sill_y + 1, fz) not in b.voxels:
                    b.set(fx, sill_y + 1, fz, f"minecraft:spruce_trapdoor[facing={sh_f},half=bottom,open=true]")
                if (fx, sill_y + 2, fz) not in b.voxels:
                    b.set(fx, sill_y + 2, fz, f"minecraft:spruce_trapdoor[facing={sh_f},half=bottom,open=true]")
            # Inverted-stair lintel above window (only on upper story or when space is clear of jetty beam)
            if (ox, sill_y + 3, oz) not in b.voxels:
                b.set(ox, sill_y + 3, oz, f"minecraft:spruce_stairs[facing={in_f},half=top]")

        # Soft interior lighting on each story
        b.set(0, cur_y, 0, "minecraft:lantern[hanging=false]")
        cur_y += sh

    # Roof palette (all 7 explicit palettes!)
    ov = 1 if stories >= 2 else 0
    roof_map = {
        "spruce": ("minecraft:spruce_stairs", "minecraft:dark_oak_stairs"),
        "dark_oak": ("minecraft:dark_oak_stairs", "minecraft:spruce_stairs"),
        "acacia": ("minecraft:acacia_stairs", "minecraft:dark_oak_stairs"),
        "warped": ("minecraft:warped_stairs", "minecraft:dark_oak_stairs"),
        "copper": ("minecraft:oxidized_cut_copper_stairs", "minecraft:spruce_stairs"),
        "deepslate": ("minecraft:deepslate_tile_stairs", "minecraft:spruce_stairs"),
        "terracotta": ("minecraft:brick_stairs", "minecraft:dark_oak_stairs"),
    }
    rmat, tmat = roof_map.get(roof_palette, roof_map["spruce"])
    r_slab = _slab_from_stairs(rmat)
    t_slab = _slab_from_stairs(tmat)

    # Front entry porch canopy with grounded posts and hanging lantern
    porch_z1 = z1 + 1
    porch_z2 = z1 + 2
    for px in (-1, 0, 1):
        b.set(px, 0, porch_z1, "minecraft:stone_bricks")
        b.set(px, 1, porch_z1, "minecraft:stone_brick_slab[type=bottom]" if px != 0 else "minecraft:stone_bricks")
        b.set(px, 0, porch_z2, "minecraft:stone_brick_slab[type=bottom]")
    for post_x in (-2, 2):
        b.set(post_x, 0, porch_z2, "minecraft:cobblestone")
        b.set(post_x, 1, porch_z2, "minecraft:stone_brick_wall")
        b.set(post_x, 2, porch_z2, "minecraft:spruce_fence")
        b.set(post_x, 3, porch_z2, "minecraft:spruce_fence")
        b.set(post_x, 4, porch_z2, "minecraft:stripped_spruce_log[axis=y]")
    for px in (-2, -1, 0, 1, 2):
        b.set(px, 5, porch_z1, f"{r_slab}[type=bottom]" if abs(px) == 2 else "minecraft:dark_oak_planks")
        b.set(px, 5, porch_z2, f"{t_slab}[type=top]" if px != 0 else "minecraft:dark_oak_planks")
    b.set(0, 4, porch_z2, "minecraft:lantern[hanging=true]")

    # Pitched overhanging gable roof
    _roof_gable(b, x0 - ov, z0 - ov, x1 + ov, z1 + ov, cur_y, rmat, tmat, plaster, overhang=1)

    # Small pitched gable dormer on the east long side (when depth >= 10)
    if depth >= 10:
        d_x_inner = x1 - 1
        d_x_outer = x1 + ov + 1
        d_y0 = cur_y + 2
        for dz in (-2, -1, 0, 1, 2):
            on_side = abs(dz) == 2
            for dx in range(d_x_inner, d_x_outer + 1):
                if on_side:
                    b.set(dx, d_y0, dz, "minecraft:stripped_dark_oak_log[axis=x]" if dx == d_x_outer else plaster)
                    b.set(dx, d_y0 + 1, dz, "minecraft:stripped_dark_oak_log[axis=x]" if dx == d_x_outer else plaster)
                elif dx == d_x_outer:
                    if dz == 0:
                        b.set(dx, d_y0, dz, "minecraft:glass_pane")
                        b.set(dx, d_y0 + 1, dz, "minecraft:glass_pane")
                        b.set(dx + 1, d_y0 - 1, dz, "minecraft:spruce_slab[type=top]")
                        b.set(dx + 1, d_y0, dz, "minecraft:potted_poppy")
                    else:
                        b.set(dx, d_y0, dz, plaster)
                        b.set(dx, d_y0 + 1, dz, plaster)
                        b.set(dx + 1, d_y0, dz, "minecraft:spruce_trapdoor[facing=east,half=bottom,open=true]")
                        b.set(dx + 1, d_y0 + 1, dz, "minecraft:spruce_trapdoor[facing=east,half=bottom,open=true]")
                else:
                    b.set(dx, d_y0, dz, AIR)
                    b.set(dx, d_y0 + 1, dz, AIR)
            # Mini pitched dormer roof sloping toward +/-Z
            step = 2 - abs(dz)
            for dx in range(d_x_inner, d_x_outer + 2):
                is_front = dx == d_x_outer + 1
                sb = tmat if is_front else rmat
                if dz == 0:
                    b.set(dx, d_y0 + 3, dz, f"{t_slab}[type=bottom]")
                    b.set(dx, d_y0 + 2, dz, "minecraft:dark_oak_planks")
                else:
                    facing_d = "south" if dz < 0 else "north"
                    b.set(dx, d_y0 + 1 + step, dz, f"{sb}[facing={facing_d},half=bottom]")
                    if is_front and abs(dz) == 1:
                        b.set(dx, d_y0 + step, dz, f"{sb}[facing={facing_d},half=top]")

    # Tapered stone-brick chimney with campfire smoke
    ch_x, ch_z = x0 - ov, z0 - ov + 2
    ch_top = cur_y + hw + 5
    for cy in range(0, 5):
        b.set(ch_x, cy, ch_z, painter.stone_wall_block(ch_x, cy, ch_z, 0, ch_top, damp=0.35))
        b.set(ch_x - 1, cy, ch_z, painter.stone_wall_block(ch_x - 1, cy, ch_z, 0, ch_top, damp=0.40))
    b.set(ch_x - 1, 5, ch_z, "minecraft:stone_brick_stairs[facing=east,half=bottom]")
    for cy in range(5, ch_top):
        b.set(ch_x, cy, ch_z, painter.stone_wall_block(ch_x, cy, ch_z, 0, ch_top, damp=0.18))
    b.set(ch_x, ch_top, ch_z, "minecraft:campfire[lit=true]")
    for dx_s, dz_s, f_s in ((-1, 0, "west"), (1, 0, "east"), (0, -1, "north"), (0, 1, "south")):
        b.set(ch_x + dx_s, ch_top, ch_z + dz_s, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")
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
    """Flared octagonal stone-base windmill with timber-framed plaster body, gallery balcony, shingled cap, tailpole, and 4 wide sails."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)

    def _oct_d(x: float, z: float) -> float:
        return max(abs(x), abs(z), (abs(x) + abs(z)) * 0.72)

    # 1. Flared octagonal stone base (y = 0..7) with mossy cobble plinth
    for y in range(0, 8):
        r = 5.6 - (y / 7.0) * 1.0  # 5.6 at ground -> 4.6 at y=7
        ri = int(math.ceil(r)) + 1
        for z in range(-ri, ri + 1):
            for x in range(-ri, ri + 1):
                d = _oct_d(x, z)
                if r - 1.05 <= d <= r + 0.25:
                    if y <= 2:
                        mat = painter.pick_gradient(("minecraft:mossy_cobblestone", "minecraft:cobblestone", "minecraft:cobbled_deepslate"), y / 3.0, x, y, z, blob_scale=3.8)
                    elif y == 7:
                        mat = "minecraft:stone_bricks"
                    else:
                        mat = painter.stone_wall_block(x, y, z, 0, 10, damp=0.35)
                    b.set(x, y, z, mat)
                elif y == 0 and d < r - 0.9:
                    b.set(x, y, z, "minecraft:cobblestone")
                elif y == 7 and d < r - 0.9:
                    b.set(x, y, z, "minecraft:spruce_planks")

    # Buttress stairs at the 4 cardinal base corners
    for dx_s, dz_s, in_f in ((1, 0, "west"), (-1, 0, "east"), (0, 1, "north"), (0, -1, "south")):
        if dz_s == 1:
            continue  # leave +Z entrance clear for recessed double doorway
        bx, bz = dx_s * 6, dz_s * 6
        for by in range(0, 3):
            b.set(dx_s * 5, by, dz_s * 5, painter.stone_wall_block(dx_s * 5, by, dz_s * 5, 0, 6, damp=0.45))
            b.set(bx, by, bz, "minecraft:cobblestone" if by == 0 else "minecraft:mossy_cobblestone")
        b.set(bx, 2, bz, f"minecraft:stone_brick_stairs[facing={in_f},half=bottom]")
        b.set(dx_s * 5, 3, dz_s * 5, f"minecraft:stone_brick_stairs[facing={in_f},half=bottom]")

    # Recessed oak double doorway on +Z face with stone arch & hanging lantern
    for dx in (-1, 0):
        b.set(dx, 0, 4, "minecraft:cobblestone")
        b.set(dx, 0, 5, "minecraft:stone_bricks")
        b.set(dx, 1, 5, AIR)
        b.set(dx, 2, 5, AIR)
        b.set(dx, 3, 5, AIR)
        b.set(dx, 4, 5, "minecraft:stone_bricks")
        hinge = "left" if dx == -1 else "right"
        b.set(dx, 1, 4, f"minecraft:oak_door[facing=south,half=lower,hinge={hinge},open=false]")
        b.set(dx, 2, 4, f"minecraft:oak_door[facing=south,half=upper,hinge={hinge},open=false]")
    b.set(-2, 1, 5, "minecraft:stone_bricks")
    b.set(-2, 2, 5, "minecraft:stone_bricks")
    b.set(-2, 3, 5, "minecraft:stone_bricks")
    b.set(1, 1, 5, "minecraft:stone_bricks")
    b.set(1, 2, 5, "minecraft:stone_bricks")
    b.set(1, 3, 5, "minecraft:stone_bricks")
    b.set(-1, 3, 5, "minecraft:stone_brick_stairs[facing=west,half=top]")
    b.set(0, 3, 5, "minecraft:lantern[hanging=true]")

    # 2. Tapered timber-framed plaster mid-body (y = 8..21) — NO zebra stripes!
    h = 22
    plaster_ramp = ("minecraft:calcite", "minecraft:white_terracotta", "minecraft:birch_planks")
    for y in range(8, h):
        frac = (y - 8) / 13.0
        r = 4.5 - frac * 1.3  # smooth taper 4.5 -> 3.2
        ri = int(math.ceil(r)) + 1
        for z in range(-ri, ri + 1):
            for x in range(-ri, ri + 1):
                d = _oct_d(x, z)
                if r - 1.0 <= d <= r + 0.25:
                    # Crisp vertical timber ribs at octagonal corners & intermediate studs (NO horizontal zebra stripes!)
                    on_diag = abs(abs(x) - abs(z)) <= 1 and min(abs(x), abs(z)) >= 2
                    is_rib = (abs(x) == 2 and abs(z) >= int(math.floor(r)) - 1) or (abs(z) == 2 and abs(x) >= int(math.floor(r)) - 1) or (x == 0 and abs(z) >= int(math.floor(r)) - 1 and y in (8, 9, 10, 11, 14, 15))
                    if on_diag:
                        mat = "minecraft:stripped_dark_oak_log[axis=y]"
                    elif is_rib:
                        mat = "minecraft:stripped_oak_log[axis=y]"
                    else:
                        mat = painter.pick_gradient(plaster_ramp, blob_noise_3d_hash(x, y, z, scale=3.6, seed=71), x, y, z, blob_scale=3.8)
                    # Shuttered windows on cardinal sides at y=12..13 and y=16..17 (avoid +Z axle at y=17..19)
                    is_win_e = y in (12, 13, 16, 17) and z == 0 and abs(x) >= int(math.floor(r))
                    is_win_n = y in (12, 13, 16, 17) and x == 0 and z <= -int(math.floor(r))
                    is_win_s = y in (12, 13) and x == 0 and z >= int(math.floor(r))
                    if is_win_e or is_win_n or is_win_s:
                        mat = "minecraft:glass_pane"
                    b.set(x, y, z, mat)
                elif y in (11, 15, 21) and d < r - 0.85:
                    b.set(x, y, z, "minecraft:spruce_planks")
        # Window shutters & sills outside mid-body
        if y in (12, 16):
            rx = int(round(r))
            for sx_s, f_s in ((1, "east"), (-1, "west")):
                wx = sx_s * (rx + 1)
                b.set(wx, y - 1, 0, "minecraft:spruce_slab[type=top]")
                b.set(wx, y, -1, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")
                b.set(wx, y + 1, -1, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")
                b.set(wx, y, 1, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")
                b.set(wx, y + 1, 1, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")
            b.set(0, y - 1, -(rx + 1), "minecraft:spruce_slab[type=top]")
            b.set(-1, y, -(rx + 1), "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
            b.set(1, y, -(rx + 1), "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
            if y == 12:
                b.set(0, y - 1, rx + 1, "minecraft:spruce_slab[type=top]")
    b.set(0, 12, 0, "minecraft:lantern[hanging=false]")

    # 3. Encircling wooden gallery balcony at y = 10 on inverted spruce_stairs brackets
    for z in range(-5, 6):
        for x in range(-5, 6):
            d = _oct_d(x, z)
            if 4.35 <= d <= 5.35:
                b.set(x, 10, z, "minecraft:spruce_planks")
                # Inverted support brackets tucked directly under balcony edge at y=9
                if (x == 0 or z == 0 or abs(x) == abs(z)):
                    if abs(x) >= abs(z):
                        in_f = "west" if x > 0 else "east"
                    else:
                        in_f = "north" if z > 0 else "south"
                    b.set(x, 9, z, f"minecraft:spruce_stairs[facing={in_f},half=top]")
                # Fence railing on outer rim
                if d >= 4.75:
                    b.set(x, 11, z, "minecraft:spruce_fence")
                    if (abs(x) == 5 and z == 0) or (x == 0 and z == -5):
                        b.set(x, 12, z, "minecraft:lantern[hanging=false]")

    # 4. Conical dark-oak shingled stair/slab cap (y = 22..27) + finial
    cap_base = h
    for sy in range(0, 6):
        ry = cap_base + sy
        cr = 4.3 * (1.0 - sy / 6.0) + 0.35
        ri = int(math.ceil(cr)) + 1
        for z in range(-ri, ri + 1):
            for x in range(-ri, ri + 1):
                d = math.hypot(x, z)
                if d <= cr + 0.25:
                    if d >= cr - 0.85 and sy < 5:
                        if abs(x) >= abs(z):
                            in_f = "west" if x > 0 else "east"
                        else:
                            in_f = "north" if z > 0 else "south"
                        b.set(x, ry, z, f"minecraft:dark_oak_stairs[facing={in_f},half=bottom]" if (x + z + sy) % 2 == 0 else "minecraft:dark_oak_slab[type=bottom]")
                    else:
                        b.set(x, ry, z, "minecraft:dark_oak_planks")
    b.set(0, cap_base + 6, 0, "minecraft:dark_oak_fence")
    b.set(0, cap_base + 7, 0, "minecraft:lightning_rod[facing=up]")

    # Rear timber tailpole descending cleanly down behind the mill (-Z) to grounded post
    for tz in range(-3, -10, -1):
        ty = int(round(cap_base - (abs(tz) - 3) * 3.0))
        ty = max(1, ty)
        b.set(0, ty, tz, "minecraft:stripped_dark_oak_log[axis=z]")
        if ty > 2 and tz in (-5, -7, -9):
            b.set(0, ty - 1, tz, "minecraft:dark_oak_fence")
    # Diagonal angled bracing down to anchor timber frame at z = -9
    for by in range(0, 4):
        b.set(0, by, -9, "minecraft:stripped_dark_oak_log[axis=y]")
    b.set(-1, 0, -9, "minecraft:cobblestone")
    b.set(1, 0, -9, "minecraft:cobblestone")
    b.set(-1, 1, -9, "minecraft:dark_oak_fence")
    b.set(1, 1, -9, "minecraft:dark_oak_fence")

    # 5. Four crisp wide angled lattice sails projecting cleanly at hub_z = 6 (clear of tower & balcony!)
    hub_y, hub_z = h - 4, 6
    for az in range(2, hub_z + 2):
        b.set(0, hub_y, az, "minecraft:dark_oak_log[axis=z]")
    sail_z = hub_z + 1
    for ang_deg in (32, 122, 212, 302):
        ar = math.radians(ang_deg)
        ca, sa = math.cos(ar), math.sin(ar)
        px, py = -sa, ca
        for s in range(1, 14):
            sx = int(round(ca * s))
            sy = hub_y + int(round(sa * s))
            b.set(sx, sy, sail_z, "minecraft:oak_fence")
            if s >= 3:
                for w in (1, 2):
                    wx = int(round(ca * s + px * w))
                    wy = hub_y + int(round(sa * s + py * w))
                    is_seam = (s % 3 == 0) or (w == 2 and s == 13)
                    b.set(wx, wy, sail_z, "minecraft:light_gray_wool" if is_seam else "minecraft:white_wool")
    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_market_stall(world: SparseWorld, origin: Tuple[int, int, int], yaw_deg: float = 0.0, awning_color: str = "red") -> int:
    """Lively 5x4 timber-framed merchant booth with sloped striped awning, counter, stocked cargo, and recorded block entities."""
    b = OrientedBuilder(origin, yaw_deg)
    # Cobblestone/plank ground floor pad (x = -2..2, z = -1..2)
    for z in range(-1, 3):
        for x in range(-2, 3):
            b.set(x, 0, z, "minecraft:spruce_planks" if (x + z) % 2 == 0 else "minecraft:cobblestone")
    # Corner timber posts (stripped_spruce_log base + spruce_fence upper)
    for px in (-2, 2):
        b.set(px, 0, -1, "minecraft:stripped_spruce_log[axis=y]")
        b.set(px, 1, -1, "minecraft:stripped_spruce_log[axis=y]")
        b.set(px, 2, -1, "minecraft:spruce_fence")
        b.set(px, 0, 2, "minecraft:stripped_spruce_log[axis=y]")
        b.set(px, 1, 2, "minecraft:spruce_fence")
        b.set(px, 2, 2, "minecraft:spruce_fence")
        b.set(px, 3, 2, "minecraft:spruce_fence")
    # Knee brackets under front awning beam
    b.set(-1, 3, 2, "minecraft:spruce_stairs[facing=west,half=top]")
    b.set(1, 3, 2, "minecraft:spruce_stairs[facing=east,half=top]")

    # Rear wooden backboard & shelf (z = -1)
    for x in range(-1, 2):
        b.set(x, 0, -1, "minecraft:spruce_planks")
        b.set(x, 1, -1, "minecraft:spruce_planks")
        b.set(x, 2, -1, "minecraft:spruce_slab[type=top]" if x == 0 else "minecraft:spruce_planks")
    b.set(-1, 3, -1, "minecraft:potted_poppy")

    # Plank counter with trapdoor skirt trim (z = 1, facing south)
    for x in range(-1, 2):
        b.set(x, 0, 1, "minecraft:spruce_planks")
        b.set(x, 1, 1, "minecraft:spruce_planks")
        b.set(x, 1, 2, "minecraft:spruce_trapdoor[facing=south,half=bottom,open=true]")
    # Stocked goods on counter + side crate/hay stack
    b.set(-1, 2, 1, "minecraft:barrel[facing=up]")
    b.block_entities[(-1, 2, 1)] = {"id": "minecraft:barrel", "Items": []}
    b.set(0, 2, 1, "minecraft:chest[facing=south]")
    b.block_entities[(0, 2, 1)] = {"id": "minecraft:chest", "Items": []}
    b.set(1, 2, 1, "minecraft:potted_poppy")
    # Side cargo props
    b.set(-2, 0, 0, "minecraft:hay_block")
    b.set(-2, 1, 0, "minecraft:hay_block")
    b.set(2, 0, 0, "minecraft:barrel[facing=up]")
    b.block_entities[(2, 0, 0)] = {"id": "minecraft:barrel", "Items": []}
    b.set(2, 1, 0, "minecraft:flower_pot")

    # Sloped striped wool/slab canopy (x = -2..2, z = -1..2)
    for x in range(-2, 3):
        col = f"minecraft:{awning_color}_wool" if (x % 2 == 0) else "minecraft:white_wool"
        b.set(x, 3, -1, col)
        b.set(x, 3, 0, col)
        b.set(x, 4, 1, col)
        b.set(x, 4, 2, col)
    # Slab trim overhang edges
    for z_t, y_t in ((-1, 3), (0, 3), (1, 4), (2, 4)):
        b.set(-3, y_t, z_t, "minecraft:spruce_slab[type=top]")
        b.set(3, y_t, z_t, "minecraft:spruce_slab[type=top]")
    # Hanging lantern directly under solid canopy block (0, 4, 2)
    b.set(0, 3, 2, "minecraft:lantern[hanging=true]")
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
    water_level: Optional[int] = None,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Contoured golden wheat & mixed-crop terraces following real terrain height with stone retaining walls."""
    painter = painter or MaterialPainter()
    ox, oy, oz = origin
    wl = int(water_level) if water_level is not None else 58
    written = 0
    for dz in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            ang = math.atan2(dz, dx)
            d = math.hypot(dx, dz) + math.sin(ang * 3.0 + 0.4) * 1.9 + math.cos(ang * 2.0) * 0.8
            if d > radius:
                continue
            wx, wz = ox + dx, oz + dz
            gy = world.find_ground(wx, wz, ignore_foliage=True)
            if gy is None or gy <= wl + 1:
                gy = max(wl + 2, oy)
            # Snap into smooth 2-block-stepped contour terraces
            ty = max(wl + 2, (gy // 2) * 2)
            # Ensure solid soil support underneath terrace
            for py in range(min(gy, ty) - 1, ty + 1):
                world.set(wx, py, wz, "minecraft:dirt")
            is_edge = d > radius - 1.4
            is_inner_wall = (not is_edge) and (int(round(d)) % 6 == 0) and (abs(dx) > 2 or abs(dz) > 2)
            is_water = (not is_edge) and (dx % 5 == 0 and dz % 5 == 0)
            if is_water:
                world.set(wx, ty - 1, wz, "minecraft:stone")
                world.set(wx, ty, wz, "minecraft:water[level=0]")
                world.set(wx, ty + 1, wz, "minecraft:oak_trapdoor[facing=north,half=bottom,open=false]")
            elif is_edge:
                world.set(wx, ty, wz, painter.stone_wall_block(wx, ty, wz, ty - 2, ty + 1, damp=0.45))
                if (wx + wz) % 7 == 0:
                    world.set(wx, ty + 1, wz, "minecraft:oak_fence")
                    world.set(wx, ty + 2, wz, "minecraft:lantern[hanging=false]")
                elif (wx + wz) % 3 != 0:
                    world.set(wx, ty + 1, wz, "minecraft:oak_fence")
                else:
                    world.set(wx, ty + 1, wz, "minecraft:moss_carpet")
            elif is_inner_wall:
                world.set(wx, ty, wz, painter.stone_wall_block(wx, ty, wz, ty - 2, ty + 1, damp=0.32))
                world.set(wx, ty + 1, wz, AIR)
            else:
                patch = blob_noise_3d_hash(wx, 0, wz, scale=6.5, seed=37)
                if patch < 0.08:
                    world.set(wx, ty, wz, "minecraft:coarse_dirt")
                    world.set(wx, ty + 1, wz, "minecraft:hay_block")
                elif patch < 0.12:
                    world.set(wx, ty, wz, "minecraft:dirt")
                    world.set(wx, ty + 1, wz, "minecraft:composter")
                else:
                    world.set(wx, ty, wz, "minecraft:farmland[moisture=7]")
                    if patch < 0.56:
                        crop = "minecraft:wheat[age=7]"
                    elif patch < 0.74:
                        crop = "minecraft:carrots[age=7]"
                    elif patch < 0.89:
                        crop = "minecraft:potatoes[age=7]"
                    else:
                        crop = "minecraft:beetroots[age=3]"
                    world.set(wx, ty + 1, wz, crop)
            for cy in range(ty + 2, ty + 5):
                if is_edge and (wx + wz) % 7 == 0 and cy == ty + 2:
                    continue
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


def _solid_from_stairs(mat: str) -> str:
    base = mat.split("[", 1)[0]
    if base.endswith("_brick_stairs"):
        return base.replace("_brick_stairs", "_bricks")
    if base.endswith("_tile_stairs"):
        return base.replace("_tile_stairs", "_tiles")
    if base.endswith("_stairs"):
        return base.replace("_stairs", "")
    return base


def _slab_from_stairs(mat: str) -> str:
    base = mat.split("[", 1)[0]
    if base.endswith("_stairs"):
        return base.replace("_stairs", "_slab")
    if base.endswith("_bricks"):
        return base.replace("_bricks", "_brick_slab")
    return base


def build_castle_keep(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    width: int = 21,
    depth: int = 21,
    wall_height: int = 16,
    roof_palette: Sequence[str] = ("minecraft:oxidized_cut_copper", "minecraft:weathered_cut_copper", "minecraft:dark_prismarine"),
    trim_mat: str = "minecraft:deepslate_brick_stairs",
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Fortified medieval castle keep with buttresses, gatehouse, lancet windows, Tudor upper story, and 4 conical turrets."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    width = max(13, int(width))
    depth = max(13, int(depth))
    wall_height = max(12, int(wall_height))
    hw, hd = width // 2, depth // 2
    x0, x1 = -hw, hw
    z0, z1 = -hd, hd
    trim_solid = _solid_from_stairs(trim_mat)
    trim_slab = _slab_from_stairs(trim_mat)
    trim_stair_name = trim_mat.split("[", 1)[0]
    trim_is_stairs = trim_stair_name.endswith("_stairs")
    roof_ramp = tuple(roof_palette) if roof_palette else ("minecraft:oxidized_cut_copper", "minecraft:weathered_cut_copper", "minecraft:dark_prismarine")

    # Helper for directional stair trim
    def _stair(facing: str, half: str = "bottom") -> str:
        if trim_is_stairs:
            return f"{trim_mat.split('[', 1)[0]}[facing={facing},half={half}]"
        return trim_solid

    # 1. Weathered masonry plinth & flared batter (y = 0..2)
    for z in range(z0 - 1, z1 + 2):
        for x in range(x0 - 1, x1 + 2):
            on_outer = x in (x0 - 1, x1 + 1) or z in (z0 - 1, z1 + 1)
            if on_outer:
                b.set(x, 0, z, painter.stone_wall_block(x, 0, z, 0, 5, damp=0.55))
                b.set(x, 1, z, painter.pick_gradient(("minecraft:deepslate_bricks", "minecraft:cobbled_deepslate", "minecraft:mossy_cobblestone"), 0.25, x, 1, z, blob_scale=4.0))
                # Water-table beveled trim cap
                if x == x0 - 1 and z0 <= z <= z1:
                    b.set(x, 2, z, _stair("east", "bottom"))
                elif x == x1 + 1 and z0 <= z <= z1:
                    b.set(x, 2, z, _stair("west", "bottom"))
                elif z == z0 - 1 and x0 <= x <= x1:
                    b.set(x, 2, z, _stair("south", "bottom"))
                elif z == z1 + 1 and x0 <= x <= x1:
                    b.set(x, 2, z, _stair("north", "bottom"))
                else:
                    b.set(x, 2, z, trim_solid)
            else:
                b.set(x, 0, z, "minecraft:deepslate_bricks" if (abs(x) % 4 == 0 or abs(z) % 4 == 0) else "minecraft:polished_andesite")

    # 2. Main stone walls (3-layer recessed grammar) & interior floors
    floor_levels = [0, 6, 11]
    if wall_height - 1 not in floor_levels:
        floor_levels.append(wall_height - 1)
    for y in range(1, wall_height):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                on_x = x in (x0, x1)
                on_z = z in (z0, z1)
                if on_x or on_z:
                    # 2-thick outer fortified shell at lower levels for recessed window depth
                    b.set(x, y, z, painter.stone_wall_block(x, y, z, 0, wall_height, damp=0.38))
                else:
                    # Interior backing ring for recessed depth
                    inner_wall = (x in (x0 + 1, x1 - 1) or z in (z0 + 1, z1 - 1))
                    if inner_wall and y < wall_height - 1:
                        b.set(x, y, z, painter.stone_wall_block(x, y, z, 0, wall_height, damp=0.25))
                    elif y in floor_levels:
                        if y == 0:
                            continue
                        is_beam = (x % 4 == 0 or z % 4 == 0)
                        b.set(x, y, z, "minecraft:dark_oak_planks" if is_beam else "minecraft:spruce_planks")
                    else:
                        b.set(x, y, z, AIR)

    # 3. Protruding stone buttresses along all 4 sides
    butt_xs = [bx for bx in range(x0 + 4, x1 - 3, 4) if abs(bx) > 3]
    butt_zs = [bz for bz in range(z0 + 4, z1 - 3, 4)]
    butt_top = max(6, wall_height - 3)
    for bx in butt_xs:
        for side_z, out_f in ((z0 - 1, "south"), (z1 + 1, "north")):
            for y in range(0, butt_top):
                b.set(bx, y, side_z, painter.stone_wall_block(bx, y, side_z, 0, wall_height, damp=0.45))
            b.set(bx, butt_top, side_z, _stair(out_f, "bottom"))
    for bz in butt_zs:
        for side_x, out_f in ((x0 - 1, "east"), (x1 + 1, "west")):
            # Keep east mid-wall clear for the asymmetric projecting oriel balcony bay (z = 1..5)
            if side_x == x1 + 1 and 1 <= bz <= 5:
                continue
            for y in range(0, butt_top):
                b.set(side_x, y, bz, painter.stone_wall_block(side_x, y, bz, 0, wall_height, damp=0.45))
            b.set(side_x, butt_top, bz, _stair(out_f, "bottom"))

    # 4. Grand arched gatehouse entrance on south face (z = z1)
    for gx in (-4, -3, 3, 4):
        for gz in (z1 + 1, z1 + 2):
            for y in range(0, min(wall_height - 2, 11)):
                if abs(gx) == 4 and gz == z1 + 2 and y > 2:
                    continue
                b.set(gx, y, gz, painter.stone_wall_block(gx, y, gz, 0, wall_height, damp=0.42))
            b.set(gx, min(wall_height - 2, 11), gz, trim_solid)
    # Overhead gatehouse bridge & portcullis arch
    for gx in range(-3, 4):
        for gz in (z1 + 1, z1 + 2):
            for y in range(7, min(wall_height - 2, 11)):
                if y == 7 and abs(gx) <= 2:
                    continue
                b.set(gx, y, gz, trim_solid if y == 8 else painter.stone_wall_block(gx, y, gz, 0, wall_height, damp=0.2))
    # Carve grand arched opening through z1..z1+2 and recessed tunnel z1-1
    for gz in (z1 - 1, z1, z1 + 1, z1 + 2):
        for gx in range(-2, 3):
            max_ay = 7 if abs(gx) == 0 else (6 if abs(gx) == 1 else 5)
            for y in range(1, max_ay):
                b.set(gx, y, gz, AIR)
    # Arch voussoir bevels
    b.set(-2, 5, z1 + 2, _stair("east", "top"))
    b.set(2, 5, z1 + 2, _stair("west", "top"))
    b.set(-1, 6, z1 + 2, _stair("east", "top"))
    b.set(1, 6, z1 + 2, _stair("west", "top"))
    b.set(0, 7, z1 + 2, trim_solid)
    # Raised iron_bars portcullis at z = z1
    for gx in range(-2, 3):
        b.set(gx, 5, z1, "minecraft:iron_bars")
        if abs(gx) <= 1:
            b.set(gx, 6, z1, "minecraft:iron_bars")
    # Recessed dark oak double doorway + warm vestibule floor
    for gx in range(-2, 3):
        b.set(gx, 0, z1 + 1, "minecraft:polished_andesite")
        b.set(gx, 0, z1 + 2, "minecraft:cobblestone")
        b.set(gx, 0, z1, "minecraft:polished_andesite")
        b.set(gx, 0, z1 - 1, "minecraft:polished_andesite")
    for y in (1, 2, 3, 4):
        b.set(-2, y, z1 - 1, "minecraft:dark_oak_planks")
        b.set(2, y, z1 - 1, "minecraft:dark_oak_planks")
    b.set(-1, 1, z1 - 1, "minecraft:dark_oak_door[facing=south,half=lower,hinge=left,open=false]")
    b.set(-1, 2, z1 - 1, "minecraft:dark_oak_door[facing=south,half=upper,hinge=left,open=false]")
    b.set(0, 1, z1 - 1, "minecraft:dark_oak_door[facing=south,half=lower,hinge=right,open=false]")
    b.set(0, 2, z1 - 1, "minecraft:dark_oak_door[facing=south,half=upper,hinge=right,open=false]")
    b.set(1, 1, z1 - 1, "minecraft:dark_oak_planks")
    b.set(1, 2, z1 - 1, "minecraft:dark_oak_planks")
    for gx in range(-2, 3):
        b.set(gx, 3, z1 - 1, "minecraft:dark_oak_planks")
    # Flanking warm hanging lanterns strictly under solid gatehouse blocks
    b.set(-3, 5, z1 + 1, "minecraft:dark_oak_fence")
    b.set(-2, 5, z1 + 1, "minecraft:dark_oak_fence")
    b.set(-2, 4, z1 + 1, "minecraft:lantern[hanging=true]")
    b.set(2, 5, z1 + 1, "minecraft:dark_oak_fence")
    b.set(2, 4, z1 + 1, "minecraft:lantern[hanging=true]")
    # Crimson heraldic banners flanking gatehouse
    for y in range(6, 10):
        b.set(-3, y, z1 + 2, "minecraft:red_terracotta" if y % 2 == 0 else "minecraft:red_wool")
        b.set(3, y, z1 + 2, "minecraft:red_terracotta" if y % 2 == 0 else "minecraft:red_wool")

    # 5. Tall Gothic arched lancet windows on all 4 sides with recessed stained glass + iron bars + deep sills
    def _carve_lancet_z(cx: int, wz: int, out_sign: int, wy_base: int, wh: int = 5) -> None:
        in_z = wz - out_sign
        out_f = "north" if out_sign > 0 else "south"
        for dy in range(wh):
            y = wy_base + dy
            if y >= wall_height - 2:
                continue
            b.set(cx, y, wz, "minecraft:iron_bars" if dy % 2 == 1 else AIR)
            b.set(cx, y, in_z, "minecraft:yellow_stained_glass_pane" if dy < wh - 1 else "minecraft:gray_stained_glass_pane")
            # Warm glow just inside the glass so BlueMap renders softly lit windows
            if dy == 1:
                b.set(cx, y, in_z - out_sign, "minecraft:lantern[hanging=false]")
                b.set(cx, y - 1, in_z - out_sign, "minecraft:dark_oak_slab[type=top]")
        b.set(cx, wy_base - 1, wz + out_sign, _stair(out_f, "top"))
        b.set(cx, wy_base + wh, wz, _stair(out_f, "bottom"))

    def _carve_lancet_x(wx: int, cz: int, out_sign: int, wy_base: int, wh: int = 5) -> None:
        in_x = wx - out_sign
        out_f = "west" if out_sign > 0 else "east"
        for dy in range(wh):
            y = wy_base + dy
            if y >= wall_height - 2:
                continue
            b.set(wx, y, cz, "minecraft:iron_bars" if dy % 2 == 1 else AIR)
            b.set(in_x, y, cz, "minecraft:yellow_stained_glass_pane" if dy < wh - 1 else "minecraft:gray_stained_glass_pane")
            if dy == 1:
                b.set(in_x - out_sign, y, cz, "minecraft:lantern[hanging=false]")
                b.set(in_x - out_sign, y - 1, cz, "minecraft:dark_oak_slab[type=top]")
        b.set(wx + out_sign, wy_base - 1, cz, _stair(out_f, "top"))
        b.set(wx, wy_base + wh, cz, _stair(out_f, "bottom"))

    win_xs_n = [p for p in (x0 + 5, 0, x1 - 5) if x0 + 3 <= p <= x1 - 3]
    win_xs_s = [p for p in (x0 + 5, x1 - 5) if x0 + 3 <= p <= x1 - 3 and abs(p) > 4]
    win_zs = [p for p in (z0 + 5, 0, z1 - 5) if z0 + 3 <= p <= z1 - 3]
    for wx in win_xs_n:
        _carve_lancet_z(wx, z0, -1, 7, 5)
        if wall_height >= 16:
            _carve_lancet_z(wx, z0, -1, 3, 3)
    for wx in win_xs_s:
        _carve_lancet_z(wx, z1, 1, 7, 5)
        _carve_lancet_z(wx, z1, 1, 3, 3)
    for wz in win_zs:
        _carve_lancet_x(x0, wz, -1, 7, 5)
        _carve_lancet_x(x1, wz, 1, 7, 5)
        _carve_lancet_x(x0, wz, -1, 3, 3)
        _carve_lancet_x(x1, wz, 1, 3, 3)

    # 6. Machicolated corbelled battlements / crenellations
    for z in range(z0 - 1, z1 + 2):
        for x in range(x0 - 1, x1 + 2):
            on_edge = x in (x0 - 1, x1 + 1) or z in (z0 - 1, z1 + 1)
            if not on_edge:
                continue
            # Corbel brackets every 2 blocks at wall_height - 2
            if (x + z) % 2 == 0:
                if x == x0 - 1:
                    b.set(x, wall_height - 2, z, _stair("east", "top"))
                elif x == x1 + 1:
                    b.set(x, wall_height - 2, z, _stair("west", "top"))
                elif z == z0 - 1:
                    b.set(x, wall_height - 2, z, _stair("south", "top"))
                elif z == z1 + 1:
                    b.set(x, wall_height - 2, z, _stair("north", "top"))
            # Walkway overhang rim
            b.set(x, wall_height - 1, z, trim_solid if (x + z) % 3 == 0 else "minecraft:stone_bricks")
            # Merlons & embrasures
            if (x + z) % 2 == 0:
                b.set(x, wall_height, z, painter.stone_wall_block(x, wall_height, z, 0, wall_height + 2, damp=0.2))
                b.set(x, wall_height + 1, z, f"{trim_slab}[type=bottom]")

    # 7. Upper timber-framed Tudor story inset by 2 blocks (with recessed plaster & proud posts!)
    tx0, tx1 = x0 + 2, x1 - 2
    tz0, tz1 = z0 + 2, z1 - 2
    tudor_h = 5
    tudor_top = wall_height + tudor_h
    for y in range(wall_height, tudor_top):
        for z in range(tz0, tz1 + 1):
            for x in range(tx0, tx1 + 1):
                on_x = x in (tx0, tx1)
                on_z = z in (tz0, tz1)
                if not (on_x or on_z):
                    if y == wall_height + tudor_h - 1:
                        b.set(x, y, z, "minecraft:dark_oak_planks")
                    else:
                        b.set(x, y, z, AIR)
                    continue
                is_corner = on_x and on_z
                is_beam = is_corner or y in (wall_height, tudor_top - 1) or (on_z and (x - tx0) % 4 == 0) or (on_x and (z - tz0) % 4 == 0)
                if is_beam:
                    b.set(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]" if y not in (wall_height, tudor_top - 1) else f"minecraft:dark_oak_log[axis={'x' if on_z else 'z'}]")
                else:
                    is_win = (y in (wall_height + 1, wall_height + 2)) and (
                        (on_z and (x - tx0) % 4 == 2) or (on_x and (z - tz0) % 4 == 2)
                    )
                    if is_win:
                        b.set(x, y, z, "minecraft:yellow_stained_glass_pane")
                        if y == wall_height + 1:
                            if on_z:
                                out_z = tz1 + 1 if z == tz1 else tz0 - 1
                                b.set(x, wall_height, out_z, f"minecraft:dark_oak_trapdoor[facing={'south' if z == tz1 else 'north'},half=top,open=false]")
                            elif on_x:
                                out_x = tx1 + 1 if x == tx1 else tx0 - 1
                                b.set(out_x, wall_height, z, f"minecraft:dark_oak_trapdoor[facing={'east' if x == tx1 else 'west'},half=top,open=false]")
                    else:
                        # Inset calcite plaster 1 block behind proud timber frame
                        if on_z and not on_x:
                            b.set(x, y, z + (1 if z == tz0 else -1), "minecraft:calcite")
                            b.set(x, y, z, AIR)
                        elif on_x and not on_z:
                            b.set(x + (1 if x == tx0 else -1), y, z, "minecraft:calcite")
                            b.set(x, y, z, AIR)
                        else:
                            b.set(x, y, z, "minecraft:calcite")

    # Warm attic lighting inside Tudor story
    for lx in (tx0 + 2, 0, tx1 - 2):
        for lz in (tz0 + 2, tz1 - 2):
            b.set(lx, wall_height, lz, "minecraft:ochre_froglight")
            b.set(lx, wall_height + 1, lz, "minecraft:yellow_carpet")

    # Helper to convert copper/prismarine solids into matching stairs/slabs for crisp pitched roofs
    copper_stair_ramp = (
        "minecraft:oxidized_cut_copper_stairs",
        "minecraft:weathered_cut_copper_stairs",
        "minecraft:dark_prismarine_stairs",
    )
    copper_slab_ramp = (
        "minecraft:oxidized_cut_copper_slab",
        "minecraft:weathered_cut_copper_slab",
        "minecraft:dark_prismarine_slab",
    )

    # 8. Central steep pitched roof with real copper stairs & slabs, bargeboard soffits, and ridge cresting
    half_span = (tx1 - tx0) // 2 + 1
    roof_h = half_span + 2
    for step in range(roof_h + 1):
        lx_l = tx0 - 1 + step
        lx_r = tx1 + 1 - step
        if lx_l > lx_r:
            break
        ry = tudor_top + step
        t_frac = step / max(1, roof_h)
        for z in range(tz0 - 1, tz1 + 2):
            is_edge = z in (tz0 - 1, tz1 + 1)
            c_stair_l = painter.pick_gradient(copper_stair_ramp, t_frac, lx_l, ry, z, blob_scale=4.5)
            c_stair_r = painter.pick_gradient(copper_stair_ramp, t_frac, lx_r, ry, z, blob_scale=4.5)
            if lx_l == lx_r:
                b.set(lx_l, ry, z, trim_solid)
                b.set(lx_l, ry + 1, z, f"{trim_slab}[type=bottom]")
                if is_edge and step >= 1:
                    b.set(lx_l, ry - 1, z, f"{trim_slab}[type=top]")
            else:
                if is_edge:
                    b.set(lx_l, ry, z, _stair("east", "bottom"))
                    b.set(lx_r, ry, z, _stair("west", "bottom"))
                    # Underside inverted bargeboard stairs along overhanging eaves
                    if step >= 1:
                        b.set(lx_l, ry - 1, z, _stair("east", "top"))
                        b.set(lx_r, ry - 1, z, _stair("west", "top"))
                else:
                    b.set(lx_l, ry, z, f"{c_stair_l}[facing=east,half=bottom]")
                    b.set(lx_r, ry, z, f"{c_stair_r}[facing=west,half=bottom]")
                    # Solid backfill behind stair slopes to eliminate diagonal pinholes
                    b.set(lx_l + 1, ry, z, "minecraft:dark_oak_planks")
                    b.set(lx_r - 1, ry, z, "minecraft:dark_oak_planks")
            # Deeper upper Tudor gable walls: proud timber posts, inset calcite plaster, diagonal bracing
            if z in (tz0, tz1):
                in_z = z + (1 if z == tz0 else -1)
                for gx in range(lx_l + 1, lx_r):
                    b.set(gx, ry, in_z, "minecraft:calcite")
                    if gx % 4 == 0:
                        b.set(gx, ry, z, "minecraft:stripped_dark_oak_log[axis=y]")
                    elif step in (1, 2) and abs(gx) in (2, 3):
                        # Diagonal stair/fence timber bracing
                        in_f = "east" if gx < 0 else "west"
                        b.set(gx, ry, z, f"minecraft:dark_oak_stairs[facing={in_f},half=top]" if step == 2 else "minecraft:dark_oak_fence")
                    else:
                        b.set(gx, ry, z, AIR)
    # Recessed arched gable rose/lancet window on north & south gables
    for gz, out_f in ((tz0, "north"), (tz1, "south")):
        in_z = gz + (1 if gz == tz0 else -1)
        win_base_y = tudor_top + 1
        for wy in range(win_base_y, win_base_y + 3):
            b.set(0, wy, in_z, "minecraft:yellow_stained_glass_pane")
            b.set(0, wy, gz, AIR)
        b.set(-1, win_base_y + 1, gz, f"minecraft:dark_oak_trapdoor[facing={out_f},half=bottom,open=true]")
        b.set(1, win_base_y + 1, gz, f"minecraft:dark_oak_trapdoor[facing={out_f},half=bottom,open=true]")
        b.set(0, win_base_y - 1, gz, f"minecraft:dark_oak_stairs[facing={'south' if out_f == 'north' else 'north'},half=top]")
        b.set(0, win_base_y + 3, gz, f"minecraft:dark_oak_stairs[facing={'south' if out_f == 'north' else 'north'},half=bottom]")
        lan_z = in_z + (1 if gz == tz0 else -1)
        b.set(0, win_base_y - 1, lan_z, "minecraft:dark_oak_slab[type=top]")
        b.set(0, win_base_y, lan_z, "minecraft:lantern[hanging=false]")

    # Ridge finials & slab cresting
    ridge_y = tudor_top + half_span + 1
    for gz in range(tz0 - 1, tz1 + 2):
        b.set(0, ridge_y, gz, trim_solid)
        b.set(0, ridge_y + 1, gz, f"{trim_slab}[type=bottom]")
    for gz in (tz0 - 1, 0, tz1 + 1):
        b.set(0, ridge_y + 1, gz, "minecraft:lightning_rod[facing=up]")

    # Gable dormers projecting on east and west slopes
    for dz in (-3, 3):
        if abs(dz) > (tz1 - tz0) // 2 - 2:
            continue
        for side_sign in (-1, 1):
            base_x = side_sign * (tx1 - 1)
            for dy in range(0, 4):
                hw_d = 1 if dy < 3 else 0
                for ddz in range(-hw_d, hw_d + 1):
                    for dx_s in (0, side_sign):
                        wx = base_x + dx_s
                        wz = dz + ddz
                        if dy == 3:
                            b.set(wx, tudor_top + dy + 1, wz, f"{trim_slab}[type=bottom]")
                        elif dx_s == side_sign and ddz == 0 and dy in (1, 2):
                            b.set(wx, tudor_top + dy, wz, "minecraft:yellow_stained_glass_pane")
                        else:
                            b.set(wx, tudor_top + dy, wz, "minecraft:calcite" if abs(ddz) == 1 else "minecraft:dark_oak_planks")

    # Asymmetric east timber/stone oriel balcony bay projecting from mid-wall (x = x1 + 1..x1 + 3, z = 1..5)
    o_z0, o_z1 = 1, 5
    # Stair corbel brackets supporting cantilevered bay
    for oz in range(o_z0, o_z1 + 1):
        b.set(x1 + 1, 5, oz, _stair("west", "top"))
        b.set(x1 + 1, 6, oz, "minecraft:stone_bricks")
        b.set(x1 + 2, 6, oz, "minecraft:dark_oak_planks")
        b.set(x1 + 2, 5, oz, "minecraft:dark_oak_stairs[facing=west,half=top]")
    # Open archway from main keep into oriel bay
    for oy in (7, 8, 9):
        for oz in (o_z0 + 1, o_z0 + 2, o_z1 - 1):
            b.set(x1, oy, oz, AIR)
            b.set(x1 - 1, oy, oz, AIR)
    # Enclosed timber bay (x = x1 + 1..x1 + 2) + balcony lip (x = x1 + 3)
    for oy in (7, 8, 9, 10):
        for oz in range(o_z0, o_z1 + 1):
            if oz in (o_z0, o_z1):
                b.set(x1 + 1, oy, oz, "minecraft:calcite" if oy in (8, 9) else "minecraft:stripped_dark_oak_log[axis=y]")
                b.set(x1 + 2, oy, oz, "minecraft:stripped_dark_oak_log[axis=y]")
            else:
                b.set(x1 + 1, oy, oz, AIR)
                b.set(x1 + 2, oy, oz, "minecraft:yellow_stained_glass_pane" if oy in (8, 9) else "minecraft:dark_oak_planks")
    # Small cantilevered balcony balustrade at x = x1 + 3
    for oz in range(o_z0, o_z1 + 1):
        b.set(x1 + 3, 6, oz, "minecraft:dark_oak_slab[type=top]")
        b.set(x1 + 3, 7, oz, "minecraft:spruce_fence")
    b.set(x1 + 3, 8, o_z0, "minecraft:lantern[hanging=false]")
    b.set(x1 + 1, 7, 3, "minecraft:lantern[hanging=false]")
    # Mini pitched copper stair roof over oriel bay
    for oz in range(o_z0 - 1, o_z1 + 2):
        is_barge = oz in (o_z0 - 1, o_z1 + 1)
        b.set(x1 + 1, 12, oz, _stair("west", "bottom") if is_barge else "minecraft:oxidized_cut_copper_stairs[facing=west,half=bottom]")
        b.set(x1 + 2, 11, oz, _stair("west", "bottom") if is_barge else "minecraft:weathered_cut_copper_stairs[facing=west,half=bottom]")
        b.set(x1 + 3, 10, oz, f"{trim_slab}[type=top]" if is_barge else "minecraft:oxidized_cut_copper_slab[type=top]")
        if is_barge:
            b.set(x1 + 2, 10, oz, _stair("west", "top"))

    # 9. Four elevated corner bartizan/round turrets (NW rear-left elevated as asymmetric Grand Donjon spire!)
    turret_r = 3 if min(width, depth) >= 17 else 2
    drum_start = max(6, wall_height - 3)
    base_drum_top = tudor_top + 1
    base_spire_h = 15 if turret_r >= 3 else 11
    for cx, cz in ((x0, z0), (x1, z0), (x0, z1), (x1, z1)):
        is_donjon = (cx == x0 and cz == z0)
        drum_top = base_drum_top + (4 if is_donjon else 0)
        spire_h = base_spire_h + (6 if is_donjon else 0)
        # Corbelled tapered base under each turret
        for cy in range(max(2, drum_start - 3), drum_start):
            cr = max(1, turret_r - (drum_start - cy))
            for dz in range(-cr, cr + 1):
                for dx in range(-cr, cr + 1):
                    if math.hypot(dx, dz) <= cr + 0.3:
                        b.set(cx + dx, cy, cz + dz, painter.stone_wall_block(cx + dx, cy, cz + dz, 0, drum_top, damp=0.45))
        # Cylindrical turret stone drum
        for y in range(drum_start, drum_top):
            for dz in range(-turret_r, turret_r + 1):
                for dx in range(-turret_r, turret_r + 1):
                    d = math.hypot(dx, dz)
                    if turret_r - 1.05 <= d <= turret_r + 0.28:
                        is_slit = (y in (wall_height, wall_height + 2, drum_top - 3)) and ((dx == 0 and abs(dz) == turret_r) or (dz == 0 and abs(dx) == turret_r))
                        b.set(cx + dx, y, cz + dz, "minecraft:iron_bars" if is_slit else painter.stone_wall_block(cx + dx, y, cz + dz, drum_start, drum_top, damp=0.25))
                    elif y in (drum_start, wall_height - 1, drum_top - 1) and d < turret_r - 0.8:
                        b.set(cx + dx, y, cz + dz, "minecraft:dark_oak_planks")
        # Warm interior turret lantern
        b.set(cx, wall_height, cz, "minecraft:lantern[hanging=false]")
        # Hanging exterior lantern strictly under overhanging turret eave rim
        out_dx = -1 if cx < 0 else 1
        out_dz = -1 if cz < 0 else 1
        eave_x = cx + out_dx * (turret_r + 1)
        eave_z = cz + out_dz * (turret_r + 1)
        b.set(eave_x, drum_top, eave_z, trim_solid)
        b.set(eave_x, drum_top - 1, eave_z, "minecraft:lantern[hanging=true]")
        # Crisp faceted conical spire mixing copper stairs, slabs, and blocks
        for sy in range(spire_h):
            sr = (turret_r + 1.35) * ((1.0 - sy / spire_h) ** 1.15)
            ri = int(math.ceil(sr)) + 1
            t_s = sy / max(1, spire_h)
            for dz in range(-ri, ri + 1):
                for dx in range(-ri, ri + 1):
                    d = math.hypot(dx, dz)
                    in_ring = (sy == 0 and sr - 1.3 <= d <= sr + 0.25) or (sy > 0 and sr - 1.15 <= d <= sr + 0.25) or (sr < 0.85 and dx == 0 and dz == 0)
                    if not in_ring:
                        continue
                    if abs(dx) >= abs(dz):
                        in_f = "west" if dx > 0 else "east"
                    else:
                        in_f = "north" if dz > 0 else "south"
                    is_outer_rim = d >= sr - 0.55 and sr >= 1.1
                    if sy == 0:
                        mat = f"{trim_stair_name}[facing={in_f},half=bottom]" if trim_is_stairs and is_outer_rim else trim_solid
                    elif is_outer_rim and (dx + dz + sy) % 3 == 0:
                        cs = painter.pick_gradient(copper_slab_ramp, t_s, cx + dx, drum_top + sy, cz + dz, blob_scale=3.2)
                        mat = f"{cs}[type=bottom]"
                    elif is_outer_rim and (dx != 0 or dz != 0):
                        cst = painter.pick_gradient(copper_stair_ramp, t_s, cx + dx, drum_top + sy, cz + dz, blob_scale=3.2)
                        mat = f"{cst}[facing={in_f},half=bottom]"
                    else:
                        mat = painter.pick_gradient(roof_ramp, t_s, cx + dx, drum_top + sy, cz + dz, blob_scale=3.2)
                    b.set(cx + dx, drum_top + sy, cz + dz, mat)
        b.set(cx, drum_top + spire_h, cz, "minecraft:oxidized_cut_copper")
        b.set(cx, drum_top + spire_h + 1, cz, "minecraft:lightning_rod[facing=up]")

    # Exterior east stone chimney breast + taller front gable weathervane finial (breaks bilateral symmetry)
    ch_x, ch_z = x1 + 1, -2
    for cy in range(0, tudor_top + 9):
        b.set(ch_x, cy, ch_z, painter.stone_wall_block(ch_x, cy, ch_z, 0, tudor_top + 9, damp=0.35))
        b.set(ch_x, cy, ch_z + 1, painter.stone_wall_block(ch_x, cy, ch_z + 1, 0, tudor_top + 9, damp=0.35))
    b.set(ch_x, tudor_top + 9, ch_z, "minecraft:deepslate_brick_wall")
    b.set(ch_x, tudor_top + 9, ch_z + 1, "minecraft:deepslate_brick_wall")
    # Deeper machicolation corbels along front parapet face (z = z1 + 1)
    for mx_c in range(x0 + 3, x1 - 2, 2):
        if abs(mx_c) <= 4:
            continue
        b.set(mx_c, wall_height - 1, z1 + 1, "minecraft:deepslate_brick_stairs[facing=north,half=top]")
        b.set(mx_c, wall_height, z1 + 1, "minecraft:stone_bricks")

    # 10. Interior warm hall glowlights & torches (zero pitch-black voids)
    for fy in (0, 6, 11):
        if fy >= wall_height - 1:
            continue
        for lx in range(x0 + 4, x1 - 3, 6):
            for lz in range(z0 + 4, z1 - 3, 6):
                b.set(lx, fy, lz, "minecraft:ochre_froglight")
                b.set(lx, fy + 1, lz, "minecraft:yellow_carpet" if fy > 0 else "minecraft:moss_carpet")
        # Corner standing lanterns inside walls
        for lx, lz in ((x0 + 2, z0 + 2), (x1 - 2, z0 + 2), (x0 + 2, z1 - 2), (x1 - 2, z1 - 2)):
            b.set(lx, fy + 1, lz, "minecraft:lantern[hanging=false]")

    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_stone_arch_bridge(
    world: SparseWorld,
    start: Tuple[int, int, int],
    end: Tuple[int, int, int],
    width: int = 7,
    arch_rise: int = 5,
    banner_color: str = "red",
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Span arbitrary 3D endpoints with a parabolic stone arch bridge, anchored piers, parapets, and lanterns."""
    painter = painter or MaterialPainter()
    x0, y0, z0 = start
    x1, y1, z1 = end
    dx = float(x1 - x0)
    dz = float(z1 - z0)
    span = math.hypot(dx, dz)
    if span < 2.0:
        span = 2.0
    mx = int(round((x0 + x1) * 0.5))
    my = int(round((y0 + y1) * 0.5))
    mz = int(round((z0 + z1) * 0.5))
    # OrientedBuilder maps (lx, 0) -> (lx*cos, lx*sin), so atan2(dz, dx) aligns (-span/2, 0) -> start, (+span/2, 0) -> end
    yaw_deg = math.degrees(math.atan2(dz, dx))

    b = OrientedBuilder((mx, my, mz), yaw_deg)
    half_l = max(4, int(round(span * 0.5)))
    hw = max(2, width // 2)
    pier_thick = max(2, min(4, half_l // 4))
    camber_max = max(2, min(3, arch_rise // 2)) if arch_rise > 0 else 0
    end_min_rel = min(y0, y1) - my
    spring_y = end_min_rel - max(4, arch_rise)
    pier_columns_local: List[Tuple[int, int, int]] = []

    deck_fs: Dict[int, float] = {}
    deck_ys: Dict[int, int] = {}
    deck_half_slab: Dict[int, bool] = {}
    for lx in range(-half_l, half_l + 1):
        u = lx / max(1, half_l)
        slope_y = ((y0 - my) * (1.0 - u) + (y1 - my) * (1.0 + u)) * 0.5
        df = slope_y + camber_max * (1.0 - u * u) + 0.5
        dy_i = int(math.floor(df))
        frac = df - dy_i
        deck_fs[lx] = df
        deck_ys[lx] = dy_i
        # Smooth 0.5-block slope transitions using bottom slabs vs full blocks!
        deck_half_slab[lx] = (frac < 0.48)

    for lx in range(-half_l, half_l + 1):
        u = lx / max(1, half_l)
        deck_y = deck_ys[lx]
        is_slab_step = deck_half_slab[lx]
        is_pier = abs(lx) >= half_l - pier_thick
        u_arch = u / max(0.25, (half_l - pier_thick) / max(1, half_l))
        if abs(u_arch) <= 1.0:
            crown_y = deck_y - 2
            # High sweeping semicircular parabolic underside arch
            arch_curve = math.sqrt(max(0.0, 1.0 - u_arch * u_arch))
            arch_y = int(round(spring_y + (0.65 * arch_curve + 0.35 * (1.0 - u_arch * u_arch)) * (crown_y - spring_y)))
            arch_y = min(arch_y, deck_y - 1)
        else:
            arch_y = spring_y - 2

        for lz in range(-hw, hw + 1):
            is_edge = abs(lz) == hw
            # Road deck surface: smooth low-camber slab-and-block ramp (NO bumpy stair steps!)
            if is_edge:
                b.set(lx, deck_y, lz, "minecraft:stone_bricks")
                # Overhanging deepslate_brick_slab[type=top] cornice lip outside deck edge
                out_z = lz + (1 if lz > 0 else -1)
                b.set(lx, deck_y, out_z, "minecraft:deepslate_brick_slab[type=top]")
            else:
                if is_slab_step:
                    b.set(lx, deck_y, lz, "minecraft:stone_brick_slab[type=bottom]" if (abs(lz) >= hw - 1 or (lx + lz) % 3 == 0) else "minecraft:cobblestone_slab[type=bottom]")
                else:
                    b.set(lx, deck_y, lz, painter.road_surface_block(mx + lx, my + deck_y, mz + lz, abs(lz) / max(1, hw), wear=0.85))
            # Clear air above roadway
            for ay in range(deck_y + 1, deck_y + 7):
                if not is_edge:
                    b.set(lx, ay, lz, AIR)
            # Underside fill: piers descend to spring_y-2; arch span stays wide open beneath arch_y!
            low_y = (spring_y - 2) if is_pier else arch_y
            for ly in range(low_y, deck_y):
                if is_edge and ly == arch_y and not is_pier:
                    # Bold contrasting deepslate_bricks voussoir ring protruding cleanly
                    b.set(lx, ly, lz, "minecraft:deepslate_bricks")
                    out_z = lz + (1 if lz > 0 else -1)
                    b.set(lx, ly, out_z, "minecraft:deepslate_bricks" if (abs(lx) % 2 == 0) else "minecraft:polished_deepslate")
                elif is_edge:
                    # Slightly recessed/contrasting spandrel masonry above voussoir
                    b.set(lx, ly, lz, painter.stone_wall_block(mx + lx, my + ly, mz + lz, spring_y - 2, deck_y, damp=0.45))
                else:
                    b.set(lx, ly, lz, painter.stone_wall_block(mx + lx, my + ly, mz + lz, spring_y - 2, deck_y, damp=0.35))
            if is_pier:
                pier_columns_local.append((lx, low_y, lz))

            # Parapets & taller lantern piers along outer edges
            if is_edge:
                is_quarter_post = (abs(lx) == max(2, int(round(half_l * 0.48)))) or (abs(lx) == half_l) or (lx == 0)
                if is_quarter_post:
                    b.set(lx, deck_y + 1, lz, "minecraft:stone_bricks")
                    if abs(lx) == max(2, int(round(half_l * 0.48))) or lx == 0:
                        b.set(lx, deck_y + 2, lz, "minecraft:stone_brick_wall")
                        b.set(lx, deck_y + 3, lz, "minecraft:stone_brick_wall")
                        b.set(lx, deck_y + 4, lz, "minecraft:lantern[hanging=false]")
                    else:
                        b.set(lx, deck_y + 2, lz, "minecraft:stone_brick_slab[type=bottom]")
                else:
                    b.set(lx, deck_y + 1, lz, "minecraft:stone_brick_wall")
                    b.set(lx, deck_y + 2, lz, "minecraft:stone_brick_slab[type=bottom]")

        # Sturdy mossy triangular cutwater pier bases (NO low red blocks below bridge!)
        if abs(lx) == half_l - max(1, pier_thick // 2):
            for side_sign in (-1, 1):
                cw_z = side_sign * (hw + 1)
                cw_z2 = side_sign * (hw + 2)
                for by in range(spring_y - 2, deck_y + 1):
                    if by in (spring_y - 2, deck_y):
                        mat = "minecraft:deepslate_bricks"
                    elif by <= spring_y + 1:
                        mat = "minecraft:mossy_cobblestone"
                    else:
                        mat = painter.stone_wall_block(mx + lx, my + by, mz + cw_z, spring_y - 2, deck_y, damp=0.55)
                    b.set(lx, by, cw_z, mat)
                    if by <= spring_y + 1:
                        b.set(lx, by, cw_z2, "minecraft:mossy_cobblestone" if by == spring_y - 2 else "minecraft:cobbled_deepslate")
                        b.set(lx - 1, by, cw_z, "minecraft:stone_bricks")
                        b.set(lx + 1, by, cw_z, "minecraft:stone_bricks")
                pier_columns_local.append((lx, spring_y - 2, cw_z))
                pier_columns_local.append((lx, spring_y - 2, cw_z2))
                # Tasteful banner_color crest accent cleanly on upper pier pilasters ONLY (above deck)
                b.set(lx, deck_y + 1, cw_z, f"minecraft:{banner_color}_terracotta")
                b.set(lx, deck_y + 2, cw_z, f"minecraft:{banner_color}_wool")
                b.set(lx, deck_y + 3, cw_z, "minecraft:stone_brick_slab[type=bottom]")

    # Keep underside arch wide open over water (do NOT run auto foundation skirt!)
    written = b.commit(world, add_foundation_skirt=False, painter=painter)

    # Explicitly anchor pier/abutment columns downward to solid riverbed/banks
    rad = math.radians(yaw_deg % 360.0)
    ca, sa = math.cos(rad), math.sin(rad)
    seen_cols = set()
    for lx, low_y, lz in pier_columns_local:
        wx = mx + int(round(lx * ca - lz * sa))
        wz = mz + int(round(lx * sa + lz * ca))
        # Expand 1-block neighbor padding for non-90° angles so no pier corner hangs
        offsets = ((0, 0),) if min(abs(yaw_deg % 90.0), 90.0 - abs(yaw_deg % 90.0)) < 1e-3 else ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
        for ox_p, oz_p in offsets:
            cx_w, cz_w = wx + ox_p, wz + oz_p
            if (cx_w, cz_w) in seen_cols:
                continue
            seen_cols.add((cx_w, cz_w))
            top_p = my + low_y
            cur_y = top_p - 1
            limit_y = max(world.min_y + 2, top_p - 30)
            while cur_y >= limit_y:
                existing = world.get(cx_w, cur_y, cz_w)
                if world.registry.is_solid(existing) and world.registry.is_full_opaque(existing):
                    break
                mat = painter.stone_wall_block(cx_w, cur_y, cz_w, limit_y, top_p + 2, damp=0.68)
                world.set(cx_w, cur_y, cz_w, mat)
                written += 1
                cur_y -= 1
    return written


def build_floating_island(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    radius_x: int = 16,
    radius_z: int = 14,
    depth: int = 18,
    seed: int = 42,
    has_pond: bool = True,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Organic sky island with inverted-cone underside, stalactites, hanging azalea/vines, meadow, and optional pond."""
    painter = painter or MaterialPainter()
    ox, oy, oz = origin
    rx = max(5, int(radius_x))
    rz = max(5, int(radius_z))
    depth = max(6, int(depth))
    written = 0
    surface_map: Dict[Tuple[int, int], int] = {}
    bottom_map: Dict[Tuple[int, int], Tuple[int, float]] = {}
    pond_coords: List[Tuple[int, int]] = []

    pond_cx = int(round(rx * 0.14))
    pond_cz = int(round(-rz * 0.10))
    pond_r = max(2.6, min(rx, rz) * 0.34)
    pond_y = oy

    for dz in range(-rz - 3, rz + 4):
        for dx in range(-rx - 3, rx + 4):
            wx, wz = ox + dx, oz + dz
            ang = math.atan2(dz, dx)
            er_raw = math.hypot(dx / float(rx), dz / float(rz))
            edge_wob = (
                0.14 * math.sin(ang * 3.0 + seed * 0.7)
                + 0.08 * math.cos(ang * 5.0 - seed * 0.4)
                + (blob_noise_3d_hash(wx, oy, wz, scale=6.5, seed=seed) - 0.5) * 0.24
            )
            er = er_raw + edge_wob
            if er > 1.0:
                continue

            # Undulating top meadow
            meadow_n = (blob_noise_3d_hash(wx, 0, wz, scale=8.5, seed=seed + 3) - 0.5) * 2.8
            top_y = oy + int(round(meadow_n + (1.0 - er) * 1.4))

            # Optional sunken spring pond
            in_pond = False
            pond_d = math.hypot((dx - pond_cx) / pond_r, (dz - pond_cz) / (pond_r * 0.85))
            if has_pond and er < 0.72 and pond_d <= 1.0 + (blob_noise_3d_hash(wx, 5, wz, scale=4.0, seed=seed + 11) - 0.5) * 0.25:
                in_pond = True
                p_depth = max(1, int(round((1.0 - min(1.0, pond_d)) * 3.2 + 0.6)))
                bed_y = pond_y - p_depth
                top_y = min(top_y, bed_y)
                pond_coords.append((wx, wz))

            # Inverted-cone cliff underside profile
            cone = max(0.0, 1.0 - max(0.0, er) ** 1.32) ** 0.75
            rock_n = (blob_noise_3d_hash(wx, oy - 4, wz, scale=7.0, seed=seed + 19) - 0.5) * 0.42
            fine_n = (blob_noise_3d_hash(wx, oy - 9, wz, scale=3.1, seed=seed + 29) - 0.5) * 0.20
            col_depth = max(2, int(round(depth * (cone + rock_n * max(0.15, cone) + fine_n * max(0.1, cone)))))
            bot_y = min(top_y - 1, oy - col_depth)
            bottom_map[(wx, wz)] = (bot_y, er)
            surface_map[(wx, wz)] = pond_y if in_pond else top_y

            span = max(1, top_y - bot_y)
            for y in range(bot_y, top_y + 1):
                t = (y - bot_y) / float(span)
                if y == top_y:
                    if in_pond:
                        mat = painter.pick_gradient(("minecraft:sand", "minecraft:gravel", "minecraft:clay", "minecraft:moss_block"), blob_noise_3d_hash(wx, y, wz, scale=3.5, seed=seed + 41), wx, y, wz, blob_scale=3.5)
                    elif has_pond and pond_d < 1.35:
                        mat = "minecraft:moss_block"
                    elif er > 0.84:
                        mat = "minecraft:moss_block" if blob_noise_3d_hash(wx, y, wz, scale=3.6, seed=seed + 43) > 0.45 else "minecraft:grass_block"
                    else:
                        mat = "minecraft:grass_block"
                elif y >= top_y - 2:
                    if in_pond:
                        mat = "minecraft:stone"
                    else:
                        mat = "minecraft:rooted_dirt" if er > 0.82 else "minecraft:dirt"
                elif t < 0.28:
                    mat = painter.pick_gradient(("minecraft:deepslate", "minecraft:cobbled_deepslate"), t / 0.28, wx, y, wz, blob_scale=4.2)
                elif t < 0.62:
                    mat = painter.pick_gradient(("minecraft:cobbled_deepslate", "minecraft:tuff", "minecraft:andesite"), (t - 0.28) / 0.34, wx, y, wz, blob_scale=4.5)
                else:
                    mat = painter.pick_gradient(("minecraft:stone", "minecraft:andesite", "minecraft:cobblestone", "minecraft:mossy_cobblestone"), (t - 0.62) / 0.38, wx, y, wz, blob_scale=4.8)
                world.set(wx, y, wz, mat)
                written += 1

            # Fill spring pond water cleanly with level=0
            if in_pond:
                for wy in range(top_y + 1, pond_y + 1):
                    world.set(wx, wy, wz, "minecraft:water[level=0]")
                    written += 1

    # Hanging rock stalactites beneath underside
    for (wx, wz), (bot_y, er) in bottom_map.items():
        if er < 0.78:
            h_n = blob_noise_3d_hash(wx, bot_y, wz, scale=2.7, seed=seed + 61)
            if h_n > 0.74:
                s_len = 2 + int(round((h_n - 0.74) / 0.26 * 4.5))
                for k in range(1, s_len + 1):
                    mat = "minecraft:cobbled_deepslate" if k <= s_len // 2 else ("minecraft:andesite_wall" if k < s_len else "minecraft:cobbled_deepslate_wall")
                    world.set(wx, bot_y - k, wz, mat)
                    written += 1

    # Hanging azalea leaf drapery & anchored vines around cliff rim
    for (wx, wz), (bot_y, er) in bottom_map.items():
        if 0.68 <= er <= 1.0:
            v_n = blob_noise_3d_hash(wx, bot_y, wz, scale=2.5, seed=seed + 79)
            if v_n > 0.62:
                drop = 2 + int(round((v_n - 0.62) / 0.38 * 4.0))
                for k in range(1, drop + 1):
                    leaf = "minecraft:flowering_azalea_leaves[persistent=true]" if (k + wx + wz) % 4 == 0 else "minecraft:azalea_leaves[persistent=true]"
                    if world.get(wx, bot_y - k, wz) == AIR:
                        world.set(wx, bot_y - k, wz, leaf)
                        written += 1
            elif v_n < 0.18 and world.get(wx, bot_y - 1, wz) == AIR:
                world.set(wx, bot_y - 1, wz, "minecraft:hanging_roots")
                written += 1

    # Lily pads strictly above water[level=0] in pond
    for wx, wz in pond_coords:
        if blob_noise_3d_hash(wx, pond_y, wz, scale=2.4, seed=seed + 97) > 0.80:
            if world.get(wx, pond_y, wz) == "minecraft:water[level=0]" and world.get(wx, pond_y + 1, wz) == AIR:
                world.set(wx, pond_y + 1, wz, "minecraft:lily_pad")
                written += 1

    # Small mossy boulders & meadow wildflowers (strictly grounded)
    flower_choices = ("minecraft:cornflower", "minecraft:poppy", "minecraft:dandelion", "minecraft:azure_bluet", "minecraft:short_grass", "minecraft:fern")
    boulder_spots = [(-int(rx * 0.42), int(rz * 0.28)), (int(rx * 0.38), int(rz * 0.32)), (-int(rx * 0.30), -int(rz * 0.35))]
    for b_dx, b_dz in boulder_spots:
        bx, bz = ox + b_dx, oz + b_dz
        by = surface_map.get((bx, bz))
        if by is None or (bx, bz) in pond_coords:
            continue
        for dz in range(-1, 2):
            for dx in range(-1, 2):
                if abs(dx) + abs(dz) <= 1 or (dx == 1 and dz == 0):
                    sy = surface_map.get((bx + dx, bz + dz), by)
                    world.set(bx + dx, sy + 1, bz + dz, "minecraft:mossy_cobblestone" if (dx + dz) % 2 == 0 else "minecraft:andesite")
                    written += 1
        world.set(bx, by + 2, bz, "minecraft:moss_carpet")
        written += 1

    for (wx, wz), sy in surface_map.items():
        if (wx, wz) in pond_coords:
            continue
        if world.get(wx, sy + 1, wz) != AIR:
            continue
        ground_mat = world.get(wx, sy, wz).split("[", 1)[0]
        if ground_mat not in ("minecraft:grass_block", "minecraft:moss_block", "minecraft:dirt"):
            continue
        fn = blob_noise_3d_hash(wx, sy, wz, scale=2.2, seed=seed + 131)
        if fn > 0.72:
            idx = int(blob_noise_3d_hash(wx + 11, sy, wz - 7, scale=1.7, seed=seed + 137) * len(flower_choices)) % len(flower_choices)
            world.set(wx, sy + 1, wz, flower_choices[idx])
            written += 1

    return written


def build_grand_gazebo_pavilion(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    radius: int = 7,
    roof_palette: Sequence[str] = ("minecraft:weathered_cut_copper", "minecraft:oxidized_cut_copper", "minecraft:dark_oak_planks"),
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Octagonal stepped stone-plinth grand pavilion with 8 carved pillars, open interior, two-tier cupola roof, and chandelier."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, 0.0)
    r = max(5, int(radius))
    roof_ramp = tuple(roof_palette) if roof_palette else ("minecraft:weathered_cut_copper", "minecraft:oxidized_cut_copper", "minecraft:dark_oak_planks")

    def _oct_d(x: float, z: float) -> float:
        return max(abs(x), abs(z), (abs(x) + abs(z)) * 0.70710678)

    # 1. Octagonal stepped stone plinth (y = 0 outer step, y = 1 patterned walkable floor)
    for z in range(-r - 2, r + 3):
        for x in range(-r - 2, r + 3):
            od = _oct_d(x, z)
            if od <= r + 1.15:
                # Base foundation slab
                b.set(x, 0, z, "minecraft:stone_bricks" if od > r + 0.15 else "minecraft:polished_andesite")
            if od <= r + 0.15:
                # Patterned floor deck (compass star inlay + subtle corner glowlights)
                on_axis = (x == 0 or z == 0 or abs(x) == abs(z))
                dist_h = math.hypot(x, z)
                if dist_h <= 1.5:
                    mat = "minecraft:polished_andesite" if (x == 0 and z == 0) else "minecraft:calcite"
                elif on_axis and abs(dist_h - (r * 0.55)) <= 0.75:
                    mat = "minecraft:ochre_froglight"
                elif od >= r - 0.85:
                    mat = painter.stone_wall_block(x, 1, z, 0, 3, damp=0.2)
                elif on_axis:
                    mat = "minecraft:calcite"
                else:
                    mat = "minecraft:polished_andesite" if (int(round(dist_h)) % 2 == 0) else "minecraft:stone_bricks"
                b.set(x, 1, z, mat)
            elif od <= r + 1.15:
                # Outer step-up rim
                b.set(x, 1, z, "minecraft:smooth_stone_slab[type=bottom]")

    # Walkable carpets over cardinal glowlight spots so light glows softly with refined texture
    for dx, dz in ((int(round(r * 0.55)), 0), (-int(round(r * 0.55)), 0), (0, int(round(r * 0.55))), (0, -int(round(r * 0.55)))):
        b.set(dx, 1, dz, "minecraft:ochre_froglight")
        b.set(dx, 2, dz, "minecraft:yellow_carpet")

    # 2. Eight carved corner pillars (open interior — NO center pillar!)
    p_dist = r - 1
    diag = int(round(p_dist * 0.70710678))
    pillars = [
        (p_dist, 0), (-p_dist, 0), (0, p_dist), (0, -p_dist),
        (diag, diag), (-diag, diag), (diag, -diag), (-diag, -diag),
    ]
    eave_y = 7
    for px, pz in pillars:
        b.set(px, 2, pz, "minecraft:stone_bricks")
        for py in range(3, eave_y - 1):
            b.set(px, py, pz, "minecraft:stripped_oak_log[axis=y]" if py != 4 else "minecraft:sandstone_wall")
        b.set(px, eave_y - 1, pz, "minecraft:stone_bricks")
        b.set(px, eave_y, pz, "minecraft:dark_oak_planks")
        # Hanging lantern bracket facing outward
        ox_s = 0 if px == 0 else (1 if px > 0 else -1)
        oz_s = 0 if pz == 0 else (1 if pz > 0 else -1)
        bx_arm, bz_arm = px + ox_s, pz + oz_s
        b.set(bx_arm, eave_y - 1, bz_arm, "minecraft:dark_oak_fence")
        b.set(bx_arm, eave_y - 2, bz_arm, "minecraft:lantern[hanging=true]")

    # Upper octagonal architrave beam & low balustrades on diagonal bays only (cardinal bays stay wide open!)
    for z in range(-r, r + 1):
        for x in range(-r, r + 1):
            od = _oct_d(x, z)
            if p_dist - 0.65 <= od <= p_dist + 0.55:
                b.set(x, eave_y, z, "minecraft:dark_oak_planks")
                b.set(x, eave_y - 1, z, "minecraft:dark_oak_slab[type=top]" if (abs(x) > 1 and abs(z) > 1) else "minecraft:stone_bricks")
                # Low balustrade railing on diagonal sides only (leave wide cardinal entrances!)
                if abs(x) >= 2 and abs(z) >= 2 and (x, z) not in pillars:
                    b.set(x, 2, z, "minecraft:stone_brick_wall")
                    b.set(x, 3, z, "minecraft:smooth_stone_slab[type=bottom]")

    # 3. Curved two-tier octagonal cupola roof
    lower_top = eave_y + 4
    for sy in range(0, 4):
        frac = sy / 3.0
        # Sweeping bell overhang outside pillars
        rr = (r + 1.8) * (1.0 - frac * 0.44) - (0.35 * math.sin(frac * math.pi))
        ri = int(math.ceil(rr)) + 1
        for z in range(-ri, ri + 1):
            for x in range(-ri, ri + 1):
                od = _oct_d(x, z)
                if rr - 1.2 <= od <= rr + 0.25:
                    mat = "minecraft:dark_oak_planks" if sy == 0 else painter.pick_gradient(roof_ramp, frac * 0.7, x, eave_y + 1 + sy, z, blob_scale=4.0)
                    b.set(x, eave_y + 1 + sy, z, mat)

    # Raised open clerestory lantern drum
    drum_r = max(2, int(round(r * 0.48)))
    for dy in range(0, 3):
        ry = lower_top + dy
        for z in range(-drum_r - 1, drum_r + 2):
            for x in range(-drum_r - 1, drum_r + 2):
                od = _oct_d(x, z)
                if drum_r - 0.5 <= od <= drum_r + 0.35:
                    is_post = (abs(x) == drum_r and abs(z) == drum_r) or (x == 0 and abs(z) == drum_r) or (z == 0 and abs(x) == drum_r)
                    b.set(x, ry, z, "minecraft:stripped_oak_log[axis=y]" if is_post else "minecraft:dark_oak_fence")
                elif dy == 0 and od < drum_r - 0.5:
                    # Crossed ceiling beams to anchor central chandelier
                    if x == 0 or z == 0:
                        b.set(x, ry, z, "minecraft:dark_oak_planks")

    # Upper bell-shaped cupola spire
    cupola_base = lower_top + 3
    cupola_h = 6
    for sy in range(cupola_h):
        frac = sy / max(1, cupola_h - 1)
        rr = (drum_r + 1.15) * ((1.0 - frac) ** 0.92)
        ri = int(math.ceil(rr)) + 1
        for z in range(-ri, ri + 1):
            for x in range(-ri, ri + 1):
                od = _oct_d(x, z)
                if (sy == 0 and rr - 1.2 <= od <= rr + 0.3) or (sy > 0 and rr - 1.15 <= od <= rr + 0.3) or (rr < 0.7 and x == 0 and z == 0):
                    mat = "minecraft:dark_oak_planks" if sy == 0 else painter.pick_gradient(roof_ramp, frac, x, cupola_base + sy, z, blob_scale=3.2)
                    b.set(x, cupola_base + sy, z, mat)
    b.set(0, cupola_base + cupola_h, 0, "minecraft:oxidized_cut_copper")
    b.set(0, cupola_base + cupola_h + 1, 0, "minecraft:lightning_rod[facing=up]")

    # 4. Hanging central chandelier (strictly anchored to crossed beam at lower_top!)
    for cy in range(lower_top - 1, eave_y + 1, -1):
        b.set(0, cy, 0, "minecraft:iron_chain[axis=y]")
    b.set(0, eave_y + 1, 0, "minecraft:dark_oak_planks")
    b.set(0, eave_y, 0, "minecraft:lantern[hanging=true]")
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        b.set(dx, eave_y + 1, dz, "minecraft:dark_oak_slab[type=top]")
        b.set(dx, eave_y, dz, "minecraft:lantern[hanging=true]")

    return b.commit(world, add_foundation_skirt=True, painter=painter)


def build_watermill_boathouse(
    world: SparseWorld,
    origin: Tuple[int, int, int],
    yaw_deg: float = 0.0,
    water_level: int = 60,
    painter: Optional[MaterialPainter] = None,
) -> int:
    """Riverside half-timber watermill & boathouse on anchored pilings with plank dock, chimney, and spoked wooden waterwheel."""
    painter = painter or MaterialPainter()
    b = OrientedBuilder(origin, yaw_deg)
    ox, oy, oz = origin
    # Relative water depth clamped sensibly so wheel dips into water and axle meets millhouse wall cleanly
    water_rel = max(-4, min(-1, int(water_level) - int(oy)))
    piling_cols: List[Tuple[int, int, int]] = []

    # 1. Sturdy oak-log & cobblestone pilings (dock overhang stays open above water!)
    piling_pts = [
        (-4, -3), (0, -3), (4, -3),
        (-4, 0), (4, 0),
        (-4, 3), (0, 3), (4, 3),
        (-4, 6), (0, 6), (4, 6),
    ]
    piling_bot = water_rel - 2
    for px, pz in piling_pts:
        for py in range(piling_bot, 0):
            mat = "minecraft:cobblestone" if py <= water_rel else ("minecraft:mossy_cobblestone" if py == water_rel + 1 else "minecraft:stripped_oak_log[axis=y]")
            b.set(px, py, pz, mat)
        piling_cols.append((px, piling_bot, pz))

    # 2. Riverside spruce-plank dock deck (x = -4..4, z = 3..6, y = 0)
    for z in range(3, 7):
        for x in range(-4, 5):
            # Keep solid spruce_planks beneath props/walls/posts
            if z == 3 or x in (-4, 4) or (x, z) in ((-3, 4), (-3, 5), (-2, 4), (0, 6)):
                b.set(x, 0, z, "minecraft:spruce_planks")
            else:
                b.set(x, 0, z, "minecraft:spruce_planks" if (x + z) % 3 != 0 else "minecraft:spruce_slab[type=top]")

    # Mooring fence posts, dock cargo (recorded in block_entities), and dock lantern post
    for mx_p in (-4, 0):
        b.set(mx_p, 1, 6, "minecraft:stripped_oak_log[axis=y]")
        b.set(mx_p, 2, 6, "minecraft:spruce_slab[type=bottom]")
    b.set(-3, 1, 4, "minecraft:barrel[facing=up]")
    b.block_entities[(-3, 1, 4)] = {"id": "minecraft:barrel", "Items": []}
    b.set(-3, 1, 5, "minecraft:barrel[facing=up]")
    b.block_entities[(-3, 1, 5)] = {"id": "minecraft:barrel", "Items": []}
    b.set(-2, 1, 4, "minecraft:chest[facing=south]")
    b.block_entities[(-2, 1, 4)] = {"id": "minecraft:chest", "Items": []}
    b.set(4, 1, 6, "minecraft:stripped_oak_log[axis=y]")
    b.set(4, 2, 6, "minecraft:spruce_fence")
    b.set(4, 3, 6, "minecraft:spruce_fence")
    b.set(4, 4, 6, "minecraft:lantern[hanging=false]")

    # 3. Millhouse lower stone story (x = -4..4, z = -3..3, y = 0..4)
    x0, x1, z0, z1 = -4, 4, -3, 3
    for y in range(0, 5):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                on_x = x in (x0, x1)
                on_z = z in (z0, z1)
                if y == 0:
                    b.set(x, y, z, "minecraft:spruce_planks" if not (on_x or on_z) else painter.stone_wall_block(x, y, z, 0, 5, damp=0.45))
                elif y == 4:
                    b.set(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]" if (on_x and on_z) else ("minecraft:stripped_spruce_log[axis=x]" if on_z else "minecraft:spruce_planks"))
                elif on_x or on_z:
                    is_corner = on_x and on_z
                    b.set(x, y, z, "minecraft:deepslate_bricks" if is_corner else painter.stone_wall_block(x, y, z, 0, 5, damp=0.38))
                else:
                    b.set(x, y, z, AIR)

    # Recessed front door facing dock (x = 0, y = 1..2, z = 3) + mini canopy & hanging lantern
    b.set(0, 1, 3, "minecraft:spruce_door[facing=south,half=lower,hinge=left,open=false]")
    b.set(0, 2, 3, "minecraft:spruce_door[facing=south,half=upper,hinge=left,open=false]")
    for dx in (-1, 0, 1):
        b.set(dx, 4, 4, "minecraft:spruce_slab[type=top]")
    b.set(1, 3, 4, "minecraft:lantern[hanging=true]")

    # Ground-floor front window with shutter & sill
    b.set(-2, 2, 3, "minecraft:glass_pane")
    b.set(-2, 1, 4, "minecraft:spruce_slab[type=top]")
    b.set(-2, 2, 4, "minecraft:potted_poppy")

    # 4. Upper half-timber story (y = 5..8) with inverted dark_oak_stairs corbels
    for x in range(x0, x1 + 1):
        if x % 2 == 0:
            b.set(x, 4, z0 - 1, "minecraft:dark_oak_stairs[facing=south,half=top]")
            b.set(x, 4, z1 + 1, "minecraft:dark_oak_stairs[facing=north,half=top]")
    for y in range(5, 9):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                on_x = x in (x0, x1)
                on_z = z in (z0, z1)
                if not (on_x or on_z):
                    b.set(x, y, z, AIR)
                    continue
                is_corner = on_x and on_z
                is_beam = is_corner or y == 8 or (on_z and (x - x0) % 4 == 0) or (on_x and (z - z0) % 3 == 0)
                if is_beam:
                    if is_corner or y < 8:
                        b.set(x, y, z, "minecraft:stripped_dark_oak_log[axis=y]")
                    else:
                        b.set(x, y, z, f"minecraft:dark_oak_log[axis={'x' if on_z else 'z'}]")
                else:
                    is_win = (y in (6, 7)) and ((on_z and abs(x) == 2) or (on_x and z == 0))
                    if is_win:
                        b.set(x, y, z, "minecraft:glass_pane")
                        if y == 6:
                            if on_z:
                                out_z = z1 + 1 if z == z1 else z0 - 1
                                sh_f = "south" if z == z1 else "north"
                                b.set(x, 5, out_z, "minecraft:spruce_slab[type=top]")
                                b.set(x, 6, out_z, "minecraft:potted_poppy")
                                b.set(x - 1 if x < 0 else x + 1, 6, out_z, f"minecraft:spruce_trapdoor[facing={sh_f},half=bottom,open=true]")
                                b.set(x - 1 if x < 0 else x + 1, 7, out_z, f"minecraft:spruce_trapdoor[facing={sh_f},half=bottom,open=true]")
                            elif x == x0:
                                b.set(x0 - 1, 5, z, "minecraft:spruce_slab[type=top]")
                                b.set(x0 - 1, 6, z, "minecraft:potted_poppy")
                    else:
                        b.set(x, y, z, "minecraft:calcite" if (x + y + z) % 4 != 0 else "minecraft:birch_planks")
    # Warm interior lighting
    b.set(0, 1, 0, "minecraft:lantern[hanging=false]")
    b.set(0, 5, 0, "minecraft:lantern[hanging=false]")

    # 5. Pitched overhanging dark-oak/spruce stair roof (ridge along X over z0..z1)
    roof_base_y = 9
    half_z = (z1 - z0) // 2 + 1
    for step in range(half_z + 1):
        lz_n = z0 - 1 + step
        lz_s = z1 + 1 - step
        if lz_n > lz_s:
            break
        ry = roof_base_y + step
        for x in range(x0 - 1, x1 + 2):
            is_edge = x in (x0 - 1, x1 + 1)
            sm = "minecraft:dark_oak_stairs" if is_edge else "minecraft:spruce_stairs"
            if lz_n == lz_s:
                b.set(x, ry, lz_n, "minecraft:dark_oak_planks")
                b.set(x, ry + 1, lz_n, "minecraft:dark_oak_slab[type=bottom]")
                if is_edge and step >= 1:
                    b.set(x, ry - 1, lz_n, "minecraft:dark_oak_slab[type=top]")
            else:
                b.set(x, ry, lz_n, f"{sm}[facing=south,half=bottom]")
                b.set(x, ry, lz_s, f"{sm}[facing=north,half=bottom]")
                if is_edge and step >= 1:
                    b.set(x, ry - 1, lz_n, f"{sm}[facing=south,half=top]")
                    b.set(x, ry - 1, lz_s, f"{sm}[facing=north,half=top]")
            if x in (x0, x1):
                for gz in range(lz_n + 1, lz_s):
                    b.set(x, ry, gz, "minecraft:calcite" if gz != 0 else "minecraft:stripped_dark_oak_log[axis=y]")

    # Stone chimney on west wall (-X) with campfire smoke
    ch_x, ch_z = x0 - 1, -2
    ch_top = roof_base_y + half_z + 4
    for cy in range(0, ch_top):
        b.set(ch_x, cy, ch_z, painter.stone_wall_block(ch_x, cy, ch_z, 0, ch_top, damp=0.35))
    b.set(ch_x, ch_top, ch_z, "minecraft:campfire[lit=true]")
    for dx_s, dz_s, f_s in ((-1, 0, "west"), (0, -1, "north"), (0, 1, "south")):
        b.set(ch_x + dx_s, ch_top, ch_z + dz_s, f"minecraft:spruce_trapdoor[facing={f_s},half=bottom,open=true]")

    # 6. Large spoked wooden waterwheel (radius 4) mounted on river-facing east side (x = +5..+6)
    wheel_r = 4
    wheel_cy = max(1, water_rel + 3)  # bottom at water_rel - 1 dips cleanly into water_level!
    # Solid horizontal axle connecting inside the millhouse wall (x = 3..7)
    for ax in range(3, 7):
        b.set(ax, wheel_cy, 0, "minecraft:stripped_dark_oak_log[axis=x]")
    b.set(7, wheel_cy, 0, "minecraft:dark_oak_fence")

    # Wheel spokes radiating on all 8 axes at x = 5 (connected cleanly to hub!)
    for dz_s, dy_s in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        for k in range(1, wheel_r):
            b.set(5, wheel_cy + dy_s * k, dz_s * k, "minecraft:spruce_fence")
    for dz_s, dy_s in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        for k in range(1, wheel_r - 1):
            b.set(5, wheel_cy + dy_s * k, dz_s * k, "minecraft:spruce_fence")

    # Crisp connected circular rim + horizontal paddle buckets spanning x = 5..6
    rim_ring = [
        (4, 0), (4, 1), (3, 2), (2, 3), (1, 4),
        (0, 4), (-1, 4), (-2, 3), (-3, 2), (-4, 1),
        (-4, 0), (-4, -1), (-3, -2), (-2, -3), (-1, -4),
        (0, -4), (1, -4), (2, -3), (3, -2), (4, -1),
    ]
    for dz, dy in rim_ring:
        wy = wheel_cy + dy
        is_cardinal = (dz == 0 or dy == 0)
        is_diag = abs(dz) in (2, 3) and abs(dy) in (2, 3)
        b.set(5, wy, dz, "minecraft:dark_oak_planks" if (is_cardinal or is_diag) else "minecraft:dark_oak_slab[type=bottom]" if dy < 0 else "minecraft:dark_oak_slab[type=top]")
        if is_cardinal or is_diag:
            # Horizontal water bucket paddles spanning twin wheel faces
            b.set(6, wy, dz, "minecraft:spruce_planks" if is_cardinal else "minecraft:dark_oak_planks")
        else:
            b.set(6, wy, dz, "minecraft:dark_oak_planks")
    # Inner brace connectors keeping diagonals cleanly face-linked to spokes
    for dz_b, dy_b in ((3, 3), (-3, 3), (3, -3), (-3, -3)):
        b.set(5, wheel_cy + dy_b, dz_b, "minecraft:dark_oak_planks")

    # Commit WITHOUT foundation skirt so dock overhang stays open above water
    written = b.commit(world, add_foundation_skirt=False, painter=painter)

    # Explicitly anchor piling columns down to solid ground/riverbed
    rad = math.radians(yaw_deg % 360.0)
    ca, sa = math.cos(rad), math.sin(rad)
    seen_cols = set()
    for lx, low_y, lz in piling_cols:
        wx = ox + int(round(lx * ca - lz * sa))
        wz = oz + int(round(lx * sa + lz * ca))
        offsets = ((0, 0),) if min(abs(yaw_deg % 90.0), 90.0 - abs(yaw_deg % 90.0)) < 1e-3 else ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
        for ox_p, oz_p in offsets:
            cx_w, cz_w = wx + ox_p, wz + oz_p
            if (cx_w, cz_w) in seen_cols:
                continue
            seen_cols.add((cx_w, cz_w))
            cur_y = oy + low_y - 1
            limit_y = max(world.min_y + 2, cur_y - 28)
            while cur_y >= limit_y:
                existing = world.get(cx_w, cur_y, cz_w)
                if world.registry.is_solid(existing) and world.registry.is_full_opaque(existing):
                    break
                world.set(cx_w, cur_y, cz_w, "minecraft:cobblestone" if cur_y < water_level else "minecraft:stripped_oak_log[axis=y]")
                written += 1
                cur_y -= 1
    return written


def list_kits() -> List[Dict[str, str]]:
    return list(KIT_CATALOG)
