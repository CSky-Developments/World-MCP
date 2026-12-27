# World-MCP v2

Studio-grade Minecraft Java Edition (`1.21.4`–`26.4.1`) world generation, validation, headless rendering, zero-context critic loop, and **real runnable FastMCP server**.

## Architecture

- **`world_mcp/registry.py`** — Authoritative block registry parsed directly from local `26.3.jar` (`1,289` blockstates, `2,884` block models, `1,406` textures) with real sRGB + Oklab colors, shape classes, property validation, and DataVersion gating (`1.21.4`–`26.4.1`).
- **`world_mcp/sparse_world.py`** — Sparse `16×16×16` paletted chunked world engine supporting `1024×256×1024+` worlds with named transactional layers, undo/redo, semantic scene graph (`zones`, `reserved_footprints`, `standing_air` markers), spatial queries (`sample_terrain`, `raycast`, `find_ground`, `check_clearance`, `check_overlaps`), palette compaction, and coordinate-ordered voxel SHA-256 hashing.
- **`world_mcp/blockstate_solver.py`** — Java-parity blockstate solver driven strictly by `BlockRegistry` (`StairBlock` `canTakeShape`, `WallBlock`, `FenceBlock`, `IronBars`/`GlassPane`, `FenceGate`, `Lantern`, `GrassBlock`).
- **`world_mcp/codecs.py`** — Pure-stdlib big-endian NBT codecs for:
  - Sponge Schematic v3 (`.schem`, relative `Offset=[0,0,0]`, `WorldOrigin` in metadata)
  - Litematica (`.litematic`, `Version=7`, `SubVersion=1`, spanning long arrays)
  - Vanilla Structure (`.nbt`)
  - Direct streaming **Anvil `.mca` World** (`26.1+` `dimensions/minecraft/overworld/region/` and `1.21.x` `region/`, `isLightOn=Byte(0)`, 37-long 9-bit `Heightmaps`, 3D biomes)
  - Exact voxel-for-voxel SHA-256 round-trip verifier
- **`world_mcp/linter.py`** — Zero-bypass linter checking 3D flood-fill enclosure/leaks, unbypassable high-ground sniper surfaces, attachment/fragility/gravity support, 3D walkable A* reachability, `standing_air` marker integrity, PvP spawn pad separation, surface checkerboard ratio, and dead palette entries.
- **`world_mcp/terrain.py`**, **`material_painter.py`**, **`architecture.py`**, **`organics.py`**, **`sandbox.py`** — Vectorized geological terrain (tectonic ridges, thermal/hydraulic erosion, river valleys, coastal bays, slope-based strata & talus scree), contour spline roads, EDT site grading, arched viaducts, inverse-mapped `2×2×2` supersampled `0°–360°` `OrientedBuilder` with terrain-conforming stone skirts, 16 modular studio kits, skeleton-first custom trees, blue-noise forest scatter, poseable SDF knight statue, and AST-validated transactional Build-DSL sandbox.
- **`world_mcp/renderer.py` & `world_mcp/critic.py`** — Faithful headless PNG renderer (top-down relief map, 2×2 NE/NW/SW/SE ortho sheets, player eye-level POVs, solid Y-slices) + zero-context side-judge package builder & verdict recorder.
- **`world_mcp/server.py` & `world_mcp/__main__.py`** — Real runnable `FastMCP("world-mcp")` server exposing 22 MCP tools over `stdio` or `streamable-http`.
- **`preview-ui/`** — Honest `1024×1024` WebGL2 LOD overview + clickable minimap + `1:1` sub-voxel blockstate viewer with idle-smart `rAF` and real Python lint telemetry.

## Quickstart

### Run MCP Server
```powershell
python -m world_mcp --transport stdio
# Or HTTP:
python -m world_mcp --transport streamable-http --port 8765
```

### Build Flagship `1024×1024` SMP World & Exports
```powershell
python scripts/build_flagship_smp_world.py
```

### Run Tests
```powershell
python -m unittest discover -s tests -v
node --check preview-ui/studio-v2.js
```

### Preview UI
```powershell
python -m http.server 4173 --directory preview-ui
# Open http://localhost:4173/
```
