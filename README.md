# World-MCP

Studio-grade **Minecraft Java Edition** world generation, spatial validation, rendering, and **FastMCP** server by [CSky Developments](https://csky.dev).

Build, lint, render, inspect, and export multi-format Minecraft worlds and schematics (`.schem` v2/v3, `.litematic`, `.nbt`, and Anvil `.mca`) straight from AI agents — **no local setup required**.

## Public Hosted MCP Endpoint

| Surface | URL |
| --- | --- |
| **MCP Endpoint (Streamable HTTP)** | `https://mcp.csky.dev/build` |
| **Health Check** | `https://mcp.csky.dev/build/health` |
| **Artifact Downloads** | `https://mcp.csky.dev/build/artifacts/<path>` |

The hosted endpoint is public (`WORLD_MCP_PUBLIC_MCP=true`) and CORS-enabled for browser and CLI MCP clients. Internal CSky services (`csky-plugin-crafter`) continue using `http://csky-world-mcp:8765/mcp` directly on the Docker proxy network.

### Connect Your MCP Client

**Claude Code**

```bash
claude mcp add --transport http world-mcp https://mcp.csky.dev/build
```

**Cursor / Windsurf / Generic Streamable HTTP (`mcp.json`)**

```json
{
  "mcpServers": {
    "world-mcp": {
      "url": "https://mcp.csky.dev/build"
    }
  }
}
```

**Python (`fastmcp`)**

```python
import asyncio
from fastmcp import Client

async def main():
    async with Client("https://mcp.csky.dev/build") as client:
        tools = await client.list_tools()
        print([t.name for t in tools])

asyncio.run(main())
```

---

## Capabilities

- **27 MCP Tools** covering world lifecycle, copy-on-write transactions, spatial queries, Oklab block palette ramps, sandboxed DSL execution, Java-parity blockstate solving, 3D enclosure/gravity/relief linting, headless software + BlueMap 3D rendering, zero-context critic packages, schematic import, and SHA-256 verified export.
- **21 Parametric Kits** (`world_mcp/architecture.py`): `castle_keep`, `half_timber_house`, `guild_hall`, `wizard_tower`, `watchtower`, `pagoda`, `windmill`, `watermill_boathouse`, `stone_arch_bridge`, `harbor_pier`, `stone_fountain`, `grand_gazebo_pavilion`, `knight_statue`, `market_stall`, `covered_wagon`, `lamp_post`, `sailing_ship`, `ruined_arch`, `terraced_farm`, `crystal_grotto`, and `floating_island`.
- **Organic Generators** (`world_mcp/organics.py`): flared-root oaks, ancient oaks, highland birches, asymmetric leaning spruce/pine, weeping willows, boulders, volumetric rock crags, blue-noise forest scattering, split-stream waterfalls, and sculpted colossal knight statues (`sword` and `shield` poses).
- **Authoritative Block Registry** (`world_mcp/_cache/mc_26_3_registry.json`): 1,100+ blocks with perceptual Oklab color lookup and automatic version downgrades for older servers (e.g. `1.21.4`–`1.21.11`, `26.3`).
- **Sparse 16³ Paletted Engine** (`world_mcp/sparse_world.py`): handles `1024×256×1024` worlds comfortably in memory with transactional layers and undo/redo.
- **Multi-Format Codecs** (`world_mcp/codecs.py`): exports and imports Sponge v2 (`.schem`, FAWE/WorldEdit), Sponge v3 (`.schem`), Litematica (`.litematic`), vanilla Structure NBT (`.nbt`), and full Anvil worlds (`.mca`) with baked SkyLight/BlockLight.

### Tool Reference (27 Tools)

| Group | Tools |
| --- | --- |
| Lifecycle & Transactions | `world_create`, `world_summary`, `layer_begin`, `layer_commit`, `layer_rollback`, `world_undo`, `world_redo` |
| Spatial Memory & Registry | `sample_terrain`, `raycast`, `find_ground`, `check_clearance`, `check_overlaps`, `query_blocks`, `build_palette_ramp`, `register_zone`, `list_kits`, `place_marker` |
| Generation & Authoring | `generate_terrain`, `exec_build_script`, `solve_blockstates` |
| QA, Rendering & Critic | `lint_world`, `render_views`, `render_bluemap`, `critic_prepare_package`, `critic_record_verdict` |
| Import & Export | `import_schematic`, `export_world` |

---

## Repository Structure

```text
World-MCP/
├── world_mcp/               # Core Python package & FastMCP server
│   ├── __main__.py          # CLI entry point (stdio / streamable-http)
│   ├── server.py            # 27 MCP tools, /build mount, CORS, auth, LRU, artifacts
│   ├── logging_config.py    # Standardized CSky stdout + rotating file logging
│   ├── sparse_world.py      # Sparse 16³ paletted chunk store & layer transactions
│   ├── registry.py          # MC 26.3 block registry, Oklab search & version downgrades
│   ├── blockstate_solver.py # Java-parity stair/wall/fence/pane/lantern/leaf solver
│   ├── architecture.py      # 21 parametric architecture & prop kits
│   ├── organics.py          # Custom trees, crags, waterfalls, sculpted statues
│   ├── terrain.py           # Eroded macro terrain, splines, viaducts & canyon carving
│   ├── material_painter.py  # Gradient & weathering noise painter
│   ├── sandbox.py           # Sandboxed Build-DSL executor
│   ├── linter.py            # 3D flood-fill enclosure, high-ground, attachment & relief QA
│   ├── renderer.py          # Fast headless software renderer (relief/ortho/POV/yslice)
│   ├── bluemap_engine.py    # BlueMap v5.31 CLI + Playwright screenshot driver
│   ├── critic.py            # Zero-context critic package builder & verdict validator
│   ├── codecs.py            # Sponge v2/v3, Litematica, NBT & Anvil .mca I/O + SHA-256
│   ├── preview_exporter.py  # Web preview bundle exporter
│   └── _cache/              # Packaged MC 26.3 registry JSON
├── showcases/               # Flagship build generators
│   ├── citadel/             # Twin Guardians' Citadel (256×160×256)
│   ├── flagship_smp/        # Flagship 1024×1024 SMP world & BlueMap render script
│   ├── koth_arena/          # Highland Caldera Fortress KOTH arena
│   └── smp_spawn/           # Suncrest SMP compact spawn + patterned PvP plain
├── examples/                # Runnable cookbook scripts & guides
│   ├── medieval_hamlet.py
│   ├── floating_sanctuary.py
│   └── mcp_client_workflow.py
├── preview_ui/              # Interactive browser preview studio (HTML + studio-v2.js)
├── tests/                   # Consolidated unittest suite
├── infra/                   # CSky Docker Compose stack & .env.example
├── docs/                    # Architecture documentation
├── Dockerfile               # Non-root (1001:1001) container image
├── pyproject.toml           # Package metadata & dependencies
└── .github/workflows/       # Test → GHCR build → VPS deploy pipeline
```

Generated outputs (`exports/`, `data/`, `tools/`, `preview_ui/bluemap_*/`) are gitignored and stay out of version control.

---

## Local Development & Running Tests

Install editable with Python 3.11+ (Windows environments with multiple Pythons can use `py -3.14`):

```bash
pip install -e .
```

Run the full test suite:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Run the FastMCP server locally over `stdio` or HTTP:

```bash
# stdio (for desktop MCP clients)
python -m world_mcp --transport stdio

# streamable-http (serves /, /mcp, /build, /health, /artifacts/*)
python -m world_mcp --transport streamable-http --host 127.0.0.1 --port 8765
```

Try the runnable examples:

```bash
python examples/medieval_hamlet.py
python examples/floating_sanctuary.py
python examples/mcp_client_workflow.py
```

---

## Self-Hosting with Docker (CSky Standard)

```bash
cd infra
cp .env.example .env
# Set PUID and PGID to your runtime user (`id -u` / `id -g`).
# Optionally set WORLD_MCP_PUBLIC_MCP=false and WORLD_MCP_BEARER_TOKEN=<secret> for private mode.
mkdir -p data/exports data/logs
docker compose up -d --build
```

Key environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PUID` / `PGID` | *(required)* | Non-root container UID/GID (no hardcoded fallback) |
| `WORLD_MCP_PUBLIC_MCP` | `true` | Allow unauthenticated public access when `true`; enforce Bearer auth when `false` |
| `WORLD_MCP_BEARER_TOKEN` | *(empty)* | Secret token required when `WORLD_MCP_PUBLIC_MCP=false` |
| `WORLD_MCP_EXPORTS_DIR` | `/app/data/exports` | Root directory allowed for `/artifacts/*` downloads |
| `WORLD_MCP_LOG_DIR` | `/app/logs` | Persistent log directory (`service.log`, startup rotation, 7-day retention) |
| `WORLD_MCP_MAX_WORLDS` | `3` | LRU cap on concurrent in-memory worlds |
| `WORLD_MCP_MAX_CONCURRENT_JOBS` | `1` | Semaphore limit for heavy terrain/lint/export jobs |
| `WORLD_MCP_PUBLIC_BASE_URL` | `https://mcp.csky.dev/build` | Base URL embedded in discovery metadata and artifact URLs |
| `VIRTUAL_HOST` / `VIRTUAL_PATH` | `mcp.csky.dev` / `/build` | `nginx-proxy` routing variables |

See [docs/architecture.md](docs/architecture.md) for deployment topology, middleware routing, security boundaries, and logging details.
