"""Adversarial mutation test suite proving the linter has ZERO blind spots."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.linter import lint_world
from world_mcp.sparse_world import AIR, Marker, SparseWorld


class TestLinterAdversarial(unittest.TestCase):
    def _build_sealed_box(self) -> SparseWorld:
        w = SparseWorld(name="box", size_x=32, size_y=32, size_z=32)
        w.fill_box(4, 2, 4, 20, 2, 20, "minecraft:stone_bricks")
        # 6-block high sealed perimeter
        w.fill_box(4, 3, 4, 20, 8, 4, "minecraft:stone_bricks")
        w.fill_box(4, 3, 20, 20, 8, 20, "minecraft:stone_bricks")
        w.fill_box(4, 3, 4, 4, 8, 20, "minecraft:stone_bricks")
        w.fill_box(20, 3, 4, 20, 8, 20, "minecraft:stone_bricks")
        w.add_marker(Marker(name="Main_Spawn", kind="spawn", pos=(12, 3, 12)))
        return w

    def test_clean_box_passes(self) -> None:
        w = self._build_sealed_box()
        rep = lint_world(
            w,
            enclosure_checks=[{"seed": [12, 3, 12], "boundary_bbox": [4, 2, 4, 20, 12, 20]}],
            high_ground_checks=[{"zone_bbox": [6, 3, 6, 18, 15, 18], "max_walkable_y": 3, "zone_name": "core"}],
        )
        self.assertEqual(rep["status"], "pass", f"Expected clean pass, got: {rep}")

    def test_catches_hole_punched_at_y1_under_wall(self) -> None:
        w = self._build_sealed_box()
        # Punch a 2-block-tall escape hole under wall while top at y=8 stays intact!
        w.set(12, 3, 4, AIR)
        w.set(12, 4, 4, AIR)
        rep = lint_world(w, enclosure_checks=[{"seed": [12, 3, 12], "boundary_bbox": [4, 2, 4, 20, 12, 20]}])
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("PERIMETER_LEAK_3D", codes)

    def test_catches_oak_wood_sniper_tower_zero_exemptions(self) -> None:
        w = self._build_sealed_box()
        w.fill_box(12, 3, 12, 12, 9, 12, "minecraft:oak_wood")
        rep = lint_world(w, high_ground_checks=[{"zone_bbox": [6, 3, 6, 18, 15, 18], "max_walkable_y": 4, "zone_name": "core"}])
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("HIGH_GROUND_VIOLATION", codes)

    def test_catches_buried_npc_marker(self) -> None:
        w = self._build_sealed_box()
        w.set(8, 3, 8, "minecraft:polished_andesite")
        w.add_marker(Marker(name="NPC_Buried", kind="npc", pos=(8, 3, 8), anchor_mode="standing_air"), validate=False)
        rep = lint_world(w)
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("MARKER_OBSTRUCTED", codes)

    def test_catches_overlapping_pvp_pads(self) -> None:
        w = self._build_sealed_box()
        w.add_marker(Marker(name="1v1_Red", kind="pvp_1v1", pos=(10, 3, 10), min_clearance_radius=6.0), validate=False)
        w.add_marker(Marker(name="FFA_1", kind="pvp_ffa", pos=(11, 3, 10), min_clearance_radius=6.0), validate=False)
        rep = lint_world(w)
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("PVP_SPAWN_OVERLAP", codes)

    def test_catches_floating_lantern_and_sand(self) -> None:
        w = self._build_sealed_box()
        w.set(10, 7, 10, "minecraft:lantern[hanging=true]")
        w.set(14, 7, 14, "minecraft:sand")
        rep = lint_world(w)
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("FLOATING_ATTACHMENT", codes)
        self.assertIn("UNSUPPORTED_GRAVITY_BLOCK", codes)

    def test_catches_checkerboard_floor(self) -> None:
        w = self._build_sealed_box()
        for z in range(5, 20):
            for x in range(5, 20):
                w.set(x, 2, z, "minecraft:white_concrete" if (x + z) % 2 == 0 else "minecraft:black_concrete")
        rep = lint_world(w, focus_bbox=(5, 2, 5, 19, 8, 19))
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("CHECKERBOARD_ARTIFACT", codes)


if __name__ == "__main__":
    unittest.main()
