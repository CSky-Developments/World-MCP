"""Example 1: Medieval riverside cottage hamlet (96x96x96).

Demonstrates:
  - Flat calm river terrain with sloping sand/gravel banks at water_level=56
  - Upgraded half-timbered cottages (dark_oak & terracotta roofs)
  - Watermill boathouse, market stalls, and stone arch bridge
  - Custom trees (oak, willow, pine) and rock crags
  - Java-parity blockstate solver, strict lint assertion, and FAWE Sponge v2 export
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.architecture import (
    build_half_timber_house,
    build_market_stall,
    build_stone_arch_bridge,
    build_watermill_boathouse,
)
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.codecs import export_sponge_v2, verify_export_roundtrip
from world_mcp.linter import lint_world
from world_mcp.material_painter import MaterialPainter
from world_mcp.organics import build_rock_crag, place_custom_tree
from world_mcp.sparse_world import Marker, SparseWorld

TARGET_VERSION = "1.21.11"
WATER_LEVEL = 56
BANK_Y = 58


def _river_center_x(z: int) -> float:
    return 48.0 + 4.0 * math.sin(z / 18.0)


def _build_river_valley(world: SparseWorld, painter: MaterialPainter) -> None:
    """Fill a clean 96x96 riverside valley with calm water_level=56 river."""
    for z in range(world.size_z):
        cx = _river_center_x(z)
        for x in range(world.size_x):
            dist = abs(x - cx)
            if dist <= 6.2:
                # Riverbed descends smoothly to y=52..53
                bed_y = 52 if dist <= 3.5 else 54
                world.set(x, 50, z, "minecraft:stone")
                for y in range(51, bed_y):
                    world.set(x, y, z, "minecraft:stone")
                bed_mat = painter.pick_gradient(
                    ("minecraft:sand", "minecraft:gravel", "minecraft:clay"),
                    dist / 6.2,
                    x,
                    bed_y,
                    z,
                    blob_scale=4.0,
                )
                world.set(x, bed_y, z, bed_mat)
                for wy in range(bed_y + 1, WATER_LEVEL + 1):
                    world.set(x, wy, z, "minecraft:water[level=0]")
            elif dist <= 8.2:
                # Sandy/mossy riverbank stepping smoothly up to BANK_Y
                world.fill_box(x, 50, z, x, BANK_Y - 2, z, "minecraft:stone")
                world.set(x, BANK_Y - 1, z, "minecraft:dirt")
                bank_mat = "minecraft:sand" if dist <= 7.0 else "minecraft:grass_block"
                world.set(x, BANK_Y, z, bank_mat)
            else:
                world.fill_box(x, 50, z, x, BANK_Y - 3, z, "minecraft:stone")
                world.fill_box(x, BANK_Y - 2, z, x, BANK_Y - 1, z, "minecraft:dirt")
                world.set(x, BANK_Y, z, "minecraft:grass_block")

    # Cobble-and-gravel village lane approaching the bridge
    for x in range(18, 80):
        for z in range(46, 51):
            if abs(x - _river_center_x(z)) <= 7.2:
                continue
            mat = painter.road_surface_block(x, BANK_Y, z, abs(z - 48) / 2.5, wear=0.7)
            world.set(x, BANK_Y, z, mat)


def main() -> None:
    world = SparseWorld(
        name="medieval_cottage_hamlet",
        size_x=96,
        size_y=96,
        size_z=96,
        target_version=TARGET_VERSION,
        default_biome="minecraft:meadow",
    )
    painter = MaterialPainter(world.registry, seed=107)

    world.begin_layer("river_valley")
    _build_river_valley(world, painter)
    world.commit_layer()

    world.begin_layer("hamlet_structures")
    # Arch bridge spanning west bank (x=38) to east bank (x=62)
    build_stone_arch_bridge(
        world,
        start=(38, BANK_Y, 48),
        end=(62, BANK_Y, 48),
        width=7,
        arch_rise=4,
        banner_color="red",
        painter=painter,
    )

    # Two upgraded half-timbered cottages with distinct roof palettes
    build_half_timber_house(
        world,
        origin=(23, BANK_Y + 1, 30),
        yaw_deg=0.0,
        width=9,
        depth=11,
        stories=2,
        roof_palette="dark_oak",
        painter=painter,
    )
    build_half_timber_house(
        world,
        origin=(75, BANK_Y + 1, 64),
        yaw_deg=180.0,
        width=9,
        depth=11,
        stories=2,
        roof_palette="terracotta",
        painter=painter,
    )

    # Riverside watermill boathouse aligned with calm water_level=56
    build_watermill_boathouse(
        world,
        origin=(61, BANK_Y, 27),
        yaw_deg=90.0,
        water_level=WATER_LEVEL,
    )

    # Market stalls along the west-bank plaza
    build_market_stall(world, origin=(26, BANK_Y + 1, 56), yaw_deg=90.0, awning_color="red")
    build_market_stall(world, origin=(26, BANK_Y + 1, 65), yaw_deg=90.0, awning_color="blue")
    world.commit_layer()

    world.begin_layer("foliage_and_crags")
    place_custom_tree(world, (12, BANK_Y + 1, 18), species="oak", scale=1.0, seed=11)
    place_custom_tree(world, (14, BANK_Y + 1, 77), species="pine", scale=1.05, seed=22)
    place_custom_tree(world, (36, BANK_Y + 1, 72), species="willow", scale=0.95, seed=33)
    place_custom_tree(world, (64, BANK_Y + 1, 40), species="willow", scale=0.9, seed=37)
    place_custom_tree(world, (82, BANK_Y + 1, 20), species="pine", scale=1.1, seed=44)
    place_custom_tree(world, (80, BANK_Y + 1, 80), species="oak", scale=0.95, seed=55)

    # Rock crags framing the outer hamlet edges
    build_rock_crag(world, (10, BANK_Y, 44), seed=101)
    build_rock_crag(world, (86, BANK_Y, 48), seed=202)
    world.commit_layer()

    # Validated spawn marker standing cleanly on the west-bank lane
    spawn_y = (world.find_ground(30, 48, ignore_foliage=True) or BANK_Y) + 1
    world.add_marker(
        Marker(name="Main_Spawn", kind="spawn", pos=(30, spawn_y, 48), facing_yaw=-90.0),
        validate=True,
    )

    solver_stats = solve_blockstates(world, compact=True)
    report = lint_world(world)
    print(f"Solver stats: {solver_stats}")
    print(f"Lint status: {report['status']} (score={report['score']})")
    print(f"Cohesion metrics: {report['cohesion_metrics']}")
    if report["issues"]:
        print(f"Issues: {report['issues']}")
    assert report["status"] == "pass", f"Lint failed: {report}"

    out_path = ROOT / "exports" / "examples" / "medieval_hamlet_v2.schem"
    exp = export_sponge_v2(world, out_path, target_version=TARGET_VERSION)
    verify = verify_export_roundtrip(world, out_path, "sponge_v2")
    print(f"Exported Sponge v2: {exp}")
    print(f"Round-trip verify: {verify}")
    assert verify["ok"], f"Round-trip verification failed: {verify}"


if __name__ == "__main__":
    main()
