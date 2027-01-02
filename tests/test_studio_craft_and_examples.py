"""QA test suite for World-MCP Phase 1 studio craftsmanship upgrades and runnable examples."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from typing import Dict, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.architecture import (
    build_castle_keep,
    build_half_timber_house,
    build_market_stall,
    build_stone_arch_bridge,
    build_watermill_boathouse,
    build_windmill,
    list_kits,
)
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.linter import check_attachments_and_gravity, compute_surface_cohesion
from world_mcp.organics import (
    build_knight_statue,
    build_rock_crag,
    build_waterfall_cascade,
    place_custom_tree,
)
from world_mcp.registry import parse_blockstate
from world_mcp.sparse_world import SparseWorld

TARGET_VERSION = "1.21.11"


def _make_world(name: str, sx: int = 64, sy: int = 80, sz: int = 64, ground_y: int = 20) -> SparseWorld:
    w = SparseWorld(name=name, size_x=sx, size_y=sy, size_z=sz, target_version=TARGET_VERSION)
    w.fill_box(0, ground_y - 3, 0, sx - 1, ground_y - 1, sz - 1, "minecraft:stone")
    w.fill_box(0, ground_y, 0, sx - 1, ground_y, sz - 1, "minecraft:grass_block")
    return w


def _collect_block_counts(world: SparseWorld, bbox: Tuple[int, int, int, int, int, int]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for _, _, _, st in world.iter_region_voxels(bbox):
        nm, _ = parse_blockstate(st)
        counts[nm] = counts.get(nm, 0) + 1
    return counts


class TestStudioCraftUpgrades(unittest.TestCase):
    def test_kit_catalog_has_21_kits_with_watermill(self) -> None:
        kits = list_kits()
        ids = {k["id"] for k in kits}
        self.assertEqual(len(kits), 21, f"Expected 21 kits, got {len(kits)}: {sorted(ids)}")
        self.assertIn("watermill_boathouse", ids)

    def test_watermill_boathouse(self) -> None:
        w = _make_world("watermill", sx=64, sy=80, sz=64, ground_y=58)
        # Carve a calm river channel at water_level=56 along the dock/wheel side (with stone under gravel!)
        w.fill_box(0, 50, 0, 63, 50, 63, "minecraft:stone")
        w.fill_box(0, 51, 0, 63, 51, 63, "minecraft:gravel")
        w.fill_box(0, 52, 0, 63, 56, 63, "minecraft:water[level=0]")
        w.fill_box(0, 57, 0, 63, 58, 28, "minecraft:grass_block")

        written = build_watermill_boathouse(w, origin=(32, 58, 32), yaw_deg=0.0, water_level=56)
        self.assertGreater(written, 200)
        solve_blockstates(w, compact=True)
        bb = (18, 50, 18, 46, 76, 46)
        issues = check_attachments_and_gravity(w, bb)
        self.assertEqual(issues, [], f"watermill_boathouse gravity/attachment issues: {issues}")

        counts = _collect_block_counts(w, bb)
        wheel_wood = sum(counts.get(k, 0) for k in ("spruce_planks", "spruce_stairs", "spruce_slab", "spruce_fence", "dark_oak_planks", "dark_oak_stairs", "dark_oak_slab", "stripped_oak_log"))
        self.assertGreater(wheel_wood, 40, f"Expected substantial wheel/dock timber, got {wheel_wood}")
        # Verify pilings reach down into water/riverbed (below y=56)
        piling_blocks = sum(1 for _, wy, _, st in w.iter_region_voxels((24, 52, 24, 40, 55, 42)) if parse_blockstate(st)[0] in ("cobblestone", "mossy_cobblestone", "stripped_oak_log", "spruce_log"))
        self.assertGreater(piling_blocks, 0, "Expected anchored pilings descending below water_level=56")
        self.assertGreater(len(w.block_entities), 0, "Expected block entities in watermill_boathouse")

        cohesion = compute_surface_cohesion(w, bb, step=1)
        print(f"[QA] watermill_boathouse: relief={cohesion['architectural_relief_ratio']:.4f}, block_entities={len(w.block_entities)}, pilings_submerged={piling_blocks}")
        self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_half_timber_house_dark_oak_and_terracotta(self) -> None:
        for palette, expected_stair in (("dark_oak", "dark_oak_stairs"), ("terracotta", "brick_stairs")):
            with self.subTest(roof_palette=palette):
                w = _make_world(f"house_{palette}", sx=48, sy=64, sz=48, ground_y=20)
                build_half_timber_house(
                    w, origin=(24, 21, 24), yaw_deg=0.0, width=9, depth=11, stories=2, roof_palette=palette
                )
                solve_blockstates(w, compact=True)
                bb = (12, 20, 12, 36, 48, 36)
                issues = check_attachments_and_gravity(w, bb)
                self.assertEqual(issues, [], f"half_timber_house({palette}) issues: {issues}")

                counts = _collect_block_counts(w, bb)
                self.assertGreater(
                    counts.get(expected_stair, 0),
                    0,
                    f"Expected actual '{expected_stair}' for roof_palette='{palette}', got stairs: { {k: v for k, v in counts.items() if 'stair' in k} }",
                )
                cohesion = compute_surface_cohesion(w, bb, step=1)
                print(f"[QA] half_timber_house({palette}): {expected_stair}={counts.get(expected_stair, 0)}, relief={cohesion['architectural_relief_ratio']:.4f}")
                self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_castle_keep(self) -> None:
        w = _make_world("castle_keep", sx=64, sy=80, sz=64, ground_y=20)
        build_castle_keep(w, origin=(32, 21, 32), yaw_deg=0.0, width=21, depth=21, wall_height=16)
        solve_blockstates(w, compact=True)
        bb = (14, 20, 14, 50, 70, 50)
        issues = check_attachments_and_gravity(w, bb)
        self.assertEqual(issues, [], f"castle_keep issues: {issues}")

        counts = _collect_block_counts(w, bb)
        copper_prismarine_stairs = {
            k: v for k, v in counts.items()
            if "stair" in k and ("copper" in k or "prismarine" in k)
        }
        self.assertGreater(
            sum(copper_prismarine_stairs.values()),
            0,
            f"Expected copper/prismarine stairs in castle_keep, found stairs: { {k: v for k, v in counts.items() if 'stair' in k} }",
        )
        cohesion = compute_surface_cohesion(w, bb, step=1)
        print(f"[QA] castle_keep: copper_prismarine_stairs={copper_prismarine_stairs}, relief={cohesion['architectural_relief_ratio']:.4f}")
        self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_windmill_no_spruce_log_zebra_stripes(self) -> None:
        w = _make_world("windmill", sx=48, sy=72, sz=48, ground_y=20)
        build_windmill(w, origin=(24, 21, 24), yaw_deg=0.0)
        solve_blockstates(w, compact=True)
        bb = (10, 20, 10, 38, 60, 38)
        issues = check_attachments_and_gravity(w, bb)
        self.assertEqual(issues, [], f"windmill issues: {issues}")

        counts = _collect_block_counts(w, bb)
        self.assertEqual(counts.get("spruce_log", 0), 0, f"Found unwanted spruce_log blocks in windmill: {counts.get('spruce_log', 0)}")
        cohesion = compute_surface_cohesion(w, bb, step=1)
        print(f"[QA] windmill: spruce_log={counts.get('spruce_log', 0)}, relief={cohesion['architectural_relief_ratio']:.4f}")
        self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_market_stall(self) -> None:
        w = _make_world("market_stall", sx=32, sy=48, sz=32, ground_y=20)
        build_market_stall(w, origin=(16, 21, 16), yaw_deg=0.0, awning_color="red")
        solve_blockstates(w, compact=True)
        bb = (10, 20, 10, 22, 32, 22)
        issues = check_attachments_and_gravity(w, bb)
        self.assertEqual(issues, [], f"market_stall issues: {issues}")

        self.assertGreaterEqual(len(w.block_entities), 2, f"Expected >=2 block entities in market_stall, got {len(w.block_entities)}")
        cohesion = compute_surface_cohesion(w, bb, step=1)
        print(f"[QA] market_stall: block_entities={len(w.block_entities)}, relief={cohesion['architectural_relief_ratio']:.4f}")
        self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_stone_arch_bridge(self) -> None:
        w = _make_world("stone_arch_bridge", sx=64, sy=64, sz=48, ground_y=20)
        # Carve a shallow river beneath the bridge (with solid stone supporting the gravel bed!)
        w.fill_box(20, 13, 0, 44, 13, 47, "minecraft:stone")
        w.fill_box(20, 14, 0, 44, 14, 47, "minecraft:gravel")
        w.fill_box(20, 15, 0, 44, 18, 47, "minecraft:water[level=0]")
        build_stone_arch_bridge(w, start=(16, 20, 24), end=(48, 20, 24), width=7, arch_rise=4, banner_color="red")
        solve_blockstates(w, compact=True)
        bb = (14, 14, 16, 50, 36, 32)
        issues = check_attachments_and_gravity(w, bb)
        self.assertEqual(issues, [], f"stone_arch_bridge issues: {issues}")

        cohesion = compute_surface_cohesion(w, bb, step=1)
        print(f"[QA] stone_arch_bridge: relief={cohesion['architectural_relief_ratio']:.4f}")
        self.assertGreaterEqual(cohesion["architectural_relief_ratio"], 0.05)

    def test_knight_statue_poses(self) -> None:
        for pose in ("sword", "shield"):
            with self.subTest(pose=pose):
                w = _make_world(f"knight_{pose}", sx=64, sy=96, sz=64, ground_y=20)
                build_knight_statue(w, origin=(32, 21, 32), yaw_deg=0.0, scale=1.0, pose=pose)
                solve_blockstates(w, compact=True)
                bb = (16, 20, 16, 48, 84, 48)
                issues = check_attachments_and_gravity(w, bb)
                self.assertEqual(issues, [], f"knight_statue(pose={pose}) issues: {issues}")

                counts = _collect_block_counts(w, bb)
                self.assertGreater(counts.get("red_nether_brick_stairs", 0), 0, f"Missing red_nether_brick_stairs cape in knight_statue(pose={pose})")
                self.assertGreater(counts.get("deepslate_tiles", 0), 0, f"Missing deepslate_tiles T-visor in knight_statue(pose={pose})")
                print(
                    f"[QA] knight_statue(pose={pose}): red_nether_brick_stairs={counts.get('red_nether_brick_stairs', 0)}, "
                    f"deepslate_tiles={counts.get('deepslate_tiles', 0)}"
                )

    def test_rock_crag_and_waterfall_cascade(self) -> None:
        w = _make_world("crag_and_waterfall", sx=64, sy=80, sz=64, ground_y=20)
        build_rock_crag(w, pos=(20, 20, 20), radius=5.0, height=10, seed=7)
        build_waterfall_cascade(w, top_pos=(42, 34, 24), bottom_y=20, dir_xz=(0.0, 1.0), width=3, seed=7)
        solve_blockstates(w, compact=True)

        bb_crag = (8, 17, 8, 32, 42, 32)
        bb_wf = (30, 17, 16, 54, 42, 44)
        self.assertEqual(check_attachments_and_gravity(w, bb_crag), [], "rock_crag attachment/gravity issues")
        self.assertEqual(check_attachments_and_gravity(w, bb_wf), [], "waterfall_cascade attachment/gravity issues")

        wf_counts = _collect_block_counts(w, bb_wf)
        mist_blocks = {k: v for k, v in wf_counts.items() if "stained_glass" in k or k == "cobweb"}
        self.assertGreater(sum(mist_blocks.values()), 0, f"Expected mist glass/cobweb in waterfall_cascade, got: {mist_blocks}")
        print(f"[QA] rock_crag + waterfall_cascade: mist_blocks={mist_blocks}")

    def test_custom_trees_persistent_leaves(self) -> None:
        for species in ("spruce", "pine", "oak", "birch_highland"):
            with self.subTest(species=species):
                w = _make_world(f"tree_{species}", sx=48, sy=72, sz=48, ground_y=20)
                place_custom_tree(w, (24, 21, 24), species=species, scale=1.0, seed=42)
                solve_blockstates(w, compact=True)
                bb = w.active_bbox()
                self.assertIsNotNone(bb)
                issues = check_attachments_and_gravity(w, bb)
                self.assertEqual(issues, [], f"tree({species}) attachment/gravity issues: {issues}")

                leaf_total = 0
                non_persistent = []
                for wx, wy, wz, st in w.iter_region_voxels(bb):
                    nm, props = parse_blockstate(st)
                    if nm.endswith("_leaves"):
                        leaf_total += 1
                        if props.get("persistent") != "true":
                            non_persistent.append((wx, wy, wz, st))
                self.assertGreater(leaf_total, 20, f"Expected leaves on tree '{species}', got {leaf_total}")
                self.assertEqual(non_persistent, [], f"Non-persistent leaves found on {species}: {non_persistent[:5]}")
                print(f"[QA] tree({species}): leaves={leaf_total}, non_persistent=0")

    def test_flat_slab_has_low_relief_ratio(self) -> None:
        w = SparseWorld(name="flat_slab", size_x=48, size_y=32, size_z=48, target_version=TARGET_VERSION)
        w.fill_box(0, 10, 0, 47, 13, 47, "minecraft:stone")
        w.fill_box(0, 14, 0, 47, 14, 47, "minecraft:grass_block")
        cohesion = compute_surface_cohesion(w, (0, 10, 0, 47, 20, 47), step=1)
        print(f"[QA] flat_slab: relief={cohesion['architectural_relief_ratio']:.4f}")
        self.assertLess(cohesion["architectural_relief_ratio"], 0.01)


class TestRunnableExamples(unittest.TestCase):
    def _run_example(self, rel_script: str, expected_outputs: Tuple[str, ...]) -> None:
        script_path = ROOT / rel_script
        self.assertTrue(script_path.exists(), f"Missing example script: {script_path}")
        proc = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(ROOT),
            check=False,
            capture_output=True,
            text=True,
        )
        print(f"\n[QA] Example {rel_script} -> rc={proc.returncode}")
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(f"[STDERR]\n{proc.stderr.strip()}")
        self.assertEqual(proc.returncode, 0, f"{rel_script} failed (rc={proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
        for rel_out in expected_outputs:
            out_p = ROOT / rel_out
            self.assertTrue(out_p.exists(), f"Expected export not found: {out_p}")
            self.assertGreater(out_p.stat().st_size, 0, f"Export file is empty: {out_p}")

    def test_example_01_medieval_cottage_hamlet(self) -> None:
        self._run_example(
            "examples/01_medieval_cottage_hamlet.py",
            ("exports/examples/medieval_hamlet_v2.schem",),
        )

    def test_example_02_floating_sky_sanctuary(self) -> None:
        self._run_example(
            "examples/02_floating_sky_sanctuary.py",
            (
                "exports/examples/sky_sanctuary_v2.schem",
                "exports/examples/sky_sanctuary_v3.schem",
            ),
        )

    def test_example_03_mcp_agent_workflow(self) -> None:
        self._run_example(
            "examples/03_mcp_agent_workflow.py",
            ("exports/examples/mcp_workflow_v2.schem",),
        )


if __name__ == "__main__":
    unittest.main()
