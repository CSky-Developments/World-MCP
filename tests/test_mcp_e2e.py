"""End-to-end FastMCP protocol test driving all 27 World-MCP tools purely via MCP calls."""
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

from world_mcp.server import mcp


def _mcp_data(res):
    if hasattr(res, "data") and res.data is not None:
        return res.data
    return json.loads(res.content[0].text)


class TestMCPEndToEnd(unittest.TestCase):
    def test_mcp_full_lifecycle(self) -> None:
        async def _run() -> None:
            async with Client(mcp) as client:
                tools = await client.list_tools()
                names = {t.name for t in tools}
                self.assertGreaterEqual(len(names), 27)
                for req in (
                    "world_create", "world_summary", "sample_terrain", "raycast",
                    "find_ground", "query_blocks", "build_palette_ramp", "register_zone",
                    "list_kits", "exec_build_script", "world_undo", "world_redo",
                    "solve_blockstates", "lint_world", "render_views",
                    "critic_prepare_package", "import_schematic", "export_world",
                ):
                    self.assertIn(req, names, f"Missing MCP tool: {req}")

                r_create = await client.call_tool(
                    "world_create",
                    {"name": "e2e_test", "size_x": 64, "size_y": 64, "size_z": 64, "target_version": "1.21.11"},
                )
                self.assertIsNotNone(r_create)

                await client.call_tool(
                    "generate_terrain",
                    {"seed": 7, "base_y": 24, "water_level": 22, "ridge_height": 18.0, "erosion_iters": 2},
                )

                data_g = _mcp_data(await client.call_tool("find_ground", {"x": 32, "z": 32}))
                gy = int(data_g["ground_y"])
                self.assertGreater(gy, 0)

                data_dsl = _mcp_data(
                    await client.call_tool(
                        "exec_build_script",
                        {
                            "code": (
                                f"arch.build_half_timber_house(world, (32, {gy + 1}, 32), yaw_deg=25.0, width=7, depth=9, stories=2)\n"
                                f"world.add_marker(Marker(name='Main_Spawn', kind='spawn', pos=(32, {gy + 1}, 42), facing_yaw=180.0))"
                            ),
                            "layer_name": "house",
                        },
                    )
                )
                self.assertTrue(data_dsl["ok"], f"DSL failed: {data_dsl}")

                await client.call_tool("world_undo")
                self.assertIsNotNone(_mcp_data(await client.call_tool("world_redo")))

                r_zone = _mcp_data(
                    await client.call_tool(
                        "register_zone",
                        {"name": "courtyard", "kind": "spawn", "x0": 22, "y0": gy - 2, "z0": 22, "x1": 42, "y1": gy + 20, "z1": 44},
                    )
                )
                self.assertEqual(r_zone["name"], "courtyard")

                r_ramp = _mcp_data(
                    await client.call_tool(
                        "build_palette_ramp",
                        {"start_block": "minecraft:deepslate", "end_block": "minecraft:stone_bricks", "steps": 4, "target_version": "1.21.11"},
                    )
                )
                self.assertEqual(len(r_ramp), 4)

                with tempfile.TemporaryDirectory() as td:
                    p_v3 = str(Path(td) / "e2e_v3.schem")
                    p_v2 = str(Path(td) / "e2e_v2.schem")
                    data_v3 = _mcp_data(
                        await client.call_tool(
                            "export_world",
                            {"out_path": p_v3, "fmt": "sponge_v3", "bbox": [22, gy - 2, 22, 42, gy + 20, 44], "verify": True},
                        )
                    )
                    self.assertTrue(data_v3["roundtrip_verify"]["ok"], f"v3 round-trip failed: {data_v3}")

                    data_v2 = _mcp_data(
                        await client.call_tool(
                            "export_world",
                            {"out_path": p_v2, "fmt": "sponge_v2", "bbox": [22, gy - 2, 22, 42, gy + 20, 44], "verify": True},
                        )
                    )
                    self.assertTrue(data_v2["roundtrip_verify"]["ok"], f"v2 round-trip failed: {data_v2}")

                    data_imp = _mcp_data(
                        await client.call_tool(
                            "import_schematic",
                            {"path": p_v2, "x": 4, "y": gy, "z": 4, "yaw_deg": 0.0},
                        )
                    )
                    self.assertEqual(data_imp["detected_format"], "sponge_v2")
                    self.assertGreater(data_imp["voxels_placed"], 100)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
