"""Tests for BlockRegistry, SparseWorld 16³ engine, Java-parity blockstate solver, and SHA-256 codecs."""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.codecs import (
    export_anvil_world,
    export_litematic,
    export_sponge_v3,
    export_vanilla_nbt,
    verify_export_roundtrip,
)
from world_mcp.registry import canonicalize_blockstate, get_registry
from world_mcp.sparse_world import Marker, SparseWorld


class TestRegistrySparseAndCodecs(unittest.TestCase):
    def test_registry_loaded_and_version_validation(self) -> None:
        reg = get_registry()
        self.assertGreater(len(reg), 40)
        ok, _ = reg.validate_blockstate("minecraft:oak_stairs[facing=north,half=bottom]", "26.3")
        self.assertTrue(ok)
        ok_bad, _ = reg.validate_blockstate("minecraft:totally_fake_block", "26.3")
        self.assertFalse(ok_bad)
        # Poplar / cushion require 26.3 (DV 5023)
        if "poplar_planks" in reg:
            ok_old, _ = reg.validate_blockstate("minecraft:poplar_planks", "1.21.4")
            self.assertFalse(ok_old)
        ramp = reg.build_oklab_ramp("minecraft:deepslate", "minecraft:calcite", steps=5)
        self.assertEqual(len(ramp), 5)

    def test_sparse_1024_scale_speed_and_memory(self) -> None:
        w = SparseWorld(name="bench", size_x=1024, size_y=256, size_z=1024)
        t0 = time.perf_counter()
        w.fill_box(0, 60, 0, 1023, 64, 1023, "minecraft:stone")
        dt = time.perf_counter() - t0
        s = w.summary()
        self.assertLess(dt, 5.0)
        self.assertLess(s["estimated_voxel_ram_mb"], 300.0)
        self.assertEqual(s["non_air_blocks"], 1024 * 1024 * 5)

    def test_layer_transactions_undo_redo(self) -> None:
        w = SparseWorld(name="tx", size_x=64, size_y=64, size_z=64)
        w.set(10, 10, 10, "minecraft:stone")
        w.begin_layer("add_pillar")
        w.fill_box(12, 10, 12, 12, 20, 12, "minecraft:oak_planks")
        w.commit_layer()
        self.assertEqual(w.get(12, 15, 12), "minecraft:oak_planks")
        w.undo()
        self.assertEqual(w.get(12, 15, 12), "minecraft:air")
        w.redo()
        self.assertEqual(w.get(12, 15, 12), "minecraft:oak_planks")
        w.begin_layer("bad_edit")
        w.set(10, 10, 10, "minecraft:red_concrete")
        w.rollback_layer()
        self.assertEqual(w.get(10, 10, 10), "minecraft:stone")

    def test_java_parity_stair_and_wall_solver(self) -> None:
        w = SparseWorld(name="solver", size_x=32, size_y=32, size_z=32)
        # Outer corner stair: facing north, front neighbor (z-1) facing east
        w.set(10, 5, 10, "minecraft:oak_stairs[facing=north,half=bottom]")
        w.set(10, 5, 9, "minecraft:oak_stairs[facing=east,half=bottom]")
        # Inner corner stair: facing north, back neighbor (z+1) facing west
        w.set(15, 5, 10, "minecraft:oak_stairs[facing=north,half=bottom]")
        w.set(15, 5, 11, "minecraft:oak_stairs[facing=west,half=bottom]")
        # Straight wall + hanging lantern (air below, ceiling above) + grass under snow
        w.set(5, 5, 5, "minecraft:stone_brick_wall")
        w.set(6, 5, 5, "minecraft:stone_brick_wall")
        w.set(7, 5, 5, "minecraft:stone_brick_wall")
        w.set(8, 7, 5, "minecraft:stone")
        w.set(8, 6, 5, "minecraft:lantern")
        w.set(2, 5, 2, "minecraft:grass_block")
        w.set(2, 6, 2, "minecraft:snow_block")

        solve_blockstates(w, compact=True)
        self.assertIn("shape=outer_right", w.get(10, 5, 10))
        self.assertIn("shape=inner_left", w.get(15, 5, 10))
        wall_st = w.get(6, 5, 5)
        self.assertIn("east=low", wall_st)
        self.assertIn("west=low", wall_st)
        self.assertIn("up=false", wall_st)
        self.assertEqual(w.get(8, 6, 5), canonicalize_blockstate("minecraft:lantern[hanging=true,waterlogged=false]") if "waterlogged" in w.get(8, 6, 5) else "minecraft:lantern[hanging=true]")
        self.assertIn("snowy=true", w.get(2, 5, 2))

    def test_exact_sha256_roundtrip_all_formats(self) -> None:
        w = SparseWorld(name="rt_test", size_x=32, size_y=32, size_z=32, target_version="26.3")
        w.fill_box(2, 4, 2, 18, 4, 18, "minecraft:stone_bricks")
        w.fill_box(4, 5, 4, 10, 8, 4, "minecraft:oak_planks")
        w.set(5, 5, 5, "minecraft:oak_stairs[facing=north,half=bottom]")
        w.set(5, 5, 4, "minecraft:oak_stairs[facing=east,half=bottom]")
        w.set(8, 6, 8, "minecraft:stone_brick_wall")
        w.set(9, 6, 8, "minecraft:stone_brick_wall")
        w.set(12, 5, 12, "minecraft:lantern[hanging=false]")
        # Leave a dead entry before solving
        w.set(14, 5, 14, "minecraft:gold_block")
        w.set(14, 5, 14, "minecraft:air")
        solve_blockstates(w, compact=True)
        w.add_marker(Marker(name="Main_Spawn", kind="spawn", pos=(10, 5, 10)))

        bb = w.active_bbox()
        self.assertIsNotNone(bb)
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            export_sponge_v3(w, tdp / "t.schem", bbox=bb)
            export_litematic(w, tdp / "t.litematic", bbox=bb)
            export_vanilla_nbt(w, tdp / "t.nbt", bbox=bb)
            export_anvil_world(w, tdp / "mca_world", spawn_pos=(10, 5, 10))

            for fmt, p in (
                ("sponge_v3", tdp / "t.schem"),
                ("litematic", tdp / "t.litematic"),
                ("vanilla_nbt", tdp / "t.nbt"),
                ("anvil_mca", tdp / "mca_world"),
            ):
                res = verify_export_roundtrip(w, p, fmt, bbox=bb)
                self.assertTrue(res["ok"], f"{fmt} failed roundtrip: {res}")
                self.assertEqual(res["dead_palette_entries"], 0)
            # Confirm 26.1+ Anvil path exists
            self.assertTrue((tdp / "mca_world" / "dimensions" / "minecraft" / "overworld" / "region").exists())
            self.assertTrue((tdp / "mca_world" / "level.dat").exists())


if __name__ == "__main__":
    unittest.main()
