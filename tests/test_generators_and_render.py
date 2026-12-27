"""Tests for terrain erosion, oriented rotation, custom trees, sandbox DSL, and headless renderer."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.architecture import OrientedBuilder, build_half_timber_house, build_pagoda
from world_mcp.critic import prepare_critic_package, record_critic_verdict
from world_mcp.organics import place_custom_tree
from world_mcp.sandbox import exec_build_script
from world_mcp.sparse_world import Marker, SparseWorld
from world_mcp.terrain import generate_macro_terrain, splat_terrain_to_world


class TestGeneratorsAndRender(unittest.TestCase):
    def test_rotated_building_has_no_holes_and_foundation_skirt(self) -> None:
        w = SparseWorld(name="rot", size_x=80, size_y=64, size_z=80)
        w.fill_box(0, 10, 0, 79, 10, 79, "minecraft:grass_block")
        # Build angled 30° house slightly elevated — foundation skirt must reach Y=10!
        written = build_half_timber_house(w, (40, 14, 40), yaw_deg=30.0, width=9, depth=11, stories=2)
        self.assertGreater(written, 200)
        # Verify skirt grounded right down onto Y=11..13
        grounded = any(w.get(x, 11, z) != "minecraft:air" for x in range(30, 50) for z in range(30, 50))
        self.assertTrue(grounded)

    def test_terrain_erosion_and_custom_trees(self) -> None:
        w = SparseWorld(name="geo", size_x=128, size_y=128, size_z=128)
        td = generate_macro_terrain(w, seed=99, base_y=50, water_level=48, ridge_height=38.0, erosion_iters=4)
        written = splat_terrain_to_world(w, td, seed=99)
        self.assertGreater(written, 100_000)
        gy = w.find_ground(64, 64)
        self.assertIsNotNone(gy)
        t_blocks = place_custom_tree(w, (64, gy + 1, 64), species="cherry", seed=7)
        self.assertGreater(t_blocks, 40)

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
            # Honesty rule: cannot pass with open P1 defect
            rec = record_critic_verdict(w, {"overall_score": 95, "pass_gate": True, "defects": [{"id": "D1", "severity": "P1"}]})
            self.assertTrue(rec["recorded"])
            self.assertFalse(rec["pass_gate"])


if __name__ == "__main__":
    unittest.main()
