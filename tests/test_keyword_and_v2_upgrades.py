"""Comprehensive keyword search, version downgrade, import_schematic, new kits/organics, and MCP v2 upgrade tests."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastmcp import Client

from world_mcp.architecture import (
    OrientedBuilder,
    build_castle_keep,
    build_floating_island,
    build_grand_gazebo_pavilion,
    build_stone_arch_bridge,
    list_kits,
    rotate_blockstate,
)
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.codecs import (
    export_litematic,
    export_sponge_v2,
    export_sponge_v3,
    export_vanilla_nbt,
    import_schematic,
    load_sponge_v2,
    verify_export_roundtrip,
)
from world_mcp.linter import check_attachments_and_gravity
from world_mcp.organics import build_knight_statue, build_waterfall_cascade, place_custom_tree
from world_mcp.registry import downgrade_blockstate_for_version, get_registry, parse_blockstate
from world_mcp.server import mcp
from world_mcp.sparse_world import AIR, Marker, SparseWorld


def _mcp_data(res):
    if hasattr(res, "data") and res.data is not None:
        return res.data
    return json.loads(res.content[0].text)


class TestKeywordAndPaletteSearch(unittest.TestCase):
    def test_keyword_queries(self) -> None:
        reg = get_registry()
        keywords = [
            "medieval", "roof", "copper", "lantern", "cherry",
            "deepslate", "terracotta", "stairs", "wall", "water",
        ]
        # Note: semantic keywords like 'medieval' or 'roof' may return 0 if strict substring match;
        # verify exact block-name keywords return real blocks and none crash.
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
        self.assertEqual(len(kits), 21, f"Expected 21 kits, got {len(kits)}: {[k.get('id') for k in kits]}")
        names = {k["id"] for k in kits}
        for req in ("castle_keep", "stone_arch_bridge", "floating_island", "grand_gazebo_pavilion", "watermill_boathouse"):
            self.assertIn(req, names, f"Missing kit '{req}' in catalog")


class TestCodecsAndVersionDowngrade(unittest.TestCase):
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
        # 1.21.11+ retains iron_chain
        self.assertEqual(
            downgrade_blockstate_for_version("minecraft:iron_chain[axis=y]", "1.21.11"),
            "minecraft:iron_chain[axis=y]",
        )

    def test_sponge_v2_roundtrip_and_deduplicated_downgrade(self) -> None:
        w = SparseWorld(name="v2_rt", size_x=32, size_y=32, size_z=32, target_version="26.3")
        w.fill_box(2, 4, 2, 10, 4, 10, "minecraft:stone_bricks")
        w.set(4, 5, 4, "minecraft:iron_chain[axis=y]")
        w.set(5, 5, 4, "minecraft:copper_chain[axis=y]")
        w.set(6, 5, 4, "minecraft:copper_lantern[hanging=false]")
        bb = w.active_bbox()
        with tempfile.TemporaryDirectory() as td:
            p_raw = Path(td) / "raw_v2.schem"
            export_sponge_v2(w, p_raw, bbox=bb)
            rt = verify_export_roundtrip(w, p_raw, "sponge_v2", bbox=bb)
            self.assertTrue(rt["ok"], f"sponge_v2 roundtrip failed: {rt}")
            self.assertEqual(rt["dead_palette_entries"], 0)

            p_fawe = Path(td) / "fawe_1214.schem"
            export_sponge_v2(w, p_fawe, bbox=bb, target_version="1.21.4")
            _, pal, vox = load_sponge_v2(p_fawe)
            # iron_chain + copper_chain must collapse to single chain[axis=y] entry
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

            # Test 90° and arbitrary 35° rotation
            dst90 = SparseWorld(name="dst90", size_x=48, size_y=32, size_z=48)
            res90 = import_schematic(dst90, p_v2, origin=(20, 5, 20), yaw_deg=90.0)
            self.assertGreater(res90["voxels_placed"], 40)
            dst35 = SparseWorld(name="dst35", size_x=48, size_y=32, size_z=48)
            res35 = import_schematic(dst35, p_v3, origin=(20, 5, 20), yaw_deg=35.0)
            self.assertGreater(res35["voxels_placed"], 40)


class TestNewKitsOrganicsAndSolver(unittest.TestCase):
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
        # (3, 0, 0) rotated 90 deg -> (0, 0, 3) -> world (20, 10, 23)
        self.assertIn((20, 10, 23), w.block_entities)

    def test_leaves_persistent_enforced_by_solver(self) -> None:
        w = SparseWorld(name="leaves_test", size_x=32, size_y=32, size_z=32)
        w.set(5, 5, 5, "minecraft:oak_leaves")
        w.set(6, 5, 5, "minecraft:cherry_leaves[persistent=false]")
        solve_blockstates(w, compact=True)
        self.assertIn("persistent=true", w.get(5, 5, 5))
        self.assertIn("persistent=true", w.get(6, 5, 5))

    def test_new_architecture_kits_and_organics_clean(self) -> None:
        w = SparseWorld(name="kits_test", size_x=160, size_y=96, size_z=160, target_version="1.21.11")
        w.fill_box(0, 20, 0, 159, 20, 159, "minecraft:grass_block")
        w.fill_box(0, 19, 0, 159, 19, 159, "minecraft:dirt")
        w.fill_box(0, 17, 0, 159, 18, 159, "minecraft:stone")

        n_keep = build_castle_keep(w, (32, 21, 32), yaw_deg=0.0, width=21, depth=21, wall_height=16)
        self.assertGreater(n_keep, 3000)

        n_bridge = build_stone_arch_bridge(w, (70, 25, 22), (96, 25, 36), width=7, arch_rise=4)
        self.assertGreater(n_bridge, 500)

        n_island = build_floating_island(w, (125, 55, 35), radius_x=12, radius_z=10, depth=14, seed=7)
        self.assertGreater(n_island, 1500)

        n_gazebo = build_grand_gazebo_pavilion(w, (35, 21, 90), radius=7)
        self.assertGreater(n_gazebo, 400)

        n_knight = build_knight_statue(w, (80, 21, 90), yaw_deg=35.0, scale=0.85, accent_mat="minecraft:yellow_terracotta")
        self.assertGreater(n_knight, 1000)

        for idx, sp in enumerate(("willow", "ancient_oak", "pine")):
            n_tree = place_custom_tree(w, (115 + idx * 14, 21, 90), species=sp, scale=1.0, seed=idx + 11)
            self.assertGreater(n_tree, 120, f"Tree '{sp}' too small: {n_tree}")

        n_wf = build_waterfall_cascade(w, (35, 38, 130), bottom_y=21, dir_xz=(0.0, 1.0), width=3, seed=5)
        self.assertGreater(n_wf, 100)

        solve_blockstates(w, compact=True)
        # Verify zero floating attachments / gravity blocks across built kits
        issues = check_attachments_and_gravity(w, (10, 18, 10, 150, 75, 150))
        self.assertEqual(len(issues), 0, f"Attachment/gravity issues found: {issues}")


class TestMCPNewTools(unittest.TestCase):
    def test_mcp_27_tools_and_new_endpoints(self) -> None:
        async def _run() -> None:
            async with Client(mcp) as client:
                tools = await client.list_tools()
                names = {t.name for t in tools}
                self.assertGreaterEqual(len(names), 27)
                for req in ("import_schematic", "world_redo", "register_zone", "build_palette_ramp"):
                    self.assertIn(req, names, f"Missing MCP tool: {req}")

                await client.call_tool("world_create", {"name": "mcp_v2_test", "size_x": 48, "size_y": 48, "size_z": 48, "target_version": "1.21.11"})
                await client.call_tool("exec_build_script", {
                    "code": "world.fill_box(8, 5, 8, 20, 5, 20, 'minecraft:stone_bricks')\n"
                            "world.set(12, 6, 12, 'minecraft:iron_chain[axis=y]')\n",
                    "layer_name": "base",
                })
                await client.call_tool("world_undo")
                r_redo = _mcp_data(await client.call_tool("world_redo"))
                self.assertIsNotNone(r_redo)

                r_zone = _mcp_data(await client.call_tool("register_zone", {
                    "name": "courtyard", "kind": "spawn", "x0": 8, "y0": 5, "z0": 8, "x1": 20, "y1": 15, "z1": 20,
                }))
                self.assertEqual(r_zone["name"], "courtyard")

                r_ramp = _mcp_data(await client.call_tool("build_palette_ramp", {
                    "start_block": "minecraft:deepslate", "end_block": "minecraft:stone_bricks", "steps": 4, "target_version": "1.21.11",
                }))
                self.assertEqual(len(r_ramp), 4)

                with tempfile.TemporaryDirectory() as td:
                    schem_path = str(Path(td) / "mcp_v2.schem")
                    r_exp = _mcp_data(await client.call_tool("export_world", {
                        "out_path": schem_path, "fmt": "sponge_v2", "bbox": [8, 5, 8, 20, 6, 20], "verify": True,
                    }))
                    self.assertTrue(r_exp["roundtrip_verify"]["ok"], f"MCP sponge_v2 verify failed: {r_exp}")

                    r_imp = _mcp_data(await client.call_tool("import_schematic", {
                        "path": schem_path, "x": 24, "y": 5, "z": 24, "yaw_deg": 0.0,
                    }))
                    self.assertEqual(r_imp["detected_format"], "sponge_v2")
                    self.assertGreater(r_imp["voxels_placed"], 100)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
