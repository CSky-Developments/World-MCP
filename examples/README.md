# World-MCP Examples & Cookbook

Runnable end-to-end showcase scripts demonstrating World-MCP's parametric kits, organic generators, Java-parity blockstate solver, honest architectural relief linter, FastMCP agent protocol, and verified multi-format schematic exports targeting Minecraft **1.21.11** (FAWE/WorldEdit compatible).

## Prerequisites

Run from the repository root with Python 3.14:

```powershell
py -3.14 --version
```

All scripts write their generated `.schem` artifacts under `exports/examples/`.

## Running the Examples

### 1. Medieval Cottage Hamlet (`01_medieval_cottage_hamlet.py`)

Builds a `96×96×96` riverside hamlet with a calm curving river (`water_level=56`), two half-timbered cottages (`dark_oak` and `terracotta` roofs), a lakeside watermill boathouse, market stalls, a stone arch bridge, custom trees (`oak`, `willow`, `pine`), and rock crags. Runs the blockstate solver, asserts a clean `lint_world` pass, and exports a Sponge v2 schematic.

```powershell
py -3.14 examples/01_medieval_cottage_hamlet.py
```

Output: `exports/examples/medieval_hamlet_v2.schem`

### 2. Floating Sky Sanctuary (`02_floating_sky_sanctuary.py`)

Builds an `80×96×80` floating sky island (`has_pond=True`) crowned with a grand octagonal gazebo pavilion, a stepped waterfall cascade spilling into the spring pond, and `ancient_oak` + `birch_highland` trees. Verifies the Sponge v3 export via SHA-256 voxel-for-voxel round-trip checking alongside a Sponge v2 export.

```powershell
py -3.14 examples/02_floating_sky_sanctuary.py
```

Outputs:
- `exports/examples/sky_sanctuary_v2.schem`
- `exports/examples/sky_sanctuary_v3.schem`

### 3. FastMCP Agent Workflow (`03_mcp_agent_workflow.py`)

Drives the live FastMCP server (`world_mcp.server.mcp`) purely through protocol tool calls using `fastmcp.Client(mcp)`:

`world_create` → `query_blocks` → `build_palette_ramp` → `register_zone` → `exec_build_script` → `solve_blockstates` → `lint_world` → `export_world(fmt="sponge_v2")` → `import_schematic`

```powershell
py -3.14 examples/03_mcp_agent_workflow.py
```

Output: `exports/examples/mcp_workflow_v2.schem`

## Parametric Kits (21 Total)

| Category | Kits |
| --- | --- |
| Architecture | `half_timber_house`, `guild_hall`, `wizard_tower`, `watchtower`, `pagoda`, `windmill`, `castle_keep`, `watermill_boathouse` |
| Infrastructure | `harbor_pier`, `stone_arch_bridge` |
| Centerpiece & Monuments | `stone_fountain`, `grand_gazebo_pavilion`, `knight_statue` |
| Props & Vehicles | `market_stall`, `covered_wagon`, `lamp_post`, `sailing_ship` |
| Ruins & Landscapes | `ruined_arch`, `terraced_farm`, `crystal_grotto`, `floating_island` |

Use `list_kits` via MCP (or `world_mcp.architecture.list_kits()`) to inspect the live catalog. Organic generators in `world_mcp.organics` add `place_custom_tree`, `place_boulder`, `build_rock_crag`, `scatter_forest_blue_noise`, `build_knight_statue`, and `build_waterfall_cascade`.

## FastMCP Tool Surface (27 Tools)

- **Lifecycle & Transactions**: `world_create`, `world_summary`, `layer_begin`, `layer_commit`, `layer_rollback`, `world_undo`, `world_redo`
- **Spatial Memory & Registry**: `sample_terrain`, `raycast`, `find_ground`, `check_clearance`, `check_overlaps`, `query_blocks`, `build_palette_ramp`, `register_zone`, `list_kits`, `place_marker`
- **Generation & Authoring**: `generate_terrain`, `exec_build_script`, `solve_blockstates`
- **QA, Rendering & Side-Judge Critic**: `lint_world`, `render_views`, `render_bluemap`, `critic_prepare_package`, `critic_record_verdict`
- **Import / Export**: `import_schematic`, `export_world`

## Honest Linter Relief Metrics

`compute_surface_cohesion()` reports both volumetric and surface-normalized relief metrics:

- **`architectural_relief_ratio`**: `min(1.0, relief_voxel_count / (exposed_sampled * step * step))` — measures non-full architectural detail (`stair`, `slab`, `wall`, `fence`, `fence_gate`, `pane_or_bars`, `trapdoor`, `door`, `lantern`, `chain`) relative to the exposed horizontal footprint.
  - Flat plain: `0.00`
  - Sparse boxy build: `~0.01–0.02` (triggers `LOW_ARCHITECTURAL_RELIEF` `P2` warning once `exposed_sampled >= 1000` and ratio `< 0.03`)
  - Detailed studio build: `~0.15–1.00`
- **`volumetric_relief_ratio`**: raw `relief_voxel_count / total_region_voxels` retained for telemetry.
- **`relief_voxel_count`**: total count of non-full architectural relief blocks inside the lint bbox.
- **`surface_relief_count`**: count of architectural relief blocks directly on the topmost exposed surface sample.

## FAWE / Sponge v2 Export Tips

- Always call `solve_blockstates(world, compact=True)` before exporting so stairs, walls, fences, panes, and hanging lanterns match Java Edition neighbor states and dead palette entries are removed.
- Set `target_version="1.21.11"` on both `SparseWorld(...)` and `export_sponge_v2(..., target_version="1.21.11")` so the written `DataVersion` matches modern Paper/FAWE/WorldEdit servers without unexpected block downgrades.
- Prefer `sponge_v2` (`.schem`) for maximum WorldEdit/FAWE paste compatibility, and `sponge_v3` when targeting newer Sponge v3 tooling or running exact SHA-256 verification via `verify_export_roundtrip()`.
- Keep schematic paste offsets clean (`Offset = [0, 0, 0]`, which World-MCP writes automatically) and pass `skip_air=True` when stamping schematics into existing worlds via `import_schematic`.
