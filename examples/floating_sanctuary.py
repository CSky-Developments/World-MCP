"""Example 2: Floating sky sanctuary (80x96x80).

Demonstrates:
  - Organic floating sky island with spring pond (has_pond=True)
  - Grand octagonal gazebo pavilion crowning the meadow
  - Stepped waterfall cascade spilling directly into the pond
  - ancient_oak and birch_highland custom trees
  - Blockstate solver, strict lint assertion, Sponge v2 & v3 exports, and v3 round-trip verify
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.architecture import build_floating_island, build_grand_gazebo_pavilion
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.codecs import export_sponge_v2, export_sponge_v3, verify_export_roundtrip
from world_mcp.linter import lint_world
from world_mcp.material_painter import MaterialPainter
from world_mcp.organics import build_waterfall_cascade, place_custom_tree
from world_mcp.sparse_world import Marker, SparseWorld

TARGET_VERSION = "1.21.11"


def main() -> None:
    world = SparseWorld(
        name="floating_sky_sanctuary",
        size_x=80,
        size_y=96,
        size_z=80,
        target_version=TARGET_VERSION,
        default_biome="minecraft:meadow",
    )
    painter = MaterialPainter(world.registry, seed=19)

    world.begin_layer("sky_island")
    build_floating_island(
        world,
        origin=(40, 56, 40),
        radius_x=18,
        radius_z=15,
        depth=18,
        seed=19,
        has_pond=True,
        painter=painter,
    )
    world.commit_layer()

    # Build a short stepped waterfall spilling southward into the spring pond (centered near x=43, z=38)
    world.begin_layer("waterfall_and_sanctuary")
    build_waterfall_cascade(
        world,
        top_pos=(43, 62, 31),
        bottom_y=56,
        dir_xz=(0.0, 1.0),
        width=3,
        seed=19,
        painter=painter,
    )

    # Seat grand octagonal gazebo pavilion cleanly on the southwest meadow opposite the pond
    gaz_x, gaz_z = 32, 46
    gaz_gy = world.find_ground(gaz_x, gaz_z, ignore_foliage=True) or 57
    build_grand_gazebo_pavilion(
        world,
        origin=(gaz_x, gaz_gy, gaz_z),
        radius=6,
        painter=painter,
    )
    world.commit_layer()

    world.begin_layer("sanctuary_trees")
    oak_x, oak_z = 27, 34
    oak_gy = world.find_ground(oak_x, oak_z, ignore_foliage=True) or 57
    place_custom_tree(world, (oak_x, oak_gy + 1, oak_z), species="ancient_oak", scale=0.85, seed=71)

    birch_x, birch_z = 52, 45
    birch_gy = world.find_ground(birch_x, birch_z, ignore_foliage=True) or 57
    place_custom_tree(world, (birch_x, birch_gy + 1, birch_z), species="birch_highland", scale=0.95, seed=83)
    world.commit_layer()

    # Place spawn marker cleanly inside the gazebo's open walkable center
    spawn_y = (world.find_ground(gaz_x, gaz_z, ignore_foliage=True) or (gaz_gy + 1)) + 1
    world.add_marker(
        Marker(name="Main_Spawn", kind="spawn", pos=(gaz_x, spawn_y, gaz_z), facing_yaw=-135.0),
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

    out_dir = ROOT / "exports" / "examples"
    v2_path = out_dir / "sky_sanctuary_v2.schem"
    v3_path = out_dir / "sky_sanctuary_v3.schem"

    exp_v2 = export_sponge_v2(world, v2_path, target_version=TARGET_VERSION)
    exp_v3 = export_sponge_v3(world, v3_path)
    verify_v3 = verify_export_roundtrip(world, v3_path, "sponge_v3")
    print(f"Exported Sponge v2: {exp_v2}")
    print(f"Exported Sponge v3: {exp_v3}")
    print(f"Sponge v3 round-trip verify: {verify_v3}")
    assert verify_v3["ok"], f"Sponge v3 round-trip verification failed: {verify_v3}"


if __name__ == "__main__":
    main()
