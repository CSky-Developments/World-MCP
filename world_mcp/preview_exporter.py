"""Honest, blockstate-preserving preview exporter for 1000×1000+ WebGL2 Preview Studio.

Fixes every flaw of the legacy prototype serializer:
  - Uses Uint16-safe integer coords (NO 255 cap!)
  - Preserves exact block identity, shape class (stair/slab/wall/fence/trapdoor/lantern/foliage/liquid/full),
    facing/half/type properties, and real MC 26.3 RGB color (NO collapsing dandelions to gold blocks!)
  - Exports a full 1024×1024 downsampled LOD Overview height+material mesh + base64 top-down minimap
  - Attaches REAL lint_world() and critic verdict reports (NEVER hardcoded 'pass'!)
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from .registry import parse_blockstate
from .renderer import _build_topdown_arrays
from .sparse_world import SparseWorld

_SHAPE_TO_CODE = {
    "full": 0,
    "slab": 1,
    "stair": 2,
    "wall": 3,
    "fence": 4,
    "pane_or_bars": 5,
    "trapdoor": 6,
    "door": 7,
    "lantern": 8,
    "chain": 9,
    "foliage_cross": 10,
    "leaves": 11,
    "liquid": 12,
    "crop": 13,
    "carpet": 14,
    "campfire": 15,
}
_FACING_CODE = {"north": 0, "east": 1, "south": 2, "west": 3}


def _pack_zone_voxels(
    world: SparseWorld,
    name: str,
    title: str,
    bbox: Tuple[int, int, int, int, int, int],
    lint_report: Optional[Dict[str, Any]] = None,
    max_voxels: int = 85_000,
) -> Dict[str, Any]:
    """Pack surface + accessible interior voxels with full shape/property fidelity."""
    x0, y0, z0, x1, y1, z1 = bbox
    reg = world.registry
    sx, sy_len, sz = x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1

    # Gather exposed voxels (skip deep fully-surrounded solid interior blocks for fast WebGL upload)
    palette: List[Dict[str, Any]] = []
    pal_map: Dict[str, int] = {}
    voxels: List[List[int]] = []  # [rx, ry, rz, pal_id]

    for (cx, cz), col in world.chunks.items():
        bx, bz = cx << 4, cz << 4
        if bx + 15 < x0 or bx > x1 or bz + 15 < z0 or bz > z1:
            continue
        lx0, lx1 = max(0, x0 - bx), min(16, x1 - bx + 1)
        lz0, lz1 = max(0, z0 - bz), min(16, z1 - bz + 1)
        for sy, sec in col.items():
            by = sy << 4
            if by + 15 < y0 or by > y1 or sec.non_air <= 0:
                continue
            ly0, ly1 = max(0, y0 - by), min(16, y1 - by + 1)
            arr = sec.blocks.reshape((16, 16, 16))
            pal = sec.palette
            pal_op = np.array([reg.is_full_opaque(s) for s in pal], dtype=bool)
            sub = arr[ly0:ly1, lz0:lz1, lx0:lx1]
            op_sub = pal_op[sub]
            exposed = sub != 0
            if op_sub.shape[0] > 2 and op_sub.shape[1] > 2 and op_sub.shape[2] > 2:
                interior = (
                    op_sub[:-2, 1:-1, 1:-1]
                    & op_sub[2:, 1:-1, 1:-1]
                    & op_sub[1:-1, :-2, 1:-1]
                    & op_sub[1:-1, 2:, 1:-1]
                    & op_sub[1:-1, 1:-1, :-2]
                    & op_sub[1:-1, 1:-1, 2:]
                )
                exposed[1:-1, 1:-1, 1:-1] &= ~interior
            ny, nz, nx = np.nonzero(exposed)
            for ry, rz, rx in zip(ny.tolist(), nz.tolist(), nx.tolist()):
                wx = bx + lx0 + rx
                wy = by + ly0 + ry
                wz = bz + lz0 + rz
                st = pal[int(sub[ry, rz, rx])]
                # Double-check cross-section edge exposure only for full opaque blocks on section borders
                if pal_op[int(sub[ry, rz, rx])] and (
                    rx == 0 or rx == (lx1 - lx0 - 1) or ry == 0 or ry == (ly1 - ly0 - 1) or rz == 0 or rz == (lz1 - lz0 - 1)
                ):
                    if (
                        reg.is_full_opaque(world.get(wx + 1, wy, wz))
                        and reg.is_full_opaque(world.get(wx - 1, wy, wz))
                        and reg.is_full_opaque(world.get(wx, wy + 1, wz))
                        and reg.is_full_opaque(world.get(wx, wy - 1, wz))
                        and reg.is_full_opaque(world.get(wx, wy, wz + 1))
                        and reg.is_full_opaque(world.get(wx, wy, wz - 1))
                    ):
                        continue
                pid = pal_map.get(st)
                if pid is None:
                    nm, props = parse_blockstate(st)
                    info = reg.get(nm)
                    sh = info.shape if info else "full"
                    if nm == "barrier":
                        continue
                    pid = len(palette)
                    palette.append({
                        "state": st,
                        "name": nm,
                        "shape": _SHAPE_TO_CODE.get(sh, 0),
                        "shape_name": sh,
                        "rgb": info.rgb if info else [150, 150, 150],
                        "facing": _FACING_CODE.get(props.get("facing", "north"), 0),
                        "half": 1 if (props.get("half") == "top" or props.get("type") == "top" or props.get("hanging") == "true") else 0,
                        "waterlogged": props.get("waterlogged") == "true",
                        "light": info.light_level if info else 0,
                    })
                    pal_map[st] = pid
                if len(voxels) < max_voxels:
                    voxels.append([wx - x0, wy - y0, wz - z0, pid])

    # Markers belonging to this zone
    markers = []
    for m in world.markers.values():
        mx, my, mz = m.pos
        if x0 <= mx <= x1 and y0 <= my <= y1 and z0 <= mz <= z1:
            markers.append({
                "name": m.name,
                "kind": m.kind,
                "pos": [mx - x0, my - y0, mz - z0],
                "world_pos": list(m.pos),
                "anchor_mode": m.anchor_mode,
                "yaw": m.facing_yaw,
            })

    return {
        "id": name,
        "title": title,
        "world_origin": [x0, y0, z0],
        "size": [sx, sy_len, sz],
        "palette": palette,
        "voxels": voxels,
        "voxel_count": len(voxels),
        "markers": markers,
        "lint": lint_report or {"status": "unchecked", "score": None, "issues": []},
    }


def export_world_preview_bundle(
    world: SparseWorld,
    out_js_path: str | Path,
    focus_zones: Sequence[Dict[str, Any]],
    lint_report: Optional[Dict[str, Any]] = None,
    overview_step: int = 8,
) -> Dict[str, Any]:
    """Export world_v2_data.js containing 1024×1024 LOD overview + clickable minimap + 1:1 focus zones."""
    # 1. Full 1024×1024 top-down minimap PNG (256×256 base64)
    full_bb = (world.min_x, world.min_y, world.min_z, world.max_x, world.max_y, world.max_z)
    rgb_full, heights_full, water_full = _build_topdown_arrays(world, full_bb, step=max(1, world.size_x // 256))
    im = Image.fromarray(rgb_full, mode="RGB").resize((256, 256), resample=Image.BILINEAR)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    minimap_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    # 2. Downsampled LOD Overview height+color grid (e.g. 128×128 for 1024×1024)
    step = max(1, int(overview_step))
    lod_rgb, lod_h, lod_w = _build_topdown_arrays(world, full_bb, step=step)
    lod_payload = {
        "step": step,
        "grid_w": int(lod_h.shape[1]),
        "grid_h": int(lod_h.shape[0]),
        "min_y": int(np.min(lod_h)),
        "max_y": int(np.max(lod_h)),
        "heights": np.rint(lod_h).astype(np.int32).ravel().tolist(),
        "colors": lod_rgb.reshape(-1, 3).tolist(),
        "water": lod_w.astype(np.uint8).ravel().tolist(),
    }

    # 3. 1:1 Blockstate-accurate focus zones
    zones_out = []
    for fz in focus_zones:
        zones_out.append(
            _pack_zone_voxels(
                world,
                name=fz["id"],
                title=fz["title"],
                bbox=tuple(int(v) for v in fz["bbox"]),  # type: ignore
                lint_report=fz.get("lint") or lint_report,
                max_voxels=fz.get("max_voxels", 80_000),
            )
        )

    payload = {
        "version": "2.0.0",
        "world_name": world.name,
        "target_version": world.target_version,
        "world_size": [world.size_x, world.size_y, world.size_z],
        "summary": world.summary(),
        "minimap_png_b64": minimap_b64,
        "lod_overview": lod_payload,
        "zones": zones_out,
        "all_markers": [m.to_dict() for m in world.markers.values()],
        "lint_report": lint_report or {"status": "unchecked", "score": None, "issues": []},
        "critic_verdicts": world.critic_verdicts,
    }

    out_p = Path(out_js_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text("window.WORLD_MCP_V2 = " + json.dumps(payload, separators=(",", ":")) + ";\n", encoding="utf-8")
    return {"path": str(out_p), "bytes": out_p.stat().st_size, "zones": len(zones_out), "lod_grid": [lod_payload["grid_w"], lod_payload["grid_h"]]}
