"""Subagent C: Clean Open-Front NPC Pavilion & Lowered Escape-Proof AFK Pit.

Strict coordinate contract (Private Survival SMP Spawn, target_version="26.3"):
- PLAZA_Y = 64 (players stand at Y=65 on the main plaza).
- NPC Area: X=[55..73], Z=[34..45], floor top Y=65 (players stand at Y=66),
  staircase entrance X=[61..67] at Z=46 rising smoothly from Y=64 to Y=65.
- AFK Pit: centered at (38, 68), interior X=[30..46], Z=[60..76], floor Y=60
  (players stand at Y=61), East staircase Z=[66..70], X=[46..50] climbing to Y=64.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from world_mcp.material_painter import MaterialPainter
from world_mcp.sparse_world import Marker, SparseWorld

PLAZA_Y = 64

# NPC Area constants
NPC_X0, NPC_X1 = 54, 74
NPC_Z0, NPC_Z1 = 34, 45
NPC_FLOOR_Y = 65
NPC_FOUNDATION_Y = 60
NPC_RIDGE_Z = 39
NPC_RIDGE_Y = 76
NPC_XS: Tuple[int, ...] = (56, 60, 64, 68, 72)
NPC_Z = 39

# AFK Pit constants
AFK_CX, AFK_CZ = 38, 68
AFK_X0, AFK_X1 = 30, 46
AFK_Z0, AFK_Z1 = 60, 76
AFK_Y = 60
AFK_FOUNDATION_Y = 57


def _wall_block(painter: MaterialPainter, x: int, y: int, z: int, base_y: int, top_y: int, damp: float = 0.28) -> str:
    return painter.stone_wall_block(x, y, z, base_y, top_y, damp=damp)


def build_npc_area(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build a bright, welcoming, open-front timber & stone NPC Pavilion (5 distinct NPC bays)."""
    stone_floor_ramp = [
        "minecraft:tuff_bricks",
        "minecraft:stone_bricks",
        "minecraft:polished_andesite",
        "minecraft:andesite",
    ]
    plank_floor_ramp = [
        "minecraft:oak_planks",
        "minecraft:oak_planks",
        "minecraft:birch_planks",
    ]

    # 1. Ground solid stone foundation down to Y=60 across footprint + staircase base (Z=46)
    for x in range(NPC_X0, NPC_X1 + 1):
        for z in range(NPC_Z0, NPC_Z1 + 1):
            for y in range(NPC_FOUNDATION_Y, NPC_FLOOR_Y):
                world.set(x, y, z, _wall_block(painter, x, y, z, NPC_FOUNDATION_Y, NPC_FLOOR_Y, damp=0.25))

    # Solid support under full-width staircase & entrance cheek plinths at Z=46
    for x in range(NPC_X0, NPC_X1 + 1):
        for y in range(NPC_FOUNDATION_Y, PLAZA_Y + 1):
            world.set(x, y, 46, _wall_block(painter, x, y, 46, NPC_FOUNDATION_Y, PLAZA_Y, damp=0.22))

    # Solid support under back exterior flower planters (Z=33, Y=64)
    planter_ranges: List[Tuple[int, int]] = [(55, 57), (63, 65), (71, 73)]
    for px0, px1 in planter_ranges:
        for x in range(px0, px1 + 1):
            for y in range(NPC_FOUNDATION_Y, PLAZA_Y + 1):
                world.set(x, y, 33, _wall_block(painter, x, y, 33, NPC_FOUNDATION_Y, PLAZA_Y, damp=0.30))

    # 2. Clear interior air & roof volume cleanly before framing
    world.fill_box(NPC_X0, NPC_FLOOR_Y + 1, NPC_Z0 - 1, NPC_X1, NPC_RIDGE_Y + 2, NPC_Z1 + 2, "minecraft:air")

    # 3. Bright warm terrace floor at Y=65 (snag-free, cohesive oak + stone border, NO checkerboards)
    for x in range(NPC_X0, NPC_X1 + 1):
        for z in range(NPC_Z0, NPC_Z1 + 1):
            is_edge = x in (NPC_X0, NPC_X1) or z in (NPC_Z0, NPC_Z1)
            if is_edge:
                st = painter.pick_gradient(
                    ["minecraft:stone_bricks", "minecraft:polished_andesite", "minecraft:smooth_stone"],
                    0.55, x, NPC_FLOOR_Y, z, blob_scale=4.5, jitter=0.35,
                )
            elif z in (35, 44):
                st = "minecraft:stripped_oak_log[axis=x]"
            else:
                st = painter.pick_gradient(plank_floor_ramp, 0.30, x, NPC_FLOOR_Y, z, blob_scale=5.0, jitter=0.45)
            world.set(x, NPC_FLOOR_Y, z, st)

    # Flush stone threshold apron connecting stairs into interaction corridor (X=61..67, Z=44..45)
    for x in range(61, 68):
        world.set(x, NPC_FLOOR_Y, 45, "minecraft:polished_andesite")
        world.set(x, NPC_FLOOR_Y, 44, painter.pick_gradient(stone_floor_ramp, 0.60, x, NPC_FLOOR_Y, 44, blob_scale=4.0))

    # 4. Five unmistakably distinct quartz + terracotta NPC bays at X=(56, 60, 64, 68, 72), Z=39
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
            # Subtle distinct muted terracotta back-accent strip (Z=37)
            world.set(nx + dx, NPC_FLOOR_Y, 37, accent)
            # Crisp bright 3x2 quartz_bricks standing pad (Z=38..39)
            for dz in (-1, 0):
                px, pz = nx + dx, NPC_Z + dz
                if dx == 0 and dz == 0:
                    world.set(px, NPC_FLOOR_Y, pz, "minecraft:chiseled_quartz_block")
                else:
                    world.set(px, NPC_FLOOR_Y, pz, "minecraft:quartz_bricks")
        # Bright front threshold step on Z=40
        world.set(nx, NPC_FLOOR_Y, 40, "minecraft:quartz_bricks")
        # Subtle low rear plinth curb behind each NPC (Z=36)
        world.set(nx - 1, NPC_FLOOR_Y + 1, 36, "minecraft:smooth_stone_slab[type=bottom]")
        world.set(nx, NPC_FLOOR_Y + 1, 36, "minecraft:smooth_stone_slab[type=bottom]")
        world.set(nx + 1, NPC_FLOOR_Y + 1, 36, "minecraft:smooth_stone_slab[type=bottom]")
        # Solid flush sea_lantern right in front of each NPC bay (zero potholes!)
        world.set(nx, NPC_FLOOR_Y, 42, "minecraft:sea_lantern")

    # Neat low bay divider plinths between NPCs at Z=37 (keeps Z=38..45 100% open!)
    for d_i, dx_div in enumerate((58, 62, 66, 70)):
        world.set(dx_div, NPC_FLOOR_Y + 1, 37, "minecraft:stripped_spruce_log[axis=y]")
        top_prop = "minecraft:lantern[hanging=false]" if (d_i % 2 == 0) else "minecraft:potted_oxeye_daisy"
        world.set(dx_div, NPC_FLOOR_Y + 2, 37, top_prop)

    # Flush warm corner lights in far back corners (solid sea_lantern)
    for lx, lz in ((55, 36), (73, 36)):
        world.set(lx, NPC_FLOOR_Y, lz, "minecraft:sea_lantern")

    # 5. Full-width welcoming staircase entrance (X=[55..73] at Z=46) so ALL 5 bays open straight onto plaza!
    for x in range(NPC_X0 + 1, NPC_X1):
        world.set(x, PLAZA_Y, 46, "minecraft:stone_bricks")
        world.set(x, NPC_FLOOR_Y, 46, "minecraft:stone_brick_stairs[facing=north,half=bottom]")
        for y in range(NPC_FLOOR_Y + 1, 70):
            world.set(x, y, 46, "minecraft:air")

    # Neat outer flanking lantern bollards at ends of full-width staircase (X=54, 74, Z=46)
    for bx in (NPC_X0, NPC_X1):
        world.set(bx, NPC_FLOOR_Y, 46, "minecraft:chiseled_stone_bricks")
        world.set(bx, NPC_FLOOR_Y + 1, 46, "minecraft:lantern[hanging=false]")

    # 6. Structural columns (corners: dark_oak_log; bay dividers/entrance posts: stripped_spruce_log)
    corner_xs = (NPC_X0, NPC_X1)
    bay_divider_xs = (58, 62, 66, 70)
    front_post_xs = (60, 68)
    for x in corner_xs:
        world.set(x, NPC_FLOOR_Y, 34, "minecraft:polished_andesite")
        world.set(x, NPC_FLOOR_Y, 44, "minecraft:polished_andesite")
        for y in range(66, 71):
            world.set(x, y, 34, "minecraft:dark_oak_log[axis=y]")
            world.set(x, y, 44, "minecraft:dark_oak_log[axis=y]")
    for x in front_post_xs:
        world.set(x, NPC_FLOOR_Y, 44, "minecraft:polished_andesite")
        for y in range(66, 71):
            world.set(x, y, 44, "minecraft:stripped_spruce_log[axis=y]")

    # 7. Clean framed back wall (Z=34): pilaster dividers at X=58,62,66,70 + glazed windows behind every NPC
    for x in range(NPC_X0 + 1, NPC_X1):
        if x in bay_divider_xs:
            world.set(x, 66, 34, "minecraft:polished_andesite")
            for y in range(67, 70):
                world.set(x, y, 34, "minecraft:stripped_spruce_log[axis=y]")
            continue
        world.set(x, 66, 34, "minecraft:stone_bricks")
        # Framed glass_pane window bays behind each NPC (NO open sky gaps, NO raw cobblestone)
        if x in (56, 60, 64, 68, 72):
            world.set(x, 67, 34, "minecraft:glass_pane")
            world.set(x, 68, 34, "minecraft:glass_pane")
        else:
            world.set(x, 67, 34, "minecraft:spruce_planks")
            world.set(x, 68, 34, "minecraft:spruce_planks")
        world.set(x, 69, 34, "minecraft:stripped_spruce_log[axis=x]")

    # 8. Short side returns (X=54, 74, Z=35..38) + low framed balustrade curb (Z=39..43)
    for sx in (NPC_X0, NPC_X1):
        for z in range(35, 39):
            world.set(sx, 66, z, "minecraft:stone_bricks")
            if z in (36, 37):
                world.set(sx, 67, z, "minecraft:glass_pane")
                world.set(sx, 68, z, "minecraft:glass_pane")
            else:
                world.set(sx, 67, z, "minecraft:spruce_planks")
                world.set(sx, 68, z, "minecraft:spruce_planks")
            world.set(sx, 69, z, "minecraft:stripped_spruce_log[axis=z]")
        for z in range(39, 44):
            world.set(sx, 66, z, "minecraft:stone_brick_wall")
            world.set(sx, 69, z, "minecraft:stripped_spruce_log[axis=z]")

    # Continuous horizontal wall plate beams at Y=70 (including Z=40 beam anchoring all 5 bay lanterns!)
    for x in range(NPC_X0, NPC_X1 + 1):
        world.set(x, 70, 34, "minecraft:stripped_spruce_log[axis=x]")
        world.set(x, 70, 40, "minecraft:stripped_spruce_log[axis=x]")
        world.set(x, 70, 44, "minecraft:stripped_spruce_log[axis=x]")

    # Cross tie-beams connecting front and back at Y=70
    for tx in (NPC_X0, 60, 68, NPC_X1):
        for z in range(34, 45):
            world.set(tx, 70, z, "minecraft:stripped_spruce_log[axis=z]")

    # Ensure front corridor Z=41..44, X=56..72 has full clear air Y=66..69
    world.fill_box(61, 66, 41, 67, 69, 44, "minecraft:air")

    # Ridge beam running east-west at Z=39, Y=75
    for x in range(NPC_X0, NPC_X1 + 1):
        world.set(x, 75, NPC_RIDGE_Z, "minecraft:stripped_spruce_log[axis=x]")

    # 9. Overhanging pitched gable roof (Z=33..45, ridge at Z=39 Y=76, full continuous deepslate fascia trim)
    for z in range(33, 46):
        dz = abs(z - NPC_RIDGE_Z)
        roof_y = NPC_RIDGE_Y - dz
        for x in range(NPC_X0, NPC_X1 + 1):
            is_gable_trim = x in (NPC_X0, NPC_X1)
            is_eave_fascia = z in (33, 45)
            if dz == 0:
                cap = "minecraft:deepslate_tile_slab[type=bottom]" if is_gable_trim or x in (60, 64, 68) else "minecraft:dark_oak_slab[type=bottom]"
                world.set(x, roof_y, z, cap)
            elif z < NPC_RIDGE_Z:
                mat = "minecraft:deepslate_tile_stairs" if (is_gable_trim or is_eave_fascia) else "minecraft:spruce_stairs"
                world.set(x, roof_y, z, f"{mat}[facing=south,half=bottom]")
                if NPC_X0 < x < NPC_X1 and z >= 34:
                    world.set(x, roof_y - 1, z, "minecraft:oak_planks")
            else:
                mat = "minecraft:deepslate_tile_stairs" if (is_gable_trim or is_eave_fascia) else "minecraft:spruce_stairs"
                world.set(x, roof_y, z, f"{mat}[facing=north,half=bottom]")
                if NPC_X0 < x < NPC_X1 and z <= 44:
                    world.set(x, roof_y - 1, z, "minecraft:oak_planks")

    # Central front gable dormer (X=61..67, projecting cleanly at Z=43..45) for crisp architectural silhouette
    for dz_i, z in enumerate((45, 44, 43)):
        pass
    # Gable front wall triangle at Z=44 (X=61..67, Y=71..74) with recessed glazed window
    for x in range(61, 68):
        dist_c = abs(x - 64)
        top_gy = 74 - dist_c
        for y in range(71, top_gy + 1):
            if x == 64 and y in (71, 72):
                world.set(x, y, 44, "minecraft:glass_pane")
            elif x in (63, 65) and y == 71:
                world.set(x, y, 44, "minecraft:glass_pane")
            else:
                world.set(x, y, 44, "minecraft:oak_planks")
    # Dormer side walls closing neatly back into main roof (X=61, 67, Z=41..43)
    for x in (61, 67):
        for z in range(41, 44):
            world.set(x, 71, z, "minecraft:oak_planks")
            world.set(x, 72, z, "minecraft:oak_planks")
    # Dormer pitched roof running north-south from Z=41 to Z=45 (peaking at X=64, Y=75)
    for z in range(41, 46):
        is_trim = z == 45
        for dx in (-3, -2, -1, 0, 1, 2, 3):
            x = 64 + dx
            ry = 75 - abs(dx)
            if dx == 0:
                world.set(x, ry, z, "minecraft:deepslate_tile_slab[type=bottom]" if is_trim else "minecraft:dark_oak_slab[type=bottom]")
            elif dx < 0:
                mat = "minecraft:deepslate_tile_stairs" if is_trim else "minecraft:spruce_stairs"
                world.set(x, ry, z, f"{mat}[facing=east,half=bottom]")
            else:
                mat = "minecraft:deepslate_tile_stairs" if is_trim else "minecraft:spruce_stairs"
                world.set(x, ry, z, f"{mat}[facing=west,half=bottom]")
    # Solid warm oak_planks backing behind dormer gable window (Z=42) so it never shows blank sky
    for x in range(62, 67):
        for y in range(71, 74):
            world.set(x, y, 42, "minecraft:oak_planks")
    # Warm dormer ridge beam backing
    world.set(64, 74, 44, "minecraft:stripped_spruce_log[axis=z]")
    world.set(64, 73, 44, "minecraft:oak_planks")
    world.set(64, 70, 44, "minecraft:stripped_spruce_log[axis=x]")

    # Close gable triangles cleanly at X=54 and X=74 with timber framing + glazed vent window
    for gx in (NPC_X0, NPC_X1):
        for z in range(35, 44):
            dz = abs(z - NPC_RIDGE_Z)
            top_y = NPC_RIDGE_Y - dz - 1
            for y in range(70, top_y + 1):
                if z == NPC_RIDGE_Z and y in (72, 73):
                    world.set(gx, y, z, "minecraft:glass_pane")
                elif z == NPC_RIDGE_Z and y < 75:
                    world.set(gx, y, z, "minecraft:stripped_spruce_log[axis=y]")
                else:
                    world.set(gx, y, z, "minecraft:oak_planks")

    # Upside-down corbel brackets beneath front entrance tie-beam ends (Z=43, Y=69)
    for cx in (NPC_X0, 60, 68, NPC_X1):
        world.set(cx, 69, 43, "minecraft:spruce_stairs[facing=south,half=top]")

    # 10. Abundant warm interior lighting: 5 hanging bay lanterns anchored directly to solid Z=40, Y=70 beam!
    for lx in NPC_XS:
        world.set(lx, 69, 40, "minecraft:lantern[hanging=true]")

    # Central ridge lantern anchored directly beneath (64, 75, 39)
    for cy in (74, 73, 72):
        world.set(64, cy, NPC_RIDGE_Z, "minecraft:iron_chain[axis=y]")
    world.set(64, 71, NPC_RIDGE_Z, "minecraft:lantern[hanging=true]")

    # Ground-supported interior corner lanterns (on solid floor Y=65)
    world.set(55, 66, 35, "minecraft:lantern[hanging=false]")
    world.set(73, 66, 35, "minecraft:lantern[hanging=false]")

    # 11. Exterior flower planters along back wall (Z=33, resting solidly on Y=64)
    flowers = ("minecraft:dandelion", "minecraft:poppy", "minecraft:azure_bluet")
    for idx, (px0, px1) in enumerate(planter_ranges):
        for x in range(px0, px1 + 1):
            world.set(x, 65, 33, "minecraft:moss_block")
            world.set(x, 66, 33, flowers[(x + idx) % len(flowers)])
            world.set(x, 65, 32, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")

    # 12. Register semantic markers & zone (NO actual NPC entities, zero overlapping clearance!)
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

    bbox = [NPC_X0, NPC_FOUNDATION_Y, NPC_Z0, NPC_X1, NPC_RIDGE_Y, 46]
    world.add_zone("NPC_Area", "npc", tuple(bbox), metadata={"usable_interior": "19x10", "npc_count": 5})  # type: ignore[arg-type]

    return {"bbox": bbox, "markers": marker_names}


def build_afk_pit(world: SparseWorld, painter: MaterialPainter) -> Dict[str, object]:
    """Build the lowered, cozy, mob-proof, escape-proof AFK Pit with East staircase entrance."""
    floor_ramp = [
        "minecraft:tuff_bricks",
        "minecraft:stone",
        "minecraft:polished_andesite",
        "minecraft:stone_bricks",
        "minecraft:andesite",
    ]
    wall_x0, wall_x1 = AFK_X0 - 1, AFK_X1 + 1  # 29, 47
    wall_z0, wall_z1 = AFK_Z0 - 1, AFK_Z1 + 1  # 59, 77

    # 1. Seal solid foundation beneath pit & walls (Y=57..59)
    for x in range(wall_x0, wall_x1 + 1):
        for z in range(wall_z0, wall_z1 + 1):
            for y in range(AFK_FOUNDATION_Y, AFK_Y):
                world.set(x, y, z, _wall_block(painter, x, y, z, AFK_FOUNDATION_Y, AFK_Y, damp=0.35))

    # Solid foundation under East staircase & cheek walls (X=46..50, Z=65..71)
    for x in range(46, 51):
        for z in range(65, 72):
            for y in range(AFK_FOUNDATION_Y, AFK_Y + 1):
                world.set(x, y, z, _wall_block(painter, x, y, z, AFK_FOUNDATION_Y, PLAZA_Y, damp=0.25))

    # 2. Clear interior volume above pit floor (Y=61..70)
    world.fill_box(AFK_X0, AFK_Y + 1, AFK_Z0, AFK_X1, 70, AFK_Z1, "minecraft:air")
    world.fill_box(wall_x0, PLAZA_Y + 1, wall_z0, wall_x1, 70, wall_z1, "minecraft:air")

    # 3. Cohesive pit floor at Y=60 (ZERO checkerboards)
    for x in range(AFK_X0, AFK_X1 + 1):
        for z in range(AFK_Z0, AFK_Z1 + 1):
            # Clean polished andesite apron connecting East stairs into pit
            if 43 <= x <= AFK_X1 and 66 <= z <= 70:
                st = painter.pick_gradient(
                    ["minecraft:polished_andesite", "minecraft:stone_bricks"],
                    0.5, x, AFK_Y, z, blob_scale=4.0, jitter=0.35,
                )
            # Warm spruce_planks inlay border ring (inset 2 blocks from walls)
            elif (
                (x in (32, 44) and 62 <= z <= 74 and not (x == 44 and 66 <= z <= 70))
                or (z in (62, 74) and 32 <= x <= 44)
            ):
                st = "minecraft:spruce_planks"
            else:
                st = painter.pick_gradient(floor_ramp, 0.45, x, AFK_Y, z, blob_scale=5.2, jitter=0.65)
            world.set(x, AFK_Y, z, st)

    # 4. Compact central sunken moss-and-water reward pool (3x3 water centered at (38, 68))
    for x in range(AFK_CX - 1, AFK_CX + 2):
        for z in range(AFK_CZ - 1, AFK_CZ + 2):
            if x == AFK_CX or z == AFK_CZ:
                world.set(x, AFK_Y - 1, z, "minecraft:sea_lantern")
            else:
                world.set(x, AFK_Y - 1, z, "minecraft:moss_block")
            world.set(x, AFK_Y, z, "minecraft:water[level=0]")

    # Pool rim at Y=60: moss corners, stone_brick_slab[type=bottom] flanks,
    # full solid polished_andesite cardinal stepping stones (guarantees (38, 60, 66) is solid!)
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

    # 5. Retaining walls around all 4 sides (Y=60..64) with chamfered inner corner piers
    for x in range(wall_x0, wall_x1 + 1):
        for z in (wall_z0, wall_z1):
            for y in range(AFK_Y, PLAZA_Y + 1):
                if y == PLAZA_Y:
                    st = "minecraft:polished_andesite"
                else:
                    st = _wall_block(painter, x, y, z, AFK_Y, PLAZA_Y, damp=0.35)
                world.set(x, y, z, st)

    for z in range(wall_z0, wall_z1 + 1):
        for x in (wall_x0, wall_x1):
            if x == wall_x1 and 66 <= z <= 70:
                continue  # Open East staircase channel
            for y in range(AFK_Y, PLAZA_Y + 1):
                if y == PLAZA_Y:
                    st = "minecraft:polished_andesite"
                else:
                    st = _wall_block(painter, x, y, z, AFK_Y, PLAZA_Y, damp=0.35)
                world.set(x, y, z, st)

    # Chamfered masonry corner piers inside the pit (Y=61..64) with warm corner lanterns at Y=65
    for cx, cz in ((AFK_X0, AFK_Z0), (AFK_X0, AFK_Z1), (AFK_X1, AFK_Z0), (AFK_X1, AFK_Z1)):
        for y in range(AFK_Y + 1, PLAZA_Y + 1):
            st = "minecraft:chiseled_stone_bricks" if y == PLAZA_Y else _wall_block(painter, cx, y, cz, AFK_Y, PLAZA_Y, damp=0.30)
            world.set(cx, y, cz, st)
        world.set(cx, PLAZA_Y + 1, cz, "minecraft:lantern[hanging=false]")

    # 6. Clean perimeter rim at Y=65 (stone_brick_wall, spruce_fence, soft azalea_leaves hedge)
    #    + invisible minecraft:barrier strictly on outer non-stair rim at Y=66
    rim_coords: List[Tuple[int, int]] = []
    for x in range(wall_x0, wall_x1 + 1):
        rim_coords.append((x, wall_z0))
        rim_coords.append((x, wall_z1))
    for z in range(wall_z0 + 1, wall_z1):
        rim_coords.append((wall_x0, z))
        if not (65 <= z <= 71):
            rim_coords.append((wall_x1, z))

    for rx, rz in rim_coords:
        is_corner = rx in (wall_x0, wall_x1) and rz in (wall_z0, wall_z1)
        is_pier = (rx in (wall_x0, wall_x1) and rz in (63, 68, 73)) or (rz in (wall_z0, wall_z1) and rx in (33, 38, 43))
        if is_corner:
            world.set(rx, 65, rz, "minecraft:polished_andesite")
        elif is_pier:
            world.set(rx, 65, rz, "minecraft:stone_brick_wall")
        else:
            world.set(rx, 65, rz, "minecraft:spruce_fence")

        # Escape-proof invisible barrier strictly atop non-entrance rim
        world.set(rx, 66, rz, "minecraft:barrier")

    # 7. Wide 5-block stepped East staircase & flush landing (Z=[66..70], X=[46..50])
    stair_steps = (
        (46, 61),
        (47, 62),
        (48, 63),
        (49, 64),
    )
    for sx, step_y in stair_steps:
        for z in range(66, 71):
            for y in range(AFK_Y, step_y):
                world.set(sx, y, z, "minecraft:stone_bricks")
            world.set(sx, step_y, z, "minecraft:stone_brick_stairs[facing=east,half=bottom]")
            for y in range(step_y + 1, 70):
                world.set(sx, y, z, "minecraft:air")

    # Flush landing at X=50, Y=64 meeting West plaza walkway
    for z in range(66, 71):
        for y in range(AFK_Y, PLAZA_Y):
            world.set(50, y, z, "minecraft:stone_bricks")
        world.set(50, PLAZA_Y, z, painter.pick_gradient(
            ["minecraft:polished_andesite", "minecraft:stone_bricks"],
            0.55, 50, PLAZA_Y, z, blob_scale=4.0,
        ))
        for y in range(PLAZA_Y + 1, 70):
            world.set(50, y, z, "minecraft:air")

    # Staircase retaining cheek walls & plaza-side guide lanterns (Z=65, 71, X=48..50)
    for cz in (65, 71):
        for x in range(48, 51):
            for y in range(AFK_Y, PLAZA_Y + 1):
                st = "minecraft:chiseled_stone_bricks" if (x == 50 and y == PLAZA_Y) else _wall_block(painter, x, y, cz, AFK_Y, PLAZA_Y, damp=0.22)
                world.set(x, y, cz, st)
            if x == 50:
                world.set(x, 65, cz, "minecraft:lantern[hanging=false]")
            else:
                world.set(x, 65, cz, "minecraft:stone_brick_wall")

    # 8. Slim refined timber pergola archway at X=47 (single-tier peaked overhang, zero chunky shoulders!)
    for az in (65, 71):
        world.set(47, 64, az, "minecraft:chiseled_stone_bricks")
        for y in range(65, 69):
            world.set(47, y, az, "minecraft:stripped_spruce_log[axis=y]")
    for z in range(66, 71):
        world.set(47, 68, z, "minecraft:stripped_spruce_log[axis=z]")
    # Light single-tier peaked stair overhang at Y=69
    for z in (65, 66, 67):
        world.set(47, 69, z, "minecraft:spruce_stairs[facing=south,half=bottom]")
    world.set(47, 69, 68, "minecraft:dark_oak_slab[type=bottom]")
    for z in (69, 70, 71):
        world.set(47, 69, z, "minecraft:spruce_stairs[facing=north,half=bottom]")
    # Three warm lanterns anchored directly beneath the solid crossbeam
    for lz in (66, 68, 70):
        world.set(47, 67, lz, "minecraft:lantern[hanging=true]")

    # Subtle lily pad life on opposite corners of the 3x3 water pool
    world.set(37, AFK_Y + 1, 67, "minecraft:lily_pad")
    world.set(39, AFK_Y + 1, 69, "minecraft:lily_pad")

    # 9. Cozy spruce seating benches along North (Z=61), South (Z=75), and West (X=31) walls
    for bz, facing in ((61, "north"), (75, "south")):
        for bx in list(range(33, 37)) + list(range(40, 44)):
            world.set(bx, AFK_Y + 1, bz, f"minecraft:spruce_stairs[facing={facing},half=bottom]")
        for ax, afacing in ((32, "west"), (37, "east"), (39, "west"), (44, "east")):
            world.set(ax, AFK_Y + 1, bz, f"minecraft:spruce_trapdoor[facing={afacing},half=bottom,open=true]")
        world.set(AFK_CX, AFK_Y + 1, bz, "minecraft:chiseled_stone_bricks")
        world.set(AFK_CX, AFK_Y + 2, bz, "minecraft:lantern[hanging=false]")
    # Matching West bench (X=31, split cleanly around central plinth + lantern at (31, 61, 68))
    for bz in (65, 66, 67, 69, 70, 71):
        world.set(31, AFK_Y + 1, bz, "minecraft:spruce_stairs[facing=west,half=bottom]")
    world.set(31, AFK_Y + 1, 64, "minecraft:spruce_trapdoor[facing=north,half=bottom,open=true]")
    world.set(31, AFK_Y + 1, 72, "minecraft:spruce_trapdoor[facing=south,half=bottom,open=true]")
    world.set(31, AFK_Y + 1, AFK_CZ, "minecraft:chiseled_stone_bricks")
    world.set(31, AFK_Y + 2, AFK_CZ, "minecraft:lantern[hanging=false]")

    # 10. Abundant solid flush mob-proof sea_lantern lighting at Y=60 (zero potholes, bright corners!)
    for lx, lz in (
        (33, 63), (43, 63), (33, 73), (43, 73),
        (33, 68), (43, 68), (38, 63), (38, 73),
    ):
        world.set(lx, AFK_Y, lz, "minecraft:sea_lantern")

    # 11. Register AFK marker & zone (reconciled 15x15 inner bounds [31..45]x[61..75], facing South toward pool)
    world.add_marker(
        Marker(
            name="AFK_Pit",
            kind="afk",
            pos=(38, 61, 66),
            anchor_mode="standing_air",
            bounds=(31, 61, 61, 45, 65, 75),
            facing_yaw=0.0,
            metadata={"pit_floor_y": AFK_Y, "pool_center": [AFK_CX, AFK_Y, AFK_CZ]},
        )
    )
    bbox = [29, 57, 59, 50, 70, 77]
    world.add_zone("AFK_Pit", "afk", tuple(bbox), metadata={"interior": "15x15", "floor_y": AFK_Y})  # type: ignore[arg-type]

    return {"bbox": bbox, "marker": "AFK_Pit"}
