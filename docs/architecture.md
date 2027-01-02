# World-MCP Architecture

This document describes the internal architecture of `world-mcp`, its HTTP routing and security model when deployed publicly at `https://mcp.csky.dev/build`, and how it adheres to CSky Developments infrastructure standards.

## System Topology

```mermaid
flowchart LR
    Public["Public AI Agents\n(Claude, Cursor, FastMCP)"] --> CF["Cloudflare DNS / TLS"]
    CF --> Proxy["nginx-proxy\nmcp.csky.dev /build"]
    Proxy --> Server["csky-world-mcp:8765\n(non-root PUID:PGID)"]
    Crafter["csky-plugin-crafter\n(internal Docker network)"] -->|"http://csky-world-mcp:8765/mcp"| Server
    Server --> Exports["./data/exports\n(/app/data/exports)"]
    Server --> Logs["./data/logs/service.log\n(/app/logs)"]
```

- **Public access:** `nginx-proxy` forwards `https://mcp.csky.dev/build` (via `VIRTUAL_HOST=mcp.csky.dev`, `VIRTUAL_PATH=/build`, `VIRTUAL_PORT=8765`) directly to `csky-world-mcp:8765`.
- **Internal compatibility:** Internal services on the external Docker `proxy` network continue reaching `http://csky-world-mcp:8765/mcp` directly without path changes. Bearer headers are still accepted cleanly when `WORLD_MCP_PUBLIC_MCP=true`.

## HTTP Middleware Stack

`build_http_app()` composes three ASGI middleware layers around FastMCP's `streamable-http` app (outermost → innermost):

1. **`CORSMiddleware`**: Allows cross-origin `GET`, `POST`, `DELETE`, `OPTIONS` requests (`allow_origins=["*"]`, `allow_headers=["*"]`) and exposes `Mcp-Session-Id` so browser-based MCP clients can maintain stateful sessions.
2. **`MountPathMiddleware`**: Keeps the root `/build` mount transparent while preserving FastMCP's native `/mcp`, `/health`, and `/artifacts/*` routes:
   - `GET/HEAD /health` and `/build/health` → `/health` (returns `{"status": "ok", "ok": true, "service": "world-mcp", "worlds": N}`).
   - `GET /build/artifacts/<path>` → `/artifacts/<path>` (path-traversal-hardened file serving restricted to `WORLD_MCP_EXPORTS_DIR`).
   - `GET/HEAD` on `/build`, `/build/`, `/build/mcp`, or `/` **without** `Accept: text/event-stream` or `Mcp-Session-Id` → returns HTTP `200` JSON discovery card (`status`, `service`, `version`, `mcp_endpoint`, `health`, `tools`, `kits`, `public`).
   - `POST/DELETE` (and SSE/session `GET/HEAD`) on `/build`, `/build/`, `/build/mcp`, `/mcp`, or `/` → rewritten to `/mcp`.
3. **`BearerAuthMiddleware`**:
   - `/health` and `/build/health` are always public.
   - When `WORLD_MCP_PUBLIC_MCP=true`, all MCP and artifact endpoints allow unauthenticated access while continuing to accept `Authorization: Bearer ...` headers.
   - When `WORLD_MCP_PUBLIC_MCP=false` (private mode) and `WORLD_MCP_BEARER_TOKEN` is set, constant-time `hmac.compare_digest` Bearer validation protects `/mcp` and `/artifacts/*`.

## Runtime Resource & Concurrency Controls

- **LRU world eviction:** `_WORLDS` is an `OrderedDict` guarded by `_WORLDS_LOCK`, capped by `WORLD_MCP_MAX_WORLDS` (default `3`). Accessing a world promotes it to MRU; creating past the cap evicts the LRU world.
- **Job semaphore:** Heavy mutations and I/O (`generate_terrain`, `exec_build_script`, `solve_blockstates`, `lint_world`, `render_views`, `render_bluemap`, `critic_prepare_package`, `import_schematic`, `export_world`) run under `_JOB_SEMAPHORE` (`WORLD_MCP_MAX_CONCURRENT_JOBS`, default `1`) to stay safely within the container's `768M` memory / `1.5` CPU budget.
- **Artifact containment:** `_resolve_artifact_path()` rejects null bytes, leading slashes, Windows drive prefixes, `..` segments, and any symlink/path resolving outside `WORLD_MCP_EXPORTS_DIR`.

## Core Package Modules (`world_mcp/`)

- **World & Registry:** `sparse_world.py` (16³ paletted chunks, transactional CoW layers, undo/redo, markers, zones, block entities) and `registry.py` (packaged MC 26.3 JSON cache, Oklab color search, gradient ramps, version downgrades for older servers).
- **World Generation:** `terrain.py` (heightmap erosion, splines, viaducts, canyon bowls), `material_painter.py` (3D noise weathering), `architecture.py` (21 parametric kits with `OrientedBuilder` rotation and block-entity transforms), `organics.py` (trees, boulders, crags, waterfalls, knight statues), and `sandbox.py` (AST-restricted DSL execution).
- **Validation & Rendering:** `blockstate_solver.py` (Java-parity neighbor states & persistent leaves), `linter.py` (3D flood-fill enclosure, high-ground checks, attachment/gravity verification, checkerboard detection, surface-normalized relief ratio), `renderer.py` (software PNG views), `bluemap_engine.py` (BlueMap v5.31 CLI + Playwright WebGL2 capture), and `critic.py` (zero-context evaluation packages).
- **Codecs:** `codecs.py` supports Sponge v2/v3 (`.schem`), Litematica (`.litematic`), vanilla Structure NBT (`.nbt`), and Anvil `.mca` worlds (including pre-26.1 and 26.1+ layouts with baked SkyLight/BlockLight) plus SHA-256 round-trip verification.

## Logging Standard

`world_mcp/logging_config.py` implements the CSky Developments logging standard (HTTP mode only; `stdio` keeps stdout strictly clean for JSON-RPC):

- Format: `[YYYY-MM-DD HH:mm:ss] [LEVEL] [world-mcp] - Message`
- Outputs to both `stdout` and `/app/logs/service.log` (bind-mounted from `./data/logs:/app/logs`).
- Archives any existing non-empty `service.log` to `service-YYYY-MM-DD_HH-mm-ss.log` on startup.
- Automatically deletes archived `service-*.log` files older than 7 days.
- Keeps `uvicorn.access` at `WARNING` (`access_log=False`) to avoid Docker healthcheck spam.

## CI/CD Pipeline

`.github/workflows/deploy.yml` runs on pushes and PRs to `main`:

1. **`test`:** Installs editable package and runs `python -m unittest discover -s tests -p "test_*.py" -v` with `CI=true`.
2. **`build-and-deploy` (`main` pushes only):** Builds and pushes `ghcr.io/csky-developments/world-mcp:latest` (and commit SHA tag), encodes `infra/docker-compose.yml` and `infra/.env.example`, syncs them to `/srv/services/world-mcp/infra/` over SSH (without requiring a `.git` directory on the VPS), creates `data/exports` and `data/logs`, preserves existing `PUID`, `PGID`, and `WORLD_MCP_BEARER_TOKEN`, applies the public `/build` and logging env vars, and restarts the stack with `docker compose pull && docker compose up -d --remove-orphans`.
