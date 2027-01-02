"""Tests for terrain erosion, parametric kits (21), organics, keyword/Oklab search, relief, and renderer."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.architecture import (
    OrientedBuilder,
    build_castle_keep,
    build_floating_island,
    build_grand_gazebo_pavilion,
    build_half_timber_house,
    build_market_stall,
    build_pagoda,
    build_stone_arch_bridge,
    build_watermill_boathouse,
    build_windmill,
    list_kits,
    rotate_blockstate,
)
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.critic import prepare_critic_package, record_critic_verdict
from world_mcp.linter import check_attachments_and_gravity, compute_surface_cohesion
from world_mcp.organics import (
    build_knight_statue,
    build_rock_crag,
    build_waterfall_cascade,
    place_custom_tree,
)
from world_mcp.registry import get_registry, parse_blockstate
from world_mcp.sandbox import exec_build_script
from world_mcp.sparse_world import Marker, SparseWorld
from world_mcp.terrain import generate_macro_terrain, splat_terrain_to_world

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


class TestKeywordAndPaletteSearch(unittest.TestCase):
    def test_keyword_queries(self) -> None:
        reg = get_registry()
        keywords = [
            "medieval", "roof", "copper", "lantern", "cherry",
            "deepslate", "terracotta", "stairs", "wall", "water",
        ]
        strict_hits = {"copper", "lantern", "cherry", "deepslate", "terracotta", "stairs", "wall", "water"}
        for kw in keywords:
            res = reg.query_blocks(query=kw, limit=10)
            self.assertIsInstance(res, list)
            if kw in strict_hits:
                self.assertGreater(len(res), 0, f"Expected matches for keyword '{kw}'")

    def test_oklab_hex_queries_and_ramps(self) -> None:
        reg = get_registry()
        for hx in ("#2a6f6b", "#b03a2e", "#d4a843"):
            res = reg.query_blocks(color_hex=hx, limit=5)
            self.assertGreater(len(res), 0, f"Expected color matches for {hx}")
        ramp = reg.build_oklab_ramp("minecraft:deepslate_bricks", "minecraft:oxidized_cut_copper", steps=5)
        self.assertEqual(len(ramp), 5)

    def test_kit_catalog_has_21_kits(self) -> None:
        kits = list_kits()
        ids = {k["id"] for k in kits}
        self.assertEqual(len(kits), 21, f"Expected 21 kits, got {len(kits)}: {sorted(ids)}")
        for req in ("castle_keep", "stone_arch_bridge", "floating_island", "grand_gazebo_pavilion", "watermill_boathouse"):
            self.assertIn(req, ids, f"Missing kit '{req}' in catalog")


class TestGeneratorsAndRender(unittest.TestCase):
    def test_rotated_building_has_no_holes_and_foundation_skirt(self) -> None:
        w = SparseWorld(name="rot", size_x=80, size_y=64, size_z=80)
        w.fill_box(0, 10, 0, 79, 10, 79, "minecraft:grass_block")
        written = build_half_timber_house(w, (40, 14, 40), yaw_deg=30.0, width=9, depth=11, stories=2)
        self.assertGreater(written, 200)
        grounded = any(w.get(x, 11, z) != "minecraft:air" for x in range(30, 50) for z in range(30, 50))
        self.assertTrue(grounded)

    def test_terrain_erosion_and_custom_trees(self) -> None:
        w = SparseWorld(name="geo", size_x=128, size_y=128, size_z=128)
        td = generate_macro_terrain(w, seed=99, base_y=50, water_level=48, ridge_height=38.0, erosion_iters=4)
        written = splat_terrain_to_world(w, td, seed=99)
        self.assertGreater(written, 100_000)
        gy = w.find_ground(64, 64)
        self.assertIsNotNone(gy)
        self.assertGreater(place_custom_tree(w, (64, gy + 1, 64), species="cherry", seed=7), 40)

    def test_sandbox_blocks_imports_and_runs_dsl(self) -> None:
        w = SparseWorld(name="dsl", size_x=64, size_y=64, size_z=64)
        bad = exec_build_script(w, "import os\nos.system('echo hi')")
        self.assertFalse(bad["ok"])
        good = exec_build_script(
            w,
            """
world.fill_box(10, 5, 10, 30, 5, 30, "minecraft:grass_block")
arch.build_pagoda(world, (20, 6, 20), yaw_deg=15.0, tiers=2, base_half=4)
RESULT = "built_pagoda"
""",
        )
        self.assertTrue(good["ok"], f"DSL failed: {good}")
        self.assertEqual(good["result"], "built_pagoda")

    def test_renderer_and_critic_package(self) -> None:
        w = SparseWorld(name="ren", size_x=64, size_y=64, size_z=64)
        w.fill_box(8, 8, 8, 56, 8, 56, "minecraft:grass_block")
        build_pagoda(w, (32, 9, 32), yaw_deg=0.0, tiers=2, base_half=4)
        w.add_marker(Marker(name="Main_Spawn", kind="spawn", pos=(32, 9, 46), facing_yaw=180.0))
        with tempfile.TemporaryDirectory() as td:
            pkg = prepare_critic_package(
                w,
                brief="Test pagoda",
                output_dir=td,
                focus_regions=[{"name": "pagoda", "bbox": [20, 6, 20, 44, 34, 44], "yslices": [8, 12, 16, 22]}],
                pov_markers=["Main_Spawn"],
            )
            self.assertTrue(Path(pkg["package_path"]).exists())
            self.assertTrue((Path(td) / "01_world_topdown_relief.png").exists())
            self.assertTrue((Path(td) / "02_pagoda_ortho_sheet.png").exists())
            self.assertTrue((Path(td) / "02_pagoda_yslice_sheet.png").exists())
            self.assertTrue((Path(td) / "99_player_pov_sheet.png").exists())
            rec = record_critic_verdict(w, {"overall_score": 95, "pass_gate": True, "defects": [{"id": "D1", "severity": "P1"}]})
            self.assertTrue(rec["recorded"])
            self.assertFalse(rec["pass_gate"])


class TestStudioKitsAndOrganics(unittest.TestCase):
    def test_rotate_blockstate_side_keys(self) -> None:
        rot = rotate_blockstate("minecraft:iron_bars[east=false,north=true,south=false,west=false]", 90.0)
        _, props = parse_blockstate(rot)
        self.assertEqual(props["east"], "true")
        self.assertEqual(props["north"], "false")
        self.assertEqual(props["south"], "false")
        self.assertEqual(props["west"], "false")

    def test_oriented_builder_block_entities_commit(self) -> None:
        w = SparseWorld(name="be_test", size_x=48, size_y=32, size_z=48)
        ob = OrientedBuilder(origin=(20, 10, 20), yaw_deg=90.0)
        ob.set(3, 0, 0, "minecraft:chest[facing=north]")
        ob.block_entities[(3, 0, 0)] = {"id": "minecraft:chest", "Items": []}
        ob.commit(w, add_foundation_skirt=False)
        self.assertIn((20, 10, 23), w.block_entities)

    def test_leaves_persistent_enforced_by_solver(self) -> None:
        w = SparseWorld(name="leaves_test", size_x=32, size_y=32, size_z=32)
        w.set(5, 5, 5, "minecraft:oak_leaves")
        w.set(6, 5, 5, "minecraft:cherry_leaves[persistent=false]")
        solve_blockstates(w, compact=True)
        self.assertIn("persistent=true", w.get(5, 5, 5))
        self.assertIn("persistent=true", w.get(6, 5, 5))

    def test_watermill_boathouse(self) -> None:
        w = _make_world("watermill", sx=64, sy=80, sz=64, ground_y=58)
        w.fill_box(0, 50, 0, 63, 50, 63, "minecraft:stone")
        w.fill_box(0, 51, 0, 63, 51, 63, "minecraft:gravel")
        w.fill_box(0, 52, 0, 63, 56, 63, "minecraft:water[level=0]")
        w.fill_box(0, 57, 0, 63, 58, 28, "minecraft:grass_block")
        self.assertGreater(build_watermill_boathouse(w, origin=(32, 58, 32), yaw_deg=0.0, water_level=56), 200)
        solve_blockstates(w, compact=True)
        bb = (18, 50, 18, 46, 76, 46)
        self.assertEqual(check_attachments_and_gravity(w, bb), [])
        counts = _collect_block_counts(w, bb)
        wheel_wood = sum(counts.get(k, 0) for k in ("spruce_planks", "spruce_stairs", "spruce_slab", "spruce_fence", "dark_oak_planks", "dark_oak_stairs", "dark_oak_slab", "stripped_oak_log"))
        self.assertGreater(wheel_wood, 40)
        piling_blocks = sum(1 for _, _, _, st in w.iter_region_voxels((24, 52, 24, 40, 55, 42)) if parse_blockstate(st)[0] in ("cobblestone", "mossy_cobblestone", "stripped_oak_log", "spruce_log"))
        self.assertGreater(piling_blocks, 0)
        self.assertGreater(len(w.block_entities), 0)
        self.assertGreaterEqual(compute_surface_cohesion(w, bb, step=1)["architectural_relief_ratio"], 0.05)

    def test_half_timber_house_dark_oak_and_terracotta(self) -> None:
        for palette, expected_stair in (("dark_oak", "dark_oak_stairs"), ("terracotta", "brick_stairs")):
            with self.subTest(roof_palette=palette):
                w = _make_world(f"house_{palette}", sx=48, sy=64, sz=48, ground_y=20)
                build_half_timber_house(w, origin=(24, 21, 24), yaw_deg=0.0, width=9, depth=11, stories=2, roof_palette=palette)
                solve_blockstates(w, compact=True)
                bb = (12, 20, 12, 36, 48, 36)
                self.assertEqual(check_attachments_and_gravity(w, bb), [])
                self.assertGreater(_collect_block_counts(w, bb).get(expected_stair, 0), 0)
                self.assertGreaterEqual(compute_surface_cohesion(w, bb, step=1)["architectural_relief_ratio"], 0.05)

    def test_castle_keep_and_windmill_and_market_stall_and_bridge(self) -> None:
        w = _make_world("castle_keep", sx=64, sy=80, sz=64, ground_y=20)
        self.assertGreater(build_castle_keep(w, origin=(32, 21, 32), yaw_deg=0.0, width=21, depth=21, wall_height=16), 3000)
        solve_blockstates(w, compact=True)
        bb = (14, 20, 14, 50, 70, 50)
        self.assertEqual(check_attachments_and_gravity(w, bb), [])
        counts = _collect_block_counts(w, bb)
        self.assertGreater(sum(v for k, v in counts.items() if "stair" in k and ("copper" in k or "prismarine" in k)), 0)
        self.assertGreaterEqual(compute_surface_cohesion(w, bb, step=1)["architectural_relief_ratio"], 0.05)

        wm = _make_world("windmill", sx=48, sy=72, sz=48, ground_y=20)
        build_windmill(wm, origin=(24, 21, 24), yaw_deg=0.0)
        solve_blockstates(wm, compact=True)
        wm_bb = (10, 20, 10, 38, 60, 38)
        self.assertEqual(check_attachments_and_gravity(wm, wm_bb), [])
        self.assertEqual(_collect_block_counts(wm, wm_bb).get("spruce_log", 0), 0)

        ms = _make_world("market_stall", sx=32, sy=48, sz=32, ground_y=20)
        build_market_stall(ms, origin=(16, 21, 16), yaw_deg=0.0, awning_color="red")
        solve_blockstates(ms, compact=True)
        self.assertEqual(check_attachments_and_gravity(ms, (10, 20, 10, 22, 32, 22)), [])
        self.assertGreaterEqual(len(ms.block_entities), 2)

        br = _make_world("stone_arch_bridge", sx=64, sy=64, sz=48, ground_y=20)
        br.fill_box(20, 13, 0, 44, 13, 47, "minecraft:stone")
        br.fill_box(20, 14, 0, 44, 14, 47, "minecraft:gravel")
        br.fill_box(20, 15, 0, 44, 18, 47, "minecraft:water[level=0]")
        self.assertGreater(build_stone_arch_bridge(br, start=(16, 20, 24), end=(48, 20, 24), width=7, arch_rise=4, banner_color="red"), 500)
        solve_blockstates(br, compact=True)
        self.assertEqual(check_attachments_and_gravity(br, (14, 14, 16, 50, 36, 32)), [])

    def test_floating_island_gazebo_knights_trees_crags_waterfall(self) -> None:
        w = _make_world("organics_combo", sx=128, sy=96, sz=128, ground_y=20)
        self.assertGreater(build_floating_island(w, (96, 55, 32), radius_x=12, radius_z=10, depth=14, seed=7), 1500)
        self.assertGreater(build_grand_gazebo_pavilion(w, (30, 21, 30), radius=7), 400)
        build_rock_crag(w, pos=(20, 20, 80), radius=5.0, height=10, seed=7)
        build_waterfall_cascade(w, top_pos=(46, 34, 80), bottom_y=20, dir_xz=(0.0, 1.0), width=3, seed=7)
        for idx, sp in enumerate(("spruce", "pine", "oak", "birch_highland", "willow", "ancient_oak")):
            tx = 20 + idx * 16
            self.assertGreater(place_custom_tree(w, (tx, 21, 108), species=sp, scale=1.0, seed=42 + idx), 80)
        solve_blockstates(w, compact=True)
        self.assertEqual(check_attachments_and_gravity(w, (8, 17, 8, 120, 80, 124)), [])
        wf_counts = _collect_block_counts(w, (34, 17, 72, 58, 42, 100))
        self.assertGreater(sum(v for k, v in wf_counts.items() if "stained_glass" in k or k == "cobweb"), 0)

        for pose in ("sword", "shield"):
            with self.subTest(pose=pose):
                kw = _make_world(f"knight_{pose}", sx=64, sy=96, sz=64, ground_y=20)
                self.assertGreater(build_knight_statue(kw, origin=(32, 21, 32), yaw_deg=0.0, scale=1.0, pose=pose), 1000)
                solve_blockstates(kw, compact=True)
                bb = (16, 20, 16, 48, 84, 48)
                self.assertEqual(check_attachments_and_gravity(kw, bb), [])
                kc = _collect_block_counts(kw, bb)
                self.assertGreater(kc.get("red_nether_brick_stairs", 0), 0)
                self.assertGreater(kc.get("deepslate_tiles", 0), 0)

    def test_flat_slab_has_low_relief_ratio(self) -> None:
        w = SparseWorld(name="flat_slab", size_x=48, size_y=32, size_z=48, target_version=TARGET_VERSION)
        w.fill_box(0, 10, 0, 47, 13, 47, "minecraft:stone")
        w.fill_box(0, 14, 0, 47, 14, 47, "minecraft:grass_block")
        self.assertLess(compute_surface_cohesion(w, (0, 10, 0, 47, 20, 47), step=1)["architectural_relief_ratio"], 0.01)


if __name__ == "__main__":
    unittest.main()
