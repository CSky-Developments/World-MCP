"""End-to-end FastMCP protocol test driving World-MCP v2 purely via MCP tool calls."""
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


class TestMCPEndToEnd(unittest.TestCase):
    def test_mcp_full_lifecycle(self) -> None:
        async def _run() -> None:
            async with Client(mcp) as client:
                tools = await client.list_tools()
                names = {t.name for t in tools}
                for req in (
                    "world_create", "world_summary", "sample_terrain", "raycast",
                    "find_ground", "query_blocks", "list_kits", "exec_build_script",
                    "solve_blockstates", "lint_world", "render_views",
                    "critic_prepare_package", "export_world",
                ):
                    self.assertIn(req, names, f"Missing MCP tool: {req}")

                r_create = await client.call_tool("world_create", {"name": "e2e_test", "size_x": 64, "size_y": 64, "size_z": 64})
                self.assertIsNotNone(r_create)

                await client.call_tool("generate_terrain", {"seed": 7, "base_y": 24, "water_level": 22, "ridge_height": 18.0, "erosion_iters": 2})

                r_g = await client.call_tool("find_ground", {"x": 32, "z": 32})
                data_g = r_g.data if hasattr(r_g, "data") and r_g.data is not None else json.loads(r_g.content[0].text)
                gy = int(data_g["ground_y"])
                self.assertGreater(gy, 0)

                r_dsl = await client.call_tool(
                    "exec_build_script",
                    {
                        "code": f"arch.build_half_timber_house(world, (32, {gy + 1}, 32), yaw_deg=25.0, width=7, depth=9, stories=2)\n"
                                f"world.add_marker(Marker(name='Main_Spawn', kind='spawn', pos=(32, {gy + 1}, 42), facing_yaw=180.0))",
                        "layer_name": "house",
                    },
                )
                data_dsl = r_dsl.data if hasattr(r_dsl, "data") and r_dsl.data is not None else json.loads(r_dsl.content[0].text)
                self.assertTrue(data_dsl["ok"], f"DSL failed: {data_dsl}")

                with tempfile.TemporaryDirectory() as td:
                    r_exp = await client.call_tool(
                        "export_world",
                        {"out_path": str(Path(td) / "e2e.schem"), "fmt": "sponge_v3", "bbox": [22, gy - 2, 22, 42, gy + 20, 44], "verify": True},
                    )
                    data_exp = r_exp.data if hasattr(r_exp, "data") and r_exp.data is not None else json.loads(r_exp.content[0].text)
                    self.assertTrue(data_exp["roundtrip_verify"]["ok"], f"Round-trip failed: {data_exp}")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
