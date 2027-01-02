"""Zero-context side-judge critic package builder & verdict validator.

Generates an unbiased critic bundle containing ONLY rendered PNG views,
quantitative lint metrics, original user brief, and strict JSON verdict schema —
zero builder conversation history.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .linter import lint_world
from .renderer import (
    render_ortho_contact_sheet,
    render_player_pov_sheet,
    render_topdown_relief,
    render_yslice_sheet,
)
from .sparse_world import SparseWorld

VERDICT_SCHEMA = {
    "overall_score": "int 0-100",
    "pass_gate": "bool (true ONLY if no P0/P1 defects and overall_score >= 80)",
    "dimensions": {
        "scale_and_composition": "int 0-10",
        "organic_asymmetry": "int 0-10",
        "terrain_geology": "int 0-10",
        "architecture_depth": "int 0-10",
        "palette_cohesion": "int 0-10",
        "gameplay_and_pvp_balance": "int 0-10",
    },
    "defects": [
        {
            "id": "D1",
            "severity": "P0 | P1 | P2",
            "region": "region_name",
            "bbox": "[x0,y0,z0,x1,y1,z1]",
            "defect_type": "symmetry | boxy | floating | leak | confetti | scale | sightline | relief",
            "fix_instruction": "concrete localized repair instruction",
        }
    ],
}


def prepare_critic_package(
    world: SparseWorld,
    brief: str,
    output_dir: str | Path,
    focus_regions: Optional[List[Dict[str, Any]]] = None,
    pov_markers: Optional[Sequence[str]] = None,
    enclosure_checks: Optional[List[Dict[str, Any]]] = None,
    high_ground_checks: Optional[List[Dict[str, Any]]] = None,
    reachability_pairs: Optional[List[Tuple[str, str]]] = None,
    use_bluemap: bool = False,
    bluemap_views: Optional[List[Dict[str, Any]]] = None,
    bluemap_map_id: str = "world",
) -> Dict[str, Any]:
    """Render all contact sheets, run linter, and emit self-contained zero-context judge JSON."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    renders: List[Dict[str, Any]] = []

    top_path = out / "01_world_topdown_relief.png"
    res = render_topdown_relief(world, top_path)
    renders.append({"kind": "topdown_relief", **res})

    for idx, reg in enumerate(focus_regions or [], start=1):
        name = reg["name"]
        bbox = tuple(int(v) for v in reg["bbox"])
        ortho_p = out / f"{idx+1:02d}_{name}_ortho_sheet.png"
        ores = render_ortho_contact_sheet(world, bbox, ortho_p, title=name)
        renders.append({"kind": "ortho_contact_sheet", "region": name, "bbox": list(bbox), **ores})
        if reg.get("yslices"):
            ys_p = out / f"{idx+1:02d}_{name}_yslice_sheet.png"
            yres = render_yslice_sheet(world, bbox, reg["yslices"], ys_p, title=name)
            renders.append({"kind": "yslice_sheet", "region": name, "bbox": list(bbox), **yres})

    if pov_markers:
        pov_p = out / "99_player_pov_sheet.png"
        pres = render_player_pov_sheet(world, pov_markers, pov_p)
        renders.append({"kind": "player_pov_sheet", "markers": list(pov_markers), **pres})

    bluemap_summary: Optional[Dict[str, Any]] = None
    bluemap_ok: Optional[bool] = None
    if use_bluemap:
        from .bluemap_engine import (
            build_default_bluemap_views,
            capture_bluemap_screenshots,
            render_bluemap_world,
        )
        from .codecs import export_anvil_world

        spawn_marker = world.markers.get("Main_Spawn")
        spawn_pos: Optional[Tuple[int, int, int]] = (
            tuple(int(v) for v in spawn_marker.pos) if spawn_marker is not None else None  # type: ignore[assignment]
        )
        mca_dir = out / "_bluemap_mca"
        export_anvil_world(world, mca_dir, spawn_pos=spawn_pos, bake_lighting=True)
        bm_res = render_bluemap_world(
            world_dir=mca_dir,
            out_dir=out / "bluemap",
            map_id=bluemap_map_id,
            spawn_pos=spawn_pos,
            markers=[m.to_dict() for m in world.markers.values()],
            mc_version=world.target_version,
            force_render=True,
        )
        console_errors: List[str] = []
        bluemap_ok = False
        if bm_res.get("ok"):
            views = (
                list(bluemap_views)
                if bluemap_views
                else build_default_bluemap_views(
                    world.active_bbox() or (0, 0, 0, 64, 64, 64),
                    spawn_pos=spawn_pos,
                )
            )
            cap_res = capture_bluemap_screenshots(
                web_dir=bm_res["web_dir"],
                map_id=bluemap_map_id,
                views=views,
                out_dir=out / "bluemap_views",
            )
            for entry in cap_res.get("captured", []):
                renders.append({"kind": "bluemap_3d", **entry})
            console_errors = list(cap_res.get("console_errors", []))
            bluemap_ok = bool(cap_res.get("ok", False))
        bluemap_summary = {
            "ok": bool(bm_res.get("ok", False)),
            "elapsed_s": bm_res.get("elapsed_s"),
            "prbm_tiles": bm_res.get("prbm_tiles", 0),
            "console_errors": console_errors,
        }

    # Run unbypassable lint across ALL focus regions (no blind spots!)
    lint_report = lint_world(
        world,
        focus_bbox=tuple(focus_regions[0]["bbox"]) if focus_regions else None,
        enclosure_checks=enclosure_checks,
        high_ground_checks=high_ground_checks,
        reachability_pairs=reachability_pairs,
    )
    extra_issues = []
    if focus_regions and len(focus_regions) > 1:
        from .linter import check_attachments_and_gravity
        for reg in focus_regions[1:]:
            bb = tuple(int(v) for v in reg["bbox"])
            for iss in check_attachments_and_gravity(world, bb):
                extra_issues.append({
                    "code": iss.code, "severity": iss.severity, "message": f"[{reg['name']}] {iss.message}",
                    "bbox": iss.bbox, "count": iss.count, "fix_hint": iss.fix_hint,
                })
    if extra_issues:
        lint_report["issues"].extend(extra_issues)
        p0 = sum(1 for i in lint_report["issues"] if i["severity"] == "P0")
        p1 = sum(1 for i in lint_report["issues"] if i["severity"] == "P1")
        p2 = sum(1 for i in lint_report["issues"] if i["severity"] == "P2")
        lint_report["counts"] = {"P0": p0, "P1": p1, "P2": p2, "total": len(lint_report["issues"])}
        lint_report["score"] = max(0, 100 - p0 * 25 - p1 * 10 - p2 * 2)
        lint_report["status"] = "pass" if (p0 == 0 and p1 == 0) else ("warn" if p0 == 0 else "fail")

    package = {
        "package_version": "2.0",
        "created_at": int(time.time()),
        "world_summary": world.summary(),
        "original_brief": brief,
        "renders": renders,
        "lint_report": lint_report,
        "verdict_schema": VERDICT_SCHEMA,
        "judge_instructions": (
            "You are a zero-context Minecraft studio critic. Inspect ONLY the PNG renders "
            "and lint metrics in this package against original_brief. Score honestly with "
            "zero bias toward the builder. Flag any boxy/symmetric silhouettes, checkerboard "
            "patterns, lollipop trees, floating props, perimeter leaks, or poor sightlines "
            "with exact localized bboxes and concrete fix instructions."
        ),
    }
    if use_bluemap and bluemap_summary is not None:
        package["bluemap_summary"] = bluemap_summary
    pkg_path = out / "critic_package.json"
    pkg_path.write_text(json.dumps(package, indent=2), encoding="utf-8")
    result: Dict[str, Any] = {
        "package_path": str(pkg_path),
        "renders": renders,
        "lint_status": lint_report["status"],
        "lint_score": lint_report["score"],
    }
    if use_bluemap:
        result["bluemap_ok"] = bool(bluemap_ok)
    return result


def record_critic_verdict(world: SparseWorld, verdict: Dict[str, Any]) -> Dict[str, Any]:
    required = ("overall_score", "pass_gate", "defects")
    missing = [k for k in required if k not in verdict]
    if missing:
        return {"recorded": False, "error": f"Verdict missing required keys: {missing}"}
    p0_p1 = sum(1 for d in verdict.get("defects", []) if d.get("severity") in ("P0", "P1"))
    # Enforce honesty: pass_gate cannot be true if P0/P1 defects remain
    clean = dict(verdict)
    if p0_p1 > 0:
        clean["pass_gate"] = False
    clean["recorded_at"] = int(time.time())
    world.critic_verdicts.append(clean)
    return {
        "recorded": True,
        "verdict_index": len(world.critic_verdicts) - 1,
        "pass_gate": bool(clean["pass_gate"]),
        "overall_score": clean["overall_score"],
        "open_p0_p1": p0_p1,
    }
