"""SMP Spawn v2: Open-Front Timber & Stone NPC Hall & Recessed 15x15 AFK Sanctuary.

Follows the exact shared coordinate contract from scripts/smp_spawn_v2/config.py.
Exports:
- build_npc_area(world, painter) -> dict
- build_afk_pit(world, painter) -> dict
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from world_mcp.material_painter import MaterialPainter
from world_mcp.sparse_world import Marker, SparseWorld

from .config import (
    AFK_CX,
    AFK_CZ,
    AFK_FOUNDATION_Y,
    AFK_MARKER_POS,
    AFK_MARKER_YAW,
    AFK_WALL_X0,
    AFK_WALL_X1,
    AFK_WALL_Z0,
    AFK_WALL_Z1,
    AFK_X0,
    AFK_X1,
    AFK_Y,
    AFK_Z0,
    AFK_Z1,
    NPC_FLOOR_Y,
    NPC_FOUNDATION_Y,
    NPC_PILLAR_XS,
    NPC_RIDGE_Y,
    NPC_RIDGE_Z,
    NPC_X0,
    NPC_X1,
    NPC_XS,
    NPC_Z,
    NPC_Z0,
    NPC_Z1,
    PLAZA_Y,
)


def _wall_block(
    painter: MaterialPainter,
    x: int,
    y: int,
    z: int,
    base_y: int,
    top_y: int,
    damp: float = 0.28,
) -> str:
    return painter.stone_wall_block(x, y, z, base_y, top_y, damp=damp)


def build_npc_area(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build an open-front Timber & Stone NPC Hall with 6 slim front pillars & 5 bays."""
    plank_floor_ramp = [
        "minecraft:oak_planks",
        "minecraft:oak_planks",
        "minecraft:birch_planks",
    ]
    stone_border_ramp = [
        "minecraft:stone_bricks",
        "minecraft:polished_andesite",
        "minecraft:smooth_stone",
    ]
    bay_divider_xs: Tuple[int, ...] = (74, 78, 82, 86)

    # 1. Solid foundation down to Y=60 across footprint (Z=48..59) and staircase base (Z=60)
    for x in range(NPC_X0, NPC_X1 + 1):
        for z in range(NPC_Z0, NPC_Z1):
            for y in range(NPC_FOUNDATION_Y, NPC_FLOOR_Y):
                world.set(x, y, z, _wall_block(painter, x, y, z, NPC_FOUNDATION_Y, NPC_FLOOR_Y, damp=0.25))
        for y in range(NPC_FOUNDATION_Y, PLAZA_Y + 1):
            world.set(x, y, NPC_Z1, _wall_block(painter, x, y, NPC_Z1, NPC_FOUNDATION_Y, PLAZA_Y, damp=0.22))

    # Solid support under 3 exterior back flower planters (Z=47)
    planter_ranges: List[Tuple[int, int]] = [(71, 73), (79, 81), (87, 89)]
    for px0, px1 in planter_ranges:
        for x in range(px0, px1 + 1):
            for y in range(NPC_FOUNDATION_Y, PLAZA_Y + 1):
                world.set(x, y, 47, _wall_block(painter, x, y, 47, NPC_FOUNDATION_Y, PLAZA_Y, damp=0.30))

    # 2. Clear interior air & roof envelope cleanly before framing
    world.fill_box(NPC_X0, NPC_FLOOR_Y + 1, NPC_Z0 - 1, NPC_X1, NPC_RIDGE_Y + 2, NPC_Z1 + 1, "minecraft:air")

    # 3. Bright warm oak + birch blended floor at Y=65 with clean stone sill border
    for x in range(NPC_X0, NPC_X1 + 1):
        for z in range(NPC_Z0, NPC_Z1):
            is_edge = x in (NPC_X0, NPC_X1) or z in (NPC_Z0, 59)
            if is_edge:
                st = painter.pick_gradient(
                    stone_border_ramp, 0.55, x, NPC_FLOOR_Y, z, blob_scale=4.5, jitter=0.35
                )
            else:
                st = painter.pick_gradient(
                    plank_floor_ramp, 0.30, x, NPC_FLOOR_Y, z, blob_scale=5.0, jitter=0.45
                )
            world.set(x, NPC_FLOOR_Y, z, st)

    # 4. Five unmistakable individual NPC bays centered at X=(72, 76, 80, 84, 88), Z=53
    bay_accents = (
        "minecraft:cyan_terracotta",
        "minecraft:light_blue_terracotta",
        "minecraft:green_terracotta",
        "minecraft:orange_terracotta",
        "minecraft:purple_terracotta",
    )
    for idx, nx in enumerate(NPC_XS):
        accent = bay_accents[idx % len(bay_accents)]
        for dx in (-1, 0, 1):
            # Distinct muted terracotta accent strip at Z=50
            world.set(nx + dx, NPC_FLOOR_Y, 50, accent)
            # Crisp 3x3 quartz_bricks standing pad (Z=51..53) with chiseled center (nx, 65, 52)
            for pz in (51, 52, 53):
                px = nx + dx
                if dx == 0 and pz == 52:
                    world.set(px, NPC_FLOOR_Y, pz, "minecraft:chiseled_quartz_block")
                else:
                    world.set(px, NPC_FLOOR_Y, pz, "minecraft:quartz_bricks")
            # Subtle low rear plinth curb behind each bay at Z=49
            world.set(nx + dx, NPC_FLOOR_Y + 1, 49, "minecraft:smooth_stone_slab[type=bottom]")

        # Warm flush floor light grate in front of each bay: ochre_froglight under top oak_trapdoor
        world.set(nx, NPC_FLOOR_Y - 1, 56, "minecraft:ochre_froglight")
        world.set(nx, NPC_FLOOR_Y, 56, "minecraft:oak_trapdoor[facing=north,half=top,open=false]")

    # Slim divider plinths between bays at X=(74, 78, 82, 86), Z=51 (Z=52..59 stays completely open!)
    for d_i, dx_div in enumerate(bay_divider_xs):
        world.set(dx_div, NPC_FLOOR_Y, 51, "minecraft:polished_andesite")
        world.set(dx_div, NPC_FLOOR_Y + 1, 51, "minecraft:stripped_spruce_log[axis=y]")
        top_prop = "minecraft:lantern[hanging=false]" if (d_i % 2 == 0) else "minecraft:potted_oxeye_daisy"
        world.set(dx_div, NPC_FLOOR_Y + 2, 51, top_prop)

    # Cozy ground-supported warm corner lanterns in back corners (71, 66, 49) & (89, 66, 49)
    for lx in (NPC_X0 + 1, NPC_X1 - 1):
        world.set(lx, NPC_FLOOR_Y, 49, "minecraft:polished_andesite")
        world.set(lx, NPC_FLOOR_Y + 1, 49, "minecraft:lantern[hanging=false]")

    # 5. Full-width welcoming stone-brick staircase (X=71..89, Z=60) + flanking bollards
    for x in range(NPC_X0 + 1, NPC_X1):
        world.set(x, PLAZA_Y, NPC_Z1, "minecraft:stone_bricks")
        world.set(x, NPC_FLOOR_Y, NPC_Z1, "minecraft:stone_brick_stairs[facing=north,half=bottom]")
        for y in range(NPC_FLOOR_Y + 1, 70):
            world.set(x, y, NPC_Z1, "minecraft:air")

    for bx in (NPC_X0, NPC_X1):
        world.set(bx, PLAZA_Y, NPC_Z1, "minecraft:stone_bricks")
        world.set(bx, NPC_FLOOR_Y, NPC_Z1, "minecraft:chiseled_stone_bricks")
        world.set(bx, NPC_FLOOR_Y + 1, NPC_Z1, "minecraft:lantern[hanging=false]")

    # 6. Structural columns: 6 front columns at Z=59 (dark_oak outer corners, stripped_spruce inner bays)
    for px in NPC_PILLAR_XS:
        world.set(px, NPC_FLOOR_Y, 59, "minecraft:polished_andesite")
        col_mat = "minecraft:dark_oak_log[axis=y]" if px in (NPC_X0, NPC_X1) else "minecraft:stripped_spruce_log[axis=y]"
        for y in range(66, 70):
            world.set(px, y, 59, col_mat)

    # Rear outer corner dark oak posts at Z=48
    for cx in (NPC_X0, NPC_X1):
        world.set(cx, NPC_FLOOR_Y, NPC_Z0, "minecraft:polished_andesite")
        for y in range(66, 70):
            world.set(cx, y, NPC_Z0, "minecraft:dark_oak_log[axis=y]")

    # 7. Back wall (Z=48): stone-brick wainscot, log pilasters, glazed windows & exterior shutters
    for x in range(NPC_X0 + 1, NPC_X1):
        if x in bay_divider_xs:
            world.set(x, 66, NPC_Z0, "minecraft:polished_andesite")
            for y in range(67, 70):
                world.set(x, y, NPC_Z0, "minecraft:stripped_spruce_log[axis=y]")
            continue
        world.set(x, 66, NPC_Z0, "minecraft:stone_bricks")
        if x in NPC_XS:
            world.set(x, 67, NPC_Z0, "minecraft:glass_pane")
            world.set(x, 68, NPC_Z0, "minecraft:glass_pane")
        else:
            world.set(x, 67, NPC_Z0, "minecraft:spruce_planks")
            world.set(x, 68, NPC_Z0, "minecraft:spruce_planks")
            # Cozy exterior shutters flanking each glazed window (hinged on Z=48 north face)
            world.set(x, 67, 47, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
            world.set(x, 68, 47, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
        world.set(x, 69, NPC_Z0, "minecraft:stripped_spruce_log[axis=x]")

    # 8. Side returns (X=70, 90): framed glazed return (Z=49..52) + low open balustrade (Z=53..58)
    for sx in (NPC_X0, NPC_X1):
        for z in range(49, 53):
            world.set(sx, 66, z, "minecraft:stone_bricks")
            if z in (50, 51):
                world.set(sx, 67, z, "minecraft:glass_pane")
                world.set(sx, 68, z, "minecraft:glass_pane")
            else:
                world.set(sx, 67, z, "minecraft:spruce_planks")
                world.set(sx, 68, z, "minecraft:spruce_planks")
            world.set(sx, 69, z, "minecraft:stripped_spruce_log[axis=z]")
        for z in range(53, 59):
            world.set(sx, 66, z, "minecraft:stone_brick_wall")
            world.set(sx, 69, z, "minecraft:stripped_spruce_log[axis=z]")

    # 9. Horizontal wall plates & lantern tie-beam at Y=70 (Z=48, Z=54, Z=59) + cross tie-beams
    for x in range(NPC_X0, NPC_X1 + 1):
        world.set(x, 70, NPC_Z0, "minecraft:stripped_spruce_log[axis=x]")
        world.set(x, 70, NPC_RIDGE_Z, "minecraft:stripped_spruce_log[axis=x]")
        world.set(x, 70, 59, "minecraft:stripped_spruce_log[axis=x]")

    for tx in NPC_PILLAR_XS:
        for z in range(NPC_Z0, 60):
            world.set(tx, 70, z, "minecraft:stripped_spruce_log[axis=z]")

    # Upside-down corbel brackets beneath the 4 interior front pillar junctions
    for cx in bay_divider_xs:
        world.set(cx, 69, 58, "minecraft:spruce_stairs[facing=south,half=top]")

    # Ridge beam running east-west at Z=54, Y=75
    for x in range(NPC_X0, NPC_X1 + 1):
        world.set(x, 75, NPC_RIDGE_Z, "minecraft:stripped_spruce_log[axis=x]")

    # 10. Pitched spruce-stair roof (Z=47..60, ridge Z=54, Y=76) with deepslate_tile fascia trim
    for z in range(47, 61):
        dz = abs(z - NPC_RIDGE_Z)
        roof_y = NPC_RIDGE_Y - dz
        for x in range(NPC_X0, NPC_X1 + 1):
            is_gable_trim = x in (NPC_X0, NPC_X1)
            is_eave_fascia = z in (47, 60)
            if dz == 0:
                cap = (
                    "minecraft:deepslate_tile_slab[type=bottom]"
                    if (is_gable_trim or x in bay_divider_xs)
                    else "minecraft:dark_oak_slab[type=bottom]"
                )
                world.set(x, roof_y, z, cap)
            elif z < NPC_RIDGE_Z:
                mat = "minecraft:deepslate_tile_stairs" if (is_gable_trim or is_eave_fascia) else "minecraft:spruce_stairs"
                world.set(x, roof_y, z, f"{mat}[facing=south,half=bottom]")
                if NPC_X0 < x < NPC_X1 and 49 <= z <= 58:
                    world.set(x, roof_y - 1, z, "minecraft:oak_planks")
            else:
                mat = "minecraft:deepslate_tile_stairs" if (is_gable_trim or is_eave_fascia) else "minecraft:spruce_stairs"
                world.set(x, roof_y, z, f"{mat}[facing=north,half=bottom]")
                if NPC_X0 < x < NPC_X1 and 49 <= z <= 58:
                    world.set(x, roof_y - 1, z, "minecraft:oak_planks")

    # 11. Timber-framed gable end walls at X=70 and X=90 with framed shuttered attic vent windows
    for gx in (NPC_X0, NPC_X1):
        out_dx = -1 if gx == NPC_X0 else 1
        out_facing = "west" if gx == NPC_X0 else "east"
        for z in range(49, 59):
            dz = abs(z - NPC_RIDGE_Z)
            top_y = NPC_RIDGE_Y - dz - 1
            for y in range(71, top_y + 1):
                if z == NPC_RIDGE_Z and y in (72, 73):
                    world.set(gx, y, z, "minecraft:glass_pane")
                elif z == NPC_RIDGE_Z and y == 75:
                    world.set(gx, y, z, "minecraft:stripped_spruce_log[axis=x]")
                elif z == NPC_RIDGE_Z or z in (51, 57):
                    # Vertical timber framing posts breaking up flat plank triangle
                    world.set(gx, y, z, "minecraft:stripped_spruce_log[axis=y]")
                elif y == 71:
                    # Horizontal tie-beam across gable base
                    world.set(gx, y, z, "minecraft:dark_oak_log[axis=z]")
                else:
                    world.set(gx, y, z, "minecraft:oak_planks")
        # Exterior spruce trapdoor shutters flanking attic window
        for sz_sh, sf in ((NPC_RIDGE_Z - 1, "north"), (NPC_RIDGE_Z + 1, "south")):
            world.set(gx + out_dx, 72, sz_sh, f"minecraft:spruce_trapdoor[facing={out_facing},half=bottom,open=true]")
            world.set(gx + out_dx, 73, sz_sh, f"minecraft:spruce_trapdoor[facing={out_facing},half=bottom,open=true]")

    # 12. Symmetrical 2-wide framed central gable dormer (X=78..82, peaking at X=80, Z=55..60)
    #     Solid oak_planks interior attic backing at Z=57 clipped cleanly under dormer roof line
    for x in range(77, 84):
        dist_c = abs(x - 80)
        if dist_c == 3:
            back_top = 72
        else:
            back_top = 74 - dist_c
        for y in range(71, back_top + 1):
            world.set(x, y, 57, "minecraft:oak_planks")

    # Dormer side closure walls (X=78, 82, Z=57..58) meeting main roof cleanly
    for sx in (78, 82):
        for z in (57, 58):
            world.set(sx, 71, z, "minecraft:oak_planks")
            world.set(sx, 72, z, "minecraft:oak_planks")

    # Clear recessed interior shadow cavity behind dormer panes (Z=58, Y=72); Z=57 stays 100% solid oak
    for x in (79, 80, 81):
        world.set(x, 72, 58, "minecraft:air")

    # Dormer front wall at Z=59: symmetrical 2-pane glass window (X=79, 81) + center mullion (X=80)
    for x in range(78, 83):
        dist_c = abs(x - 80)
        top_gy = 74 - dist_c
        for y in range(71, top_gy + 1):
            if x in (78, 82):
                world.set(x, y, 59, "minecraft:stripped_spruce_log[axis=y]")
            elif x in (79, 81) and y in (71, 72):
                world.set(x, y, 59, "minecraft:glass_pane")
            elif x == 80 and y in (71, 72, 73):
                world.set(x, y, 59, "minecraft:stripped_spruce_log[axis=y]")
            elif x == 80 and y == 74:
                world.set(x, y, 59, "minecraft:stripped_spruce_log[axis=z]")
            else:
                world.set(x, y, 59, "minecraft:oak_planks")

    # Dormer pitched roof running Z=55..60 peaking at X=80, Y=75 (deepslate trim on Z=60 front eave)
    for z in range(55, 61):
        is_trim = z == 60
        for dx in (-3, -2, -1, 0, 1, 2, 3):
            x = 80 + dx
            ry = 75 - abs(dx)
            if dx == 0:
                cap = "minecraft:deepslate_tile_slab[type=bottom]" if is_trim else "minecraft:dark_oak_slab[type=bottom]"
                world.set(x, ry, z, cap)
            elif dx < 0:
                mat = "minecraft:deepslate_tile_stairs" if is_trim else "minecraft:spruce_stairs"
                world.set(x, ry, z, f"{mat}[facing=east,half=bottom]")
            else:
                mat = "minecraft:deepslate_tile_stairs" if is_trim else "minecraft:spruce_stairs"
                world.set(x, ry, z, f"{mat}[facing=west,half=bottom]")

    # 13. Warm overhead lighting: 5 bay lanterns anchored directly beneath Z=54, Y=70 tie-beam
    for lx in NPC_XS:
        world.set(lx, 69, NPC_RIDGE_Z, "minecraft:lantern[hanging=true]")

    # Vaulted central ridge lantern anchored directly beneath (80, 75, 54) above the tie-beam
    world.set(80, 74, NPC_RIDGE_Z, "minecraft:iron_chain[axis=y]")
    world.set(80, 73, NPC_RIDGE_Z, "minecraft:iron_chain[axis=y]")
    world.set(80, 72, NPC_RIDGE_Z, "minecraft:lantern[hanging=true]")

    # 14. Three exterior back flower planters at Z=47
    flowers = ("minecraft:dandelion", "minecraft:poppy", "minecraft:azure_bluet")
    for idx, (px0, px1) in enumerate(planter_ranges):
        for x in range(px0, px1 + 1):
            world.set(x, 65, 47, "minecraft:moss_block")
            world.set(x, 66, 47, flowers[(x + idx) % len(flowers)])
            world.set(x, 65, 46, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")

    # 15. Register NPC_1..NPC_5 markers (0 actual entities) & NPC_Area zone
    marker_names: List[str] = []
    for i, nx in enumerate(NPC_XS, start=1):
        name = f"NPC_{i}"
        world.add_marker(
            Marker(
                name=name,
                kind="npc",
                pos=(nx, NPC_FLOOR_Y + 1, NPC_Z),
                anchor_mode="standing_air",
                facing_yaw=0.0,
                min_clearance_radius=1.5,
                metadata={"slot": i, "pad_floor_y": NPC_FLOOR_Y},
            )
        )
        marker_names.append(name)

    bbox = [NPC_X0, NPC_FOUNDATION_Y, NPC_Z0, NPC_X1, NPC_RIDGE_Y, NPC_Z1]
    world.add_zone(
        "NPC_Area",
        "npc",
        tuple(bbox),  # type: ignore[arg-type]
        metadata={"usable_interior": "19x11", "npc_count": 5},
    )

    return {"bbox": bbox, "markers": marker_names}


def build_afk_pit(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build the recessed 15x15 escape-proof AFK Sanctuary centered on the West plaza axis."""
    floor_ramp = [
        "minecraft:tuff_bricks",
        "minecraft:stone",
        "minecraft:polished_andesite",
        "minecraft:stone_bricks",
        "minecraft:andesite",
    ]
    inner_x0, inner_x1 = AFK_X0 + 1, AFK_X1 - 1  # 43..57 (walkable 15)
    inner_z0, inner_z1 = AFK_Z0 + 1, AFK_Z1 - 1  # 73..87 (walkable 15)

    # 1. Seal solid foundation beneath pit & thick retaining walls down to Y=56
    for x in range(AFK_WALL_X0, AFK_WALL_X1 + 1):
        for z in range(AFK_WALL_Z0, AFK_WALL_Z1 + 1):
            for y in range(AFK_FOUNDATION_Y, AFK_Y):
                world.set(x, y, z, _wall_block(painter, x, y, z, AFK_FOUNDATION_Y, AFK_Y, damp=0.35))

    # Solid foundation under wide 5-block East stairs & cheek walls (X=58..62, Z=77..83)
    for x in range(58, 63):
        for z in range(77, 84):
            for y in range(AFK_FOUNDATION_Y, AFK_Y + 1):
                world.set(x, y, z, _wall_block(painter, x, y, z, AFK_FOUNDATION_Y, PLAZA_Y, damp=0.25))

    # 2. Clear interior air & rim envelope cleanly
    world.fill_box(inner_x0, AFK_Y + 1, inner_z0, inner_x1, 70, inner_z1, "minecraft:air")
    world.fill_box(AFK_WALL_X0, PLAZA_Y + 1, AFK_WALL_Z0, AFK_WALL_X1, 70, AFK_WALL_Z1, "minecraft:air")

    # 3. Cohesive 15x15 pit floor at Y=60 (ZERO checkerboards)
    for x in range(inner_x0, inner_x1 + 1):
        for z in range(inner_z0, inner_z1 + 1):
            if 54 <= x <= inner_x1 and 78 <= z <= 82:
                st = painter.pick_gradient(
                    ["minecraft:polished_andesite", "minecraft:stone_bricks"],
                    0.50, x, AFK_Y, z, blob_scale=4.0, jitter=0.35,
                )
            elif (
                (x in (45, 55) and 75 <= z <= 85 and not (x == 55 and 78 <= z <= 82))
                or (z in (75, 85) and 45 <= x <= 55)
            ):
                st = "minecraft:spruce_planks"
            else:
                st = painter.pick_gradient(floor_ramp, 0.45, x, AFK_Y, z, blob_scale=5.2, jitter=0.65)
            world.set(x, AFK_Y, z, st)

    # 4. Central 3x3 glowing moss-and-water garden pool at (50, 60, 80)
    for x in range(AFK_CX - 1, AFK_CX + 2):
        for z in range(AFK_CZ - 1, AFK_CZ + 2):
            if x == AFK_CX or z == AFK_CZ:
                world.set(x, AFK_Y - 1, z, "minecraft:sea_lantern")
            else:
                world.set(x, AFK_Y - 1, z, "minecraft:moss_block")
            world.set(x, AFK_Y, z, "minecraft:water[level=0]")

    # Pool rim at Y=60: moss corners, solid polished_andesite cardinals, stone_brick_slab flanks
    for rx in range(AFK_CX - 2, AFK_CX + 3):
        for rz in range(AFK_CZ - 2, AFK_CZ + 3):
            if abs(rx - AFK_CX) <= 1 and abs(rz - AFK_CZ) <= 1:
                continue
            if abs(rx - AFK_CX) == 2 and abs(rz - AFK_CZ) == 2:
                world.set(rx, AFK_Y, rz, "minecraft:moss_block")
            elif rx == AFK_CX or rz == AFK_CZ:
                world.set(rx, AFK_Y, rz, "minecraft:polished_andesite")
            else:
                world.set(rx, AFK_Y, rz, "minecraft:stone_brick_slab[type=bottom]")

    # Floating lily pads on water corners
    world.set(49, AFK_Y + 1, 79, "minecraft:lily_pad")
    world.set(51, AFK_Y + 1, 81, "minecraft:lily_pad")

    # 5. Thick textured retaining walls (Y=60..64) across rings (41..42, 58..59, 71..72, 88..89)
    for x in range(AFK_WALL_X0, AFK_WALL_X1 + 1):
        for z in range(AFK_WALL_Z0, AFK_WALL_Z1 + 1):
            is_wall_ring = (
                x in (AFK_WALL_X0, AFK_X0, AFK_X1, AFK_WALL_X1)
                or z in (AFK_WALL_Z0, AFK_Z0, AFK_Z1, AFK_WALL_Z1)
            )
            if not is_wall_ring:
                continue
            # Leave wide 5-block East staircase channel open (Z=78..82 on X=58..59)
            if x in (AFK_X1, AFK_WALL_X1) and 78 <= z <= 82:
                continue
            for y in range(AFK_Y, PLAZA_Y + 1):
                st = "minecraft:polished_andesite" if y == PLAZA_Y else _wall_block(
                    painter, x, y, z, AFK_Y, PLAZA_Y, damp=0.35
                )
                world.set(x, y, z, st)

    # Vertical stripped-spruce pilasters & warm spruce dado molding breaking up AFK interior walls
    # (Skip inner_x0=42 vs inner_x1=58 so benches along inner_x0/z0/z1 remain untouched!)
    for px in (45, 50, 55):
        for wz in (AFK_Z0, AFK_Z1):
            for y in range(AFK_Y + 1, PLAZA_Y + 1):
                world.set(px, y, wz, "minecraft:stripped_spruce_log[axis=y]")
    for pz in (75, 80, 85):
        for y in range(AFK_Y + 1, PLAZA_Y + 1):
            world.set(AFK_X0, y, pz, "minecraft:stripped_spruce_log[axis=y]")
    for pz in (75, 85):
        for y in range(AFK_Y + 1, PLAZA_Y + 1):
            world.set(AFK_X1, y, pz, "minecraft:stripped_spruce_log[axis=y]")
    # Horizontal spruce dado/trim molding band along interior walls at Y=63
    for x in range(inner_x0, inner_x1 + 1):
        if x not in (45, 50, 55):
            world.set(x, 63, AFK_Z0, "minecraft:spruce_planks")
            world.set(x, 63, AFK_Z1, "minecraft:spruce_planks")
    for z in range(inner_z0, inner_z1 + 1):
        if z not in (75, 80, 85):
            world.set(AFK_X0, 63, z, "minecraft:spruce_planks")
        if z not in (75, 78, 79, 80, 81, 82, 85):
            world.set(AFK_X1, 63, z, "minecraft:spruce_planks")

    # Chamfered inner corner piers at (43,73), (43,87), (57,73), (57,87) with warm lanterns at Y=65
    for cx, cz in ((inner_x0, inner_z0), (inner_x0, inner_z1), (inner_x1, inner_z0), (inner_x1, inner_z1)):
        for y in range(AFK_Y + 1, PLAZA_Y + 1):
            st = "minecraft:chiseled_stone_bricks" if y == PLAZA_Y else _wall_block(
                painter, cx, y, cz, AFK_Y, PLAZA_Y, damp=0.30
            )
            world.set(cx, y, cz, st)
        world.set(cx, PLAZA_Y + 1, cz, "minecraft:lantern[hanging=false]")

    # 6. Continuous escape-proof perimeter rim at Y=65 (zero climbable corner leaves) + barrier at Y=66
    rim_coords: List[Tuple[int, int]] = []
    for x in range(AFK_WALL_X0, AFK_WALL_X1 + 1):
        rim_coords.append((x, AFK_WALL_Z0))
        rim_coords.append((x, AFK_WALL_Z1))
    for z in range(AFK_WALL_Z0 + 1, AFK_WALL_Z1):
        rim_coords.append((AFK_WALL_X0, z))
        if not (77 <= z <= 83):
            rim_coords.append((AFK_WALL_X1, z))

    for rx, rz in rim_coords:
        is_corner = rx in (AFK_WALL_X0, AFK_WALL_X1) and rz in (AFK_WALL_Z0, AFK_WALL_Z1)
        is_pier = (
            (rx in (AFK_WALL_X0, AFK_WALL_X1) and rz in (75, 80, 85))
            or (rz in (AFK_WALL_Z0, AFK_WALL_Z1) and rx in (45, 50, 55))
        )
        if is_corner:
            world.set(rx, 65, rz, "minecraft:polished_andesite")
        elif is_pier:
            world.set(rx, 65, rz, "minecraft:stone_brick_wall")
        else:
            world.set(rx, 65, rz, "minecraft:spruce_fence")
        world.set(rx, 66, rz, "minecraft:barrier")

    # 7. Wide 5-block East stairs (X=58..62, Z=78..82) rising cleanly to Y=64 flush landing at X=62
    stair_steps: Tuple[Tuple[int, int], ...] = (
        (58, 61),
        (59, 62),
        (60, 63),
        (61, 64),
    )
    for sx, step_y in stair_steps:
        for z in range(78, 83):
            for y in range(AFK_Y, step_y):
                world.set(sx, y, z, "minecraft:stone_bricks")
            world.set(sx, step_y, z, "minecraft:stone_brick_stairs[facing=east,half=bottom]")
            for y in range(step_y + 1, 70):
                world.set(sx, y, z, "minecraft:air")

    # Flush plaza-level landing at X=62, Y=64
    for z in range(78, 83):
        for y in range(AFK_Y, PLAZA_Y):
            world.set(62, y, z, "minecraft:stone_bricks")
        world.set(
            62, PLAZA_Y, z,
            painter.pick_gradient(
                ["minecraft:polished_andesite", "minecraft:stone_bricks"],
                0.55, 62, PLAZA_Y, z, blob_scale=4.0,
            ),
        )
        for y in range(PLAZA_Y + 1, 70):
            world.set(62, y, z, "minecraft:air")

    # Staircase retaining cheek walls & plaza-side lantern bollards (Z=77, 83, X=60..62)
    for cz in (77, 83):
        for x in range(60, 63):
            for y in range(AFK_Y, PLAZA_Y + 1):
                st = (
                    "minecraft:chiseled_stone_bricks"
                    if (x == 62 and y == PLAZA_Y)
                    else _wall_block(painter, x, y, cz, AFK_Y, PLAZA_Y, damp=0.22)
                )
                world.set(x, y, cz, st)
            if x == 62:
                world.set(x, 65, cz, "minecraft:lantern[hanging=false]")
            else:
                world.set(x, 65, cz, "minecraft:stone_brick_wall")

    # 8. Smooth, airy spruce pergola archway at X=59 (clean flat slab overhang, zero crenellations!)
    for az in (77, 83):
        world.set(59, PLAZA_Y, az, "minecraft:chiseled_stone_bricks")
        for y in range(65, 69):
            world.set(59, y, az, "minecraft:stripped_spruce_log[axis=y]")
    for z in range(77, 84):
        world.set(59, 68, z, "minecraft:stripped_spruce_log[axis=z]")
    for z in range(77, 84):
        world.set(59, 69, z, "minecraft:spruce_slab[type=bottom]")
    world.set(59, 69, 80, "minecraft:dark_oak_slab[type=bottom]")
    # 3 warm hanging lanterns anchored directly beneath the solid Y=68 crossbeam
    for lz in (78, 80, 82):
        world.set(59, 67, lz, "minecraft:lantern[hanging=true]")

    # 9. Cozy spruce seating wrapping ALL 3 walls: North (Z=73), South (Z=87), West (X=43)
    for bz, facing in ((inner_z0, "north"), (inner_z1, "south")):
        for bx in list(range(45, 49)) + list(range(52, 56)):
            world.set(bx, AFK_Y + 1, bz, f"minecraft:spruce_stairs[facing={facing},half=bottom]")
        for ax, afacing in ((44, "west"), (49, "east"), (51, "west"), (56, "east")):
            world.set(ax, AFK_Y + 1, bz, f"minecraft:spruce_trapdoor[facing={afacing},half=bottom,open=true]")
        world.set(AFK_CX, AFK_Y + 1, bz, "minecraft:chiseled_stone_bricks")
        world.set(AFK_CX, AFK_Y + 2, bz, "minecraft:lantern[hanging=false]")

    for bz in (77, 78, 79, 81, 82, 83):
        world.set(inner_x0, AFK_Y + 1, bz, "minecraft:spruce_stairs[facing=west,half=bottom]")
    world.set(inner_x0, AFK_Y + 1, 76, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
    world.set(inner_x0, AFK_Y + 1, 84, "minecraft:spruce_trapdoor[facing=south,half=bottom,open=true]")
    world.set(inner_x0, AFK_Y + 1, AFK_CZ, "minecraft:chiseled_stone_bricks")
    world.set(inner_x0, AFK_Y + 2, AFK_CZ, "minecraft:lantern[hanging=false]")

    # 10. Eight warm flush ochre_froglight floor grates under top oak_trapdoor at Y=60
    for lx, lz in (
        (45, 75), (55, 75), (45, 85), (55, 85),
        (45, 80), (55, 80), (50, 75), (50, 85),
    ):
        world.set(lx, AFK_Y - 1, lz, "minecraft:ochre_froglight")
        world.set(lx, AFK_Y, lz, "minecraft:oak_trapdoor[facing=north,half=top,open=false]")

    # 11. Register AFK_Pit marker & zone (walkable 15x15 bounds 43..57 x 73..87, facing West)
    world.add_marker(
        Marker(
            name="AFK_Pit",
            kind="afk",
            pos=AFK_MARKER_POS,
            anchor_mode="standing_air",
            bounds=(inner_x0, AFK_Y + 1, inner_z0, inner_x1, 65, inner_z1),
            facing_yaw=AFK_MARKER_YAW,
            metadata={"pit_floor_y": AFK_Y, "pool_center": [AFK_CX, AFK_Y, AFK_CZ], "entrance_pos": [62, 65, 80]},
        )
    )
    bbox = [AFK_WALL_X0, AFK_FOUNDATION_Y, AFK_WALL_Z0, 62, 70, AFK_WALL_Z1]
    world.add_zone(
        "AFK_Pit",
        "afk",
        tuple(bbox),  # type: ignore[arg-type]
        metadata={"interior": "15x15", "floor_y": AFK_Y},
    )

    return {"bbox": bbox, "marker": "AFK_Pit"}
