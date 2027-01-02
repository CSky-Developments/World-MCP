"""Example 3: End-to-end FastMCP AI agent workflow.

Demonstrates driving World-MCP purely through FastMCP protocol calls:
  world_create -> query_blocks -> build_palette_ramp -> register_zone
  -> exec_build_script -> solve_blockstates -> lint_world
  -> export_world(fmt="sponge_v2") -> import_schematic
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastmcp import Client

from world_mcp.server import mcp

TARGET_VERSION = "1.21.11"


def _unpack(result: Any) -> Any:
    if hasattr(result, "data") and result.data is not None:
        return result.data
    return json.loads(result.content[0].text)


async def run_workflow() -> dict[str, Any]:
    out_path = ROOT / "exports" / "examples" / "mcp_workflow_v2.schem"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    async with Client(mcp) as client:
        # 1. Create a sparse world session large enough for an offset rotated re-import
        created = _unpack(
            await client.call_tool(
                "world_create",
                {
                    "name": "mcp_agent_demo",
                    "size_x": 112,
                    "size_y": 64,
                    "size_z": 64,
                    "target_version": TARGET_VERSION,
                    "default_biome": "minecraft:meadow",
                },
            )
        )

        # 2. Query authoritative block registry & compute perceptual Oklab palette ramp
        stairs = _unpack(
            await client.call_tool(
                "query_blocks",
                {
                    "query": "stone_brick",
                    "shape": "stair",
                    "target_version": TARGET_VERSION,
                    "limit": 8,
                },
            )
        )
        ramp = _unpack(
            await client.call_tool(
                "build_palette_ramp",
                {
                    "start_block": "minecraft:deepslate_bricks",
                    "end_block": "minecraft:stone_bricks",
                    "steps": 5,
                    "target_version": TARGET_VERSION,
                },
            )
        )

        # 3. Register semantic build zone
        zone = _unpack(
            await client.call_tool(
                "register_zone",
                {
                    "name": "courtyard_plaza",
                    "kind": "hub",
                    "x0": 8,
                    "y0": 12,
                    "z0": 8,
                    "x1": 40,
                    "y1": 44,
                    "z1": 40,
                },
            )
        )

        # 4. Execute transactional Build-DSL script (auto_solve=False to show explicit solver step)
        dsl_code = """
# Build a grounded grass & stone base
world.fill_box(8, 12, 8, 40, 14, 40, "minecraft:stone")
world.fill_box(8, 15, 8, 40, 15, 40, "minecraft:grass_block")
world.fill_box(16, 15, 16, 32, 15, 38, "minecraft:stone_bricks")

# Place a detailed half-timbered house + framing stone arch
arch.build_half_timber_house(
    world,
    origin=(24, 16, 22),
    yaw_deg=0.0,
    width=9,
    depth=11,
    stories=2,
    roof_palette="dark_oak",
    painter=painter,
)
arch.build_ruined_arch(world, origin=(24, 16, 34), yaw_deg=0.0)

# Register a validated standing_air spawn marker in front of the entrance
world.add_marker(
    Marker(name="Main_Spawn", kind="spawn", pos=(24, 16, 37), facing_yaw=180.0),
    validate=True,
)
RESULT = "courtyard_built"
"""
        dsl_res = _unpack(
            await client.call_tool(
                "exec_build_script",
                {
                    "code": dsl_code,
                    "layer_name": "courtyard_build",
                    "seed": 42,
                    "auto_solve": False,
                },
            )
        )
        assert dsl_res["ok"], f"Build-DSL script failed: {dsl_res}"

        # 5. Explicitly run Java-parity blockstate solver + palette compaction
        solver_res = _unpack(await client.call_tool("solve_blockstates", {}))

        # 6. Run full unbypassable linter on the build zone
        lint_res = _unpack(
            await client.call_tool(
                "lint_world",
                {"focus_bbox": [8, 12, 8, 40, 44, 40]},
            )
        )
        assert lint_res["status"] == "pass", f"Lint failed: {lint_res}"

        # 7. Export verified FAWE Sponge v2 schematic
        export_res = _unpack(
            await client.call_tool(
                "export_world",
                {
                    "out_path": str(out_path),
                    "fmt": "sponge_v2",
                    "bbox": [8, 12, 8, 40, 44, 40],
                    "verify": True,
                    "target_version": TARGET_VERSION,
                },
            )
        )
        assert export_res["roundtrip_verify"]["ok"], f"Round-trip verify failed: {export_res}"

        # 8. Re-import the schematic rotated 90 degrees into a second non-overlapping offset location
        import_res = _unpack(
            await client.call_tool(
                "import_schematic",
                {
                    "path": str(out_path),
                    "x": 96,
                    "y": 12,
                    "z": 12,
                    "yaw_deg": 90.0,
                    "skip_air": True,
                    "layer_name": "courtyard_copy_rot90",
                },
            )
        )

    return {
        "world": created["name"],
        "target_version": TARGET_VERSION,
        "queried_stair_matches": len(stairs),
        "palette_ramp": ramp,
        "zone": zone["name"],
        "dsl": dsl_res,
        "solver": solver_res,
        "lint_status": lint_res["status"],
        "lint_score": lint_res["score"],
        "cohesion_metrics": lint_res["cohesion_metrics"],
        "export": export_res,
        "reimport": import_res,
    }


def main() -> None:
    summary = asyncio.run(run_workflow())
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
