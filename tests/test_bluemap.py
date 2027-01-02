"""Tests for real BlueMap v5.31 engine integration and Anvil SkyLight/BlockLight baking."""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.bluemap_engine import configure_bluemap, ensure_bluemap_cli
from world_mcp.codecs import export_anvil_world, nbt_loads, verify_export_roundtrip
from world_mcp.sparse_world import SparseWorld


class TestBlueMapIntegration(unittest.TestCase):
    def test_anvil_baked_lighting_and_roundtrip(self) -> None:
        w = SparseWorld(name="lit_test", size_x=48, size_y=64, size_z=48, target_version="26.3")
        w.fill_box(0, 10, 0, 47, 14, 47, "minecraft:stone")
        w.fill_box(0, 15, 0, 47, 15, 47, "minecraft:grass_block")
        w.set(20, 16, 20, "minecraft:lantern[hanging=false]")
        bb = w.active_bbox()
        with tempfile.TemporaryDirectory() as td:
            world_dir = Path(td) / "world"
            export_anvil_world(w, world_dir, spawn_pos=(24, 16, 24), bake_lighting=True)
            rt = verify_export_roundtrip(w, world_dir, "anvil_mca", bbox=bb)
            self.assertTrue(rt["ok"], f"Round-trip failed with baked light: {rt}")
            mca = next(world_dir.rglob("*.mca"))
            raw = mca.read_bytes()
            off = ((raw[0] << 16) | (raw[1] << 8) | raw[2]) * 4096
            length, _ = struct.unpack_from(">IB", raw, off)
            _, chunk = nbt_loads(zlib.decompress(raw[off + 5 : off + 4 + length]))
            self.assertEqual(int(chunk["isLightOn"]), 1)
            sec = chunk["sections"][0]
            self.assertEqual(len(sec["SkyLight"]), 2048)
            self.assertEqual(len(sec["BlockLight"]), 2048)

    def test_bluemap_config_and_markers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            paths = configure_bluemap(
                world_dir=tdp / "world",
                out_dir=tdp / "bm",
                map_id="world",
                spawn_pos=(10, 70, 10),
                markers=[{"name": "Main_Spawn", "kind": "spawn", "pos": [10, 70, 10]}],
            )
            self.assertTrue((paths["config_dir"] / "core.conf").exists())
            self.assertTrue((paths["config_dir"] / "maps" / "world.conf").exists())
            self.assertTrue((paths["web_dir"] / "maps" / "world" / "live" / "markers.json").exists())

    @unittest.skipIf(os.environ.get("CI", "").lower() == "true", "Local BlueMap CLI JAR is not downloaded in CI")
    def test_bluemap_cli_jar_present(self) -> None:
        jar = ensure_bluemap_cli()
        self.assertTrue(jar.exists())
        self.assertGreater(jar.stat().st_size, 5_000_000)


if __name__ == "__main__":
    unittest.main()
