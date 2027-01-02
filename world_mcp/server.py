"""Real runnable FastMCP server for World-MCP v2.

Exposes 27 spatial, generative, validation, rendering, zero-context critic,
and multi-format export tools over stdio or streamable HTTP.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastmcp import FastMCP

from .architecture import list_kits as _list_kits
from .bluemap_engine import capture_bluemap_screenshots, render_bluemap_world
from .blockstate_solver import solve_blockstates as _solve_blockstates
from .codecs import (
    export_anvil_world,
    export_litematic,
    export_sponge_v2,
    export_sponge_v3,
    export_vanilla_nbt,
    import_schematic as _import_schematic,
    verify_export_roundtrip,
)
from .critic import prepare_critic_package, record_critic_verdict
from .linter import lint_world as _lint_world
from .registry import get_registry
from .renderer import (
    render_ortho_contact_sheet,
    render_player_pov_sheet,
    render_topdown_relief,
    render_yslice_sheet,
)
from .sandbox import exec_build_script as _exec_build_script
from .sparse_world import Marker, SparseWorld, Zone
from .terrain import generate_macro_terrain, splat_terrain_to_world

mcp = FastMCP("world-mcp")

_WORLDS: Dict[str, SparseWorld] = {}
_ACTIVE_WORLD: Optional[str] = None


def _get_world(world_id: Optional[str] = None) -> SparseWorld:
    wid = world_id or _ACTIVE_WORLD
    if wid is None or wid not in _WORLDS:
        raise ValueError(f"World '{wid}' does not exist. Call world_create first.")
    return _WORLDS[wid]


# ---------------------------------------------------------------------
# Lifecycle & Transactional Layers
# ---------------------------------------------------------------------
@mcp.tool()
def world_create(
    name: str = "world",
    size_x: int = 1024,
    size_y: int = 256,
    size_z: int = 1024,
    target_version: str = "26.3",
    default_biome: str = "minecraft:meadow",
) -> Dict[str, Any]:
    """Create a new sparse 16³ paletted Minecraft world session."""
    global _ACTIVE_WORLD
    w = SparseWorld(
        name=name,
        size_x=size_x,
        size_y=size_y,
        size_z=size_z,
        target_version=target_version,
        default_biome=default_biome,
    )
    _WORLDS[name] = w
    _ACTIVE_WORLD = name
    return w.summary()


@mcp.tool()
def world_summary(world_id: Optional[str] = None) -> Dict[str, Any]:
    """Return bounds, chunk/RAM telemetry, markers, zones, and committed layers."""
    return _get_world(world_id).summary()


@mcp.tool()
def layer_begin(name: str, world_id: Optional[str] = None) -> Dict[str, Any]:
    """Start a copy-on-write transactional layer snapshot."""
    return {"active_layer": _get_world(world_id).begin_layer(name)}


@mcp.tool()
def layer_commit(world_id: Optional[str] = None) -> Dict[str, Any]:
    """Commit the active layer transaction to the undo stack."""
    return _get_world(world_id).commit_layer()


@mcp.tool()
def layer_rollback(world_id: Optional[str] = None) -> Dict[str, Any]:
    """Roll back the active uncommitted layer transaction cleanly."""
    return _get_world(world_id).rollback_layer()


@mcp.tool()
def world_undo(world_id: Optional[str] = None) -> Dict[str, Any]:
    """Undo the most recently committed layer transaction."""
    return _get_world(world_id).undo()


@mcp.tool()
def world_redo(world_id: Optional[str] = None) -> Dict[str, Any]:
    """Redo the most recently undone layer transaction."""
    return _get_world(world_id).redo()


# ---------------------------------------------------------------------
# Spatial Memory & Queries
# ---------------------------------------------------------------------
@mcp.tool()
def sample_terrain(
    x0: int,
    z0: int,
    x1: int,
    z1: int,
    step: int = 8,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Sample heights and dominant surface materials over a region."""
    return _get_world(world_id).sample_terrain(x0, z0, x1, z1, step=step)


@mcp.tool()
def raycast(
    ox: float,
    oy: float,
    oz: float,
    dx: float,
    dy: float,
    dz: float,
    max_dist: float = 128.0,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Cast a ray to measure sightlines or hit the first solid block."""
    return _get_world(world_id).raycast((ox, oy, oz), (dx, dy, dz), max_dist=max_dist)


@mcp.tool()
def find_ground(x: int, z: int, ignore_foliage: bool = True, world_id: Optional[str] = None) -> Dict[str, Any]:
    """Find highest solid ground Y coordinate at (x, z)."""
    w = _get_world(world_id)
    gy = w.find_ground(x, z, ignore_foliage=ignore_foliage)
    return {"x": x, "z": z, "ground_y": gy, "block": w.get(x, gy, z) if gy is not None else "minecraft:air"}


@mcp.tool()
def check_clearance(x: int, y: int, z: int, radius: int = 1, height: int = 2, world_id: Optional[str] = None) -> Dict[str, Any]:
    """Verify player clearance/headspace around (x, y, z)."""
    return _get_world(world_id).check_clearance(x, y, z, radius=radius, height=height)


@mcp.tool()
def check_overlaps(
    x0: int,
    y0: int,
    z0: int,
    x1: int,
    y1: int,
    z1: int,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Check zone overlaps and existing non-air blocks inside a bounding box."""
    return _get_world(world_id).check_overlaps(x0, y0, z0, x1, y1, z1)


@mcp.tool()
def query_blocks(
    query: str = "",
    shape: Optional[str] = None,
    color_hex: Optional[str] = None,
    target_version: str = "26.3",
    limit: int = 20,
) -> List[Dict[str, Any]]:
    """Query the authoritative MC 26.3 block registry by name, shape, or perceptual Oklab color."""
    return get_registry().query_blocks(query=query, shape=shape, color_hex=color_hex, target_version=target_version, limit=limit)


@mcp.tool()
def build_palette_ramp(
    start_block: str,
    end_block: str,
    steps: int = 5,
    target_version: str = "26.3",
) -> List[str]:
    """Build a perceptual Oklab gradient ramp of blocks between start_block and end_block."""
    return get_registry().build_oklab_ramp(start_block, end_block, steps=steps, target_version=target_version)


@mcp.tool()
def register_zone(
    name: str,
    kind: str,
    x0: int,
    y0: int,
    z0: int,
    x1: int,
    y1: int,
    z1: int,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Register a named bounding-box semantic zone in the world scene graph."""
    w = _get_world(world_id)
    zone: Zone = w.add_zone(name=name, kind=kind, bbox=(x0, y0, z0, x1, y1, z1))
    return zone.to_dict()


@mcp.tool()
def list_kits() -> List[Dict[str, str]]:
    """List reusable parametric studio architecture & prop kits."""
    return _list_kits()


@mcp.tool()
def place_marker(
    name: str,
    kind: str,
    x: int,
    y: int,
    z: int,
    anchor_mode: str = "standing_air",
    facing_yaw: float = 0.0,
    min_clearance_radius: float = 0.0,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Add a validated semantic marker (enforces standing_air & PvP pad separation)."""
    w = _get_world(world_id)
    return w.add_marker(
        Marker(
            name=name,
            kind=kind,
            pos=(x, y, z),
            anchor_mode=anchor_mode,
            facing_yaw=facing_yaw,
            min_clearance_radius=min_clearance_radius,
        ),
        validate=True,
    )


# ---------------------------------------------------------------------
# Generation & Authoring
# ---------------------------------------------------------------------
@mcp.tool()
def generate_terrain(
    seed: int = 2026,
    base_y: int = 64,
    water_level: int = 62,
    ridge_height: float = 95.0,
    erosion_iters: int = 6,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate geological eroded macro terrain with tectonic ridges and slope-based strata."""
    w = _get_world(world_id)
    w.begin_layer("macro_terrain")
    td = generate_macro_terrain(
        w,
        seed=seed,
        base_y=base_y,
        water_level=water_level,
        ridge_height=ridge_height,
        erosion_iters=erosion_iters,
    )
    written = splat_terrain_to_world(w, td, seed=seed)
    tx = w.commit_layer()
    return {"blocks_written": written, "min_h": round(float(td.heights.min()), 1), "max_h": round(float(td.heights.max()), 1), **tx}


@mcp.tool()
def exec_build_script(
    code: str,
    layer_name: str = "dsl_script",
    seed: int = 42,
    auto_solve: bool = True,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute a sandboxed, transactional Build-DSL Python script against world/terrain/arch/organics/painter."""
    return _exec_build_script(_get_world(world_id), code, layer_name=layer_name, seed=seed, auto_solve_blockstates=auto_solve)


@mcp.tool()
def solve_blockstates(
    bbox: Optional[List[int]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, int]:
    """Run Java-parity blockstate solver (stairs canTakeShape, walls, fences, panes, lanterns) and compact palettes."""
    bb = tuple(bbox) if bbox and len(bbox) == 6 else None
    return _solve_blockstates(_get_world(world_id), bbox=bb, compact=True)  # type: ignore


# ---------------------------------------------------------------------
# QA, Rendering, Side-Judge Critic & Export
# ---------------------------------------------------------------------
@mcp.tool()
def lint_world(
    focus_bbox: Optional[List[int]] = None,
    enclosure_checks: Optional[List[Dict[str, Any]]] = None,
    high_ground_checks: Optional[List[Dict[str, Any]]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Run unbypassable 3D flood-fill enclosure, high-ground, attachment, marker, cohesion & palette linter."""
    bb = tuple(focus_bbox) if focus_bbox and len(focus_bbox) == 6 else None
    return _lint_world(
        _get_world(world_id),
        focus_bbox=bb,  # type: ignore
        enclosure_checks=enclosure_checks,
        high_ground_checks=high_ground_checks,
    )


@mcp.tool()
def render_views(
    output_dir: str,
    focus_bbox: Optional[List[int]] = None,
    pov_markers: Optional[List[str]] = None,
    yslices: Optional[List[int]] = None,
    engine: str = "software",
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Render top-down relief, 2×2 NE/NW/SW/SE ortho, player eye-level POV, and solid Y-slice PNGs.

    Set engine='bluemap' to render via real BlueMap v5.31 3D engine + Playwright Chromium.
    """
    w = _get_world(world_id)
    if engine == "bluemap":
        return render_bluemap(output_dir=output_dir, world_id=world_id)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    results = {"topdown": render_topdown_relief(w, out / "topdown.png")}
    if focus_bbox and len(focus_bbox) == 6:
        bb = tuple(int(x) for x in focus_bbox)
        results["ortho"] = render_ortho_contact_sheet(w, bb, out / "ortho_sheet.png", title=w.name)  # type: ignore
        if yslices:
            results["yslice"] = render_yslice_sheet(w, bb, yslices, out / "yslice_sheet.png", title=w.name)  # type: ignore
    if pov_markers:
        results["pov"] = render_player_pov_sheet(w, pov_markers, out / "pov_sheet.png")
    return results


@mcp.tool()
def render_bluemap(
    output_dir: str,
    map_id: str = "world",
    capture_views: Optional[List[Dict[str, Any]]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Export active world to .mca with baked lighting, render via real BlueMap v5.31 CLI, and optionally screenshot via Playwright."""
    w = _get_world(world_id)
    out = Path(output_dir)
    world_dir = out / "_mca_world"
    export_anvil_world(w, world_dir, bake_lighting=True)
    m = w.markers.get("Main_Spawn")
    spawn_pos = m.pos if m else None
    markers = [mk.to_dict() for mk in w.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=world_dir,
        out_dir=out / "bluemap",
        map_id=map_id,
        spawn_pos=spawn_pos,
        markers=markers,
        mc_version=w.target_version,
        force_render=True,
    )
    if capture_views and bm_res.get("ok"):
        bm_res["screenshots"] = capture_bluemap_screenshots(
            web_dir=bm_res["web_dir"],
            map_id=map_id,
            views=capture_views,
            out_dir=out / "bluemap_renders",
        )
    return bm_res


@mcp.tool()
def critic_prepare_package(
    brief: str,
    output_dir: str,
    focus_regions: Optional[List[Dict[str, Any]]] = None,
    pov_markers: Optional[List[str]] = None,
    use_bluemap: bool = False,
    bluemap_views: Optional[List[Dict[str, Any]]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Prepare a self-contained zero-context critic package (renders + lint + schema, zero chat history)."""
    return prepare_critic_package(
        _get_world(world_id),
        brief=brief,
        output_dir=output_dir,
        focus_regions=focus_regions,
        pov_markers=pov_markers,
        use_bluemap=use_bluemap,
        bluemap_views=bluemap_views,
    )


@mcp.tool()
def critic_record_verdict(verdict: Dict[str, Any], world_id: Optional[str] = None) -> Dict[str, Any]:
    """Validate and record a zero-context side-judge verdict JSON."""
    return record_critic_verdict(_get_world(world_id), verdict)


@mcp.tool()
def import_schematic(
    path: str,
    x: int = 0,
    y: int = 0,
    z: int = 0,
    yaw_deg: float = 0.0,
    skip_air: bool = True,
    layer_name: str = "import_schematic",
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Import a .schem (v2/v3), .litematic, or .nbt schematic into the world inside a transactional layer."""
    w = _get_world(world_id)
    w.begin_layer(layer_name)
    try:
        res = _import_schematic(w, path, origin=(x, y, z), yaw_deg=yaw_deg, skip_air=skip_air)
        tx = w.commit_layer()
        return {**res, **tx}
    except Exception:
        w.rollback_layer()
        raise


@mcp.tool()
def export_world(
    out_path: str,
    fmt: str = "anvil_mca",
    bbox: Optional[List[int]] = None,
    verify: bool = True,
    target_version: Optional[str] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Export world or bbox to anvil_mca / sponge_v3 / sponge_v2 / litematic / vanilla_nbt with optional SHA-256 round-trip verify."""
    w = _get_world(world_id)
    bb = tuple(int(x) for x in bbox) if bbox and len(bbox) == 6 else None
    if fmt == "anvil_mca":
        res = export_anvil_world(w, out_path)
    elif fmt == "sponge_v3":
        res = export_sponge_v3(w, out_path, bbox=bb)  # type: ignore
    elif fmt == "sponge_v2":
        res = export_sponge_v2(w, out_path, bbox=bb, target_version=target_version)  # type: ignore
    elif fmt == "litematic":
        res = export_litematic(w, out_path, bbox=bb)  # type: ignore
    elif fmt == "vanilla_nbt":
        res = export_vanilla_nbt(w, out_path, bbox=bb)  # type: ignore
    else:
        raise ValueError(f"Unsupported format: {fmt}")
    if verify:
        res["roundtrip_verify"] = verify_export_roundtrip(w, out_path, fmt, bbox=bb)  # type: ignore
    return res
