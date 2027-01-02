"""Real runnable FastMCP server for World-MCP v2.

Exposes 27 spatial, generative, validation, rendering, zero-context critic,
and multi-format export tools over stdio or streamable HTTP.
"""
from __future__ import annotations

from collections import OrderedDict
import hmac
import logging
import mimetypes
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from fastmcp import FastMCP
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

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

logger = logging.getLogger("world-mcp")

SERVICE_VERSION = "2.0.0"
MOUNT_PREFIX = "/build"
TOOL_COUNT = 27
KIT_COUNT = 21

mcp = FastMCP("world-mcp")

_WORLDS: "OrderedDict[str, SparseWorld]" = OrderedDict()
_ACTIVE_WORLD: Optional[str] = None
_WORLDS_LOCK = threading.RLock()


def _parse_positive_int(env_name: str, default: int) -> int:
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def is_public_mcp() -> bool:
    """Return True when WORLD_MCP_PUBLIC_MCP enables unauthenticated public access."""
    return os.environ.get("WORLD_MCP_PUBLIC_MCP", "").strip().lower() in ("1", "true", "yes", "on")


_JOB_SEMAPHORE = threading.Semaphore(_parse_positive_int("WORLD_MCP_MAX_CONCURRENT_JOBS", 1))

_ARTIFACT_MEDIA_TYPES: Dict[str, str] = {
    ".schem": "application/octet-stream",
    ".litematic": "application/octet-stream",
    ".nbt": "application/octet-stream",
    ".mca": "application/octet-stream",
    ".png": "image/png",
    ".json": "application/json",
    ".zip": "application/zip",
}


def get_max_worlds() -> int:
    """Return configured LRU world retention limit (default 3)."""
    return _parse_positive_int("WORLD_MCP_MAX_WORLDS", 3)


def get_exports_dir() -> Path:
    """Return the root directory permitted for HTTP artifact downloads."""
    configured = os.environ.get("WORLD_MCP_EXPORTS_DIR", "").strip()
    if configured:
        return Path(configured).resolve()
    container_data = Path("/app/data")
    if container_data.exists():
        return (container_data / "exports").resolve()
    return (Path.cwd() / "exports").resolve()


def _resolve_artifact_path(rel_path: str, exports_root: Optional[Path] = None) -> Tuple[Optional[Path], str]:
    """Resolve a requested artifact path strictly inside exports_root.

    Returns (resolved_path, error_status) where error_status is "" on success,
    "forbidden" on traversal/invalid path, or "not_found" when missing.
    """
    if not rel_path or "\x00" in rel_path:
        return None, "forbidden"
    if rel_path.startswith(("/", "\\")):
        return None, "forbidden"
    # Block Windows drive prefixes such as C:\foo even on POSIX parsers
    if len(rel_path) >= 2 and rel_path[1] == ":" and rel_path[0].isalpha():
        return None, "forbidden"
    parts = rel_path.replace("\\", "/").split("/")
    if any(part == ".." for part in parts):
        return None, "forbidden"

    root = (exports_root or get_exports_dir()).resolve()
    candidate = (root / rel_path).resolve()
    try:
        if not candidate.is_relative_to(root) or candidate == root:
            return None, "forbidden"
    except ValueError:
        return None, "forbidden"
    if not candidate.is_file():
        return None, "not_found"
    return candidate, ""


def _artifact_info_for_path(path_value: str | Path) -> Optional[Dict[str, str]]:
    """Build relative path and HTTP URL metadata if path lies inside exports_dir."""
    root = get_exports_dir()
    try:
        resolved = Path(path_value).resolve()
        if not resolved.is_relative_to(root) or resolved == root:
            return None
        rel = resolved.relative_to(root).as_posix()
    except (OSError, ValueError):
        return None
    base = os.environ.get("WORLD_MCP_PUBLIC_BASE_URL", "").strip().rstrip("/")
    quoted_rel = quote(rel, safe="/")
    url = f"{base}/artifacts/{quoted_rel}" if base else f"/artifacts/{quoted_rel}"
    return {"artifact_path": rel, "artifact_url": url}


def _extract_bearer_token(auth_header: Optional[str]) -> Optional[str]:
    if not auth_header:
        return None
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _is_authorized(auth_header: Optional[str]) -> bool:
    if is_public_mcp():
        return True
    expected = os.environ.get("WORLD_MCP_BEARER_TOKEN", "").strip()
    if not expected:
        return True
    provided = _extract_bearer_token(auth_header)
    if provided is None:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _get_header(scope: Scope, name: bytes) -> Optional[str]:
    target = name.lower()
    for k, v in scope.get("headers") or ():
        if k.lower() == target:
            return v.decode("latin-1")
    return None


def _build_discovery_payload() -> Dict[str, Any]:
    public_base = os.environ.get("WORLD_MCP_PUBLIC_BASE_URL", "").strip().rstrip("/")
    endpoint = public_base or f"https://mcp.csky.dev{MOUNT_PREFIX}"
    health_url = f"{public_base}/health" if public_base else f"{MOUNT_PREFIX}/health"
    return {
        "status": "ok",
        "service": "world-mcp",
        "version": SERVICE_VERSION,
        "mcp_endpoint": endpoint,
        "health": health_url,
        "tools": TOOL_COUNT,
        "kits": KIT_COUNT,
        "public": is_public_mcp(),
    }


def _rewrite_scope_path(scope: Scope, new_path: str) -> Scope:
    updated = dict(scope)
    updated["path"] = new_path
    updated["raw_path"] = new_path.encode("latin-1")
    return updated


class MountPathMiddleware:
    """Support public mounting at /build while keeping internal /mcp, /health, and /artifacts/* intact."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()

        # Health aliases: /health and /build/health
        if path in (f"{MOUNT_PREFIX}/health", "/health"):
            await self.app(_rewrite_scope_path(scope, "/health"), receive, send)
            return

        # Artifact download aliases: /build/artifacts/* -> /artifacts/*
        art_prefix = f"{MOUNT_PREFIX}/artifacts/"
        if path.startswith(art_prefix):
            suffix = path[len(MOUNT_PREFIX) :]
            await self.app(_rewrite_scope_path(scope, suffix), receive, send)
            return
        if path == f"{MOUNT_PREFIX}/artifacts":
            await self.app(_rewrite_scope_path(scope, "/artifacts"), receive, send)
            return

        # MCP transport paths: /build, /build/, /build/mcp, /mcp, /
        if path in (MOUNT_PREFIX, f"{MOUNT_PREFIX}/", f"{MOUNT_PREFIX}/mcp", "/mcp", "/"):
            accept = (_get_header(scope, b"accept") or "").lower()
            session_id = _get_header(scope, b"mcp-session-id")
            is_sse_or_session = ("text/event-stream" in accept) or bool(session_id)

            if method in ("GET", "HEAD") and not is_sse_or_session:
                payload = _build_discovery_payload()
                resp = JSONResponse(payload, status_code=200)
                await resp(scope, receive, send)
                return

            if method in ("POST", "DELETE", "GET", "HEAD"):
                await self.app(_rewrite_scope_path(scope, "/mcp"), receive, send)
                return

        await self.app(scope, receive, send)


class BearerAuthMiddleware:
    """Pure ASGI middleware enforcing Bearer auth on /mcp and /artifacts/* when not public."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        # Always keep /health public
        if path in ("/health", f"{MOUNT_PREFIX}/health") and method in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return

        # Public mode permits unauthenticated requests while still accepting Bearer headers
        if is_public_mcp():
            await self.app(scope, receive, send)
            return

        protected = (
            path == "/mcp"
            or path.startswith("/mcp/")
            or path == "/artifacts"
            or path.startswith("/artifacts/")
        )
        if protected:
            auth_header = _get_header(scope, b"authorization")
            if not _is_authorized(auth_header):
                resp = JSONResponse(
                    {"ok": False, "error": "Unauthorized"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await resp(scope, receive, send)
                return

        await self.app(scope, receive, send)


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> Response:
    """Public liveness/readiness endpoint for Docker and reverse proxy healthchecks."""
    with _WORLDS_LOCK:
        world_count = len(_WORLDS)
    return JSONResponse({"status": "ok", "ok": True, "service": "world-mcp", "worlds": world_count})


@mcp.custom_route("/artifacts/{path:path}", methods=["GET"])
async def download_artifact(request: Request) -> Response:
    """Serve exported schematics, worlds, and PNG renders strictly under exports_dir."""
    if not _is_authorized(request.headers.get("authorization")):
        return JSONResponse(
            {"ok": False, "error": "Unauthorized"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
    rel_path = request.path_params.get("path", "")
    target, err = _resolve_artifact_path(rel_path)
    if err == "forbidden":
        return JSONResponse({"ok": False, "error": "Forbidden"}, status_code=403)
    if err == "not_found" or target is None:
        return JSONResponse({"ok": False, "error": "Artifact not found"}, status_code=404)
    media_type = _ARTIFACT_MEDIA_TYPES.get(target.suffix.lower())
    if media_type is None:
        guessed, _ = mimetypes.guess_type(str(target))
        media_type = guessed or "application/octet-stream"
    return FileResponse(target, media_type=media_type)


def build_http_app():
    """Build the FastMCP streamable-http ASGI app with CORS, /build mounting, and auth middleware."""
    return mcp.http_app(
        transport="streamable-http",
        middleware=[
            Middleware(
                CORSMiddleware,
                allow_origins=["*"],
                allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
                allow_headers=["*"],
                expose_headers=["Mcp-Session-Id"],
            ),
            Middleware(MountPathMiddleware),
            Middleware(BearerAuthMiddleware),
        ],
    )


def get_world_ids() -> List[str]:
    """Return in-memory world IDs ordered from least-recently to most-recently used."""
    with _WORLDS_LOCK:
        return list(_WORLDS.keys())


def _get_world(world_id: Optional[str] = None) -> SparseWorld:
    with _WORLDS_LOCK:
        wid = world_id or _ACTIVE_WORLD
        if wid is None or wid not in _WORLDS:
            raise ValueError(f"World '{wid}' does not exist. Call world_create first.")
        _WORLDS.move_to_end(wid)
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
    evicted: List[str] = []
    with _WORLDS_LOCK:
        _WORLDS[name] = w
        _WORLDS.move_to_end(name)
        limit = get_max_worlds()
        while len(_WORLDS) > limit:
            old_name, _ = _WORLDS.popitem(last=False)
            evicted.append(old_name)
        _ACTIVE_WORLD = name
    if evicted:
        logger.info("Evicted LRU world(s): %s", ", ".join(evicted))
    summary = w.summary()
    if evicted:
        summary["evicted_worlds"] = evicted
    return summary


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
    with _JOB_SEMAPHORE:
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
    with _JOB_SEMAPHORE:
        return _exec_build_script(_get_world(world_id), code, layer_name=layer_name, seed=seed, auto_solve_blockstates=auto_solve)


@mcp.tool()
def solve_blockstates(
    bbox: Optional[List[int]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, int]:
    """Run Java-parity blockstate solver (stairs canTakeShape, walls, fences, panes, lanterns) and compact palettes."""
    with _JOB_SEMAPHORE:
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
    with _JOB_SEMAPHORE:
        bb = tuple(focus_bbox) if focus_bbox and len(focus_bbox) == 6 else None
        return _lint_world(
            _get_world(world_id),
            focus_bbox=bb,  # type: ignore
            enclosure_checks=enclosure_checks,
            high_ground_checks=high_ground_checks,
        )


def _render_bluemap_impl(
    output_dir: str,
    map_id: str = "world",
    capture_views: Optional[List[Dict[str, Any]]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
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
    with _JOB_SEMAPHORE:
        w = _get_world(world_id)
        if engine == "bluemap":
            return _render_bluemap_impl(output_dir=output_dir, world_id=world_id)
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        results: Dict[str, Any] = {"topdown": render_topdown_relief(w, out / "topdown.png")}
        if focus_bbox and len(focus_bbox) == 6:
            bb = tuple(int(x) for x in focus_bbox)
            results["ortho"] = render_ortho_contact_sheet(w, bb, out / "ortho_sheet.png", title=w.name)  # type: ignore
            if yslices:
                results["yslice"] = render_yslice_sheet(w, bb, yslices, out / "yslice_sheet.png", title=w.name)  # type: ignore
        if pov_markers:
            results["pov"] = render_player_pov_sheet(w, pov_markers, out / "pov_sheet.png")
        artifact_urls: Dict[str, str] = {}
        for key, value in list(results.items()):
            candidate_path = value.get("path") if isinstance(value, dict) else value
            if isinstance(candidate_path, str):
                info = _artifact_info_for_path(candidate_path)
                if info is not None:
                    artifact_urls[key] = info["artifact_url"]
                    if isinstance(value, dict):
                        value.update(info)
        if artifact_urls:
            results["artifact_urls"] = artifact_urls
        return results


@mcp.tool()
def render_bluemap(
    output_dir: str,
    map_id: str = "world",
    capture_views: Optional[List[Dict[str, Any]]] = None,
    world_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Export active world to .mca with baked lighting, render via real BlueMap v5.31 CLI, and optionally screenshot via Playwright."""
    with _JOB_SEMAPHORE:
        return _render_bluemap_impl(
            output_dir=output_dir,
            map_id=map_id,
            capture_views=capture_views,
            world_id=world_id,
        )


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
    with _JOB_SEMAPHORE:
        res = prepare_critic_package(
            _get_world(world_id),
            brief=brief,
            output_dir=output_dir,
            focus_regions=focus_regions,
            pov_markers=pov_markers,
            use_bluemap=use_bluemap,
            bluemap_views=bluemap_views,
        )
        pkg_path = res.get("package_path")
        if isinstance(pkg_path, str):
            info = _artifact_info_for_path(pkg_path)
            if info is not None:
                res.update(info)
        return res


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
    with _JOB_SEMAPHORE:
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
    with _JOB_SEMAPHORE:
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
        exported_path = res.get("path") or out_path
        if Path(exported_path).is_file():
            info = _artifact_info_for_path(exported_path)
            if info is not None:
                res.update(info)
        return res
