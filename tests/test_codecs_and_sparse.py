"""Tests for BlockRegistry, SparseWorld 16³ engine, solver, version downgrades, import, and SHA-256 codecs."""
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
    export_sponge_v2,
    export_sponge_v3,
    export_vanilla_nbt,
    import_schematic,
    load_sponge_v2,
    verify_export_roundtrip,
)
from world_mcp.registry import canonicalize_blockstate, downgrade_blockstate_for_version, get_registry
from world_mcp.sparse_world import Marker, SparseWorld


class TestRegistrySparseAndCodecs(unittest.TestCase):
    def test_registry_loaded_and_version_validation(self) -> None:
        reg = get_registry()
        self.assertGreater(len(reg), 40)
        ok, _ = reg.validate_blockstate("minecraft:oak_stairs[facing=north,half=bottom]", "26.3")
        self.assertTrue(ok)
        ok_bad, _ = reg.validate_blockstate("minecraft:totally_fake_block", "26.3")
        self.assertFalse(ok_bad)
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
        w.set(10, 5, 10, "minecraft:oak_stairs[facing=north,half=bottom]")
        w.set(10, 5, 9, "minecraft:oak_stairs[facing=east,half=bottom]")
        w.set(15, 5, 10, "minecraft:oak_stairs[facing=north,half=bottom]")
        w.set(15, 5, 11, "minecraft:oak_stairs[facing=west,half=bottom]")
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
        expected_lantern = (
            canonicalize_blockstate("minecraft:lantern[hanging=true,waterlogged=false]")
            if "waterlogged" in w.get(8, 6, 5)
            else "minecraft:lantern[hanging=true]"
        )
        self.assertEqual(w.get(8, 6, 5), expected_lantern)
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
        w.set(14, 5, 14, "minecraft:gold_block")
        w.set(14, 5, 14, "minecraft:air")
        solve_blockstates(w, compact=True)
        w.add_marker(Marker(name="Main_Spawn", kind="spawn", pos=(10, 5, 10)))

        bb = w.active_bbox()
        self.assertIsNotNone(bb)
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            export_sponge_v3(w, tdp / "t.schem", bbox=bb)
            export_sponge_v2(w, tdp / "t_v2.schem", bbox=bb)
            export_litematic(w, tdp / "t.litematic", bbox=bb)
            export_vanilla_nbt(w, tdp / "t.nbt", bbox=bb)
            export_anvil_world(w, tdp / "mca_world", spawn_pos=(10, 5, 10))

            for fmt, p in (
                ("sponge_v3", tdp / "t.schem"),
                ("sponge_v2", tdp / "t_v2.schem"),
                ("litematic", tdp / "t.litematic"),
                ("vanilla_nbt", tdp / "t.nbt"),
                ("anvil_mca", tdp / "mca_world"),
            ):
                res = verify_export_roundtrip(w, p, fmt, bbox=bb)
                self.assertTrue(res["ok"], f"{fmt} failed roundtrip: {res}")
                self.assertEqual(res["dead_palette_entries"], 0)
            self.assertTrue((tdp / "mca_world" / "dimensions" / "minecraft" / "overworld" / "region").exists())
            self.assertTrue((tdp / "mca_world" / "level.dat").exists())

    def test_downgrade_blockstate_for_version(self) -> None:
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:iron_chain[axis=y]", "1.21.4"),
            "minecraft:chain[axis=y]",
        )
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:copper_lantern[hanging=true]", "1.21.8"),
            "minecraft:lantern[hanging=true]",
        )
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:copper_bars[east=true]", "1.21.10"),
            "minecraft:iron_bars[east=true]",
        )
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:poplar_planks", "1.21.11"),
            "minecraft:birch_planks",
        )
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:iron_chain[axis=y]", "1.21.11"),
            "minecraft:iron_chain[axis=y]",
        )

    def test_sponge_v2_deduplicated_downgrade(self) -> None:
        w = SparseWorld(name="v2_rt", size_x=32, size_y=32, size_z=32, target_version="26.3")
        w.fill_box(2, 4, 2, 10, 4, 10, "minecraft:stone_bricks")
        w.set(4, 5, 4, "minecraft:iron_chain[axis=y]")
        w.set(5, 5, 4, "minecraft:copper_chain[axis=y]")
        w.set(6, 5, 4, "minecraft:copper_lantern[hanging=false]")
        bb = w.active_bbox()
        with tempfile.TemporaryDirectory() as td:
            p_fawe = Path(td) / "fawe_1214.schem"
            export_sponge_v2(w, p_fawe, bbox=bb, target_version="1.21.4")
            _, pal, vox = load_sponge_v2(p_fawe)
            self.assertEqual(sum(1 for st in pal if "iron_chain" in st or "copper_chain" in st), 0)
            self.assertEqual(sum(1 for st in pal if st == "minecraft:chain[axis=y]"), 1)
            self.assertEqual(vox[(2, 1, 2)], "minecraft:chain[axis=y]")
            self.assertEqual(vox[(3, 1, 2)], "minecraft:chain[axis=y]")
            self.assertEqual(vox[(4, 1, 2)], "minecraft:lantern[hanging=false]")

    def test_import_schematic_all_formats_and_rotation(self) -> None:
        src = SparseWorld(name="src_imp", size_x=16, size_y=16, size_z=16, target_version="1.21.11")
        src.fill_box(2, 2, 2, 6, 4, 5, "minecraft:stone_bricks")
        src.set(4, 5, 3, "minecraft:oak_stairs[facing=north,half=bottom]")
        bb = src.active_bbox()
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            p_v2 = tdp / "a_v2.schem"
            p_v3 = tdp / "a_v3.schem"
            p_lit = tdp / "a.litematic"
            p_nbt = tdp / "a.nbt"
            export_sponge_v2(src, p_v2, bbox=bb)
            export_sponge_v3(src, p_v3, bbox=bb)
            export_litematic(src, p_lit, bbox=bb)
            export_vanilla_nbt(src, p_nbt, bbox=bb)

            for fmt_expected, path in (
                ("sponge_v2", p_v2),
                ("sponge_v3", p_v3),
                ("litematic", p_lit),
                ("vanilla_nbt", p_nbt),
            ):
                dst = SparseWorld(name="dst_imp", size_x=48, size_y=32, size_z=48)
                res = import_schematic(dst, path, origin=(10, 5, 10), yaw_deg=0.0)
                self.assertEqual(res["detected_format"], fmt_expected)
                self.assertGreater(res["voxels_placed"], 40)
                self.assertEqual(dst.get(10, 5, 10), "minecraft:stone_bricks")

            dst90 = SparseWorld(name="dst90", size_x=48, size_y=32, size_z=48)
            self.assertGreater(import_schematic(dst90, p_v2, origin=(20, 5, 20), yaw_deg=90.0)["voxels_placed"], 40)
            dst35 = SparseWorld(name="dst35", size_x=48, size_y=32, size_z=48)
            self.assertGreater(import_schematic(dst35, p_v3, origin=(20, 5, 20), yaw_deg=35.0)["voxels_placed"], 40)


if __name__ == "__main__":
    unittest.main()
