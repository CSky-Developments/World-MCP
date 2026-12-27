"""Compile, verify, export, and render the Private Survival SMP Spawn via real BlueMap v5.31.

Orchestrates the 3 parallel-authored modules in scripts/smp_spawn/:
  - part_landscape.py     (rolling survival meadow, paths, small custom trees, bushes, flowers)
  - part_platform.py      (~35×35 open platform, octagonal centerpiece, arrival signage & lighting)
  - part_npc_and_afk.py   (~17×10 open timber NPC pavilion w/ 5 pads + lowered 17×17 AFK Pit)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.smp_spawn.part_landscape import build_landscape_base, build_landscaping_decor
from scripts.smp_spawn.part_npc_and_afk import build_afk_pit, build_npc_area
from scripts.smp_spawn.part_platform import build_main_platform
from world_mcp.bluemap_engine import capture_bluemap_screenshots, render_bluemap_world
from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.codecs import (
    export_anvil_world,
    export_litematic,
    export_sponge_v3,
    export_vanilla_nbt,
    verify_export_roundtrip,
)
from world_mcp.linter import lint_world
from world_mcp.material_painter import MaterialPainter
from world_mcp.sparse_world import SparseWorld


def main() -> None:
    t0 = time.perf_counter()
    print("[1/6] Creating 128×128×128 sparse world (MC 26.3, meadow)...")
    world = SparseWorld(
        name="private_smp_spawn",
        size_x=128,
        size_y=128,
        size_z=128,
        target_version="26.3",
        default_biome="minecraft:meadow",
    )
    painter = MaterialPainter(world.registry, seed=1337)

    print("[2/6] Building layered spawn components (landscape -> platform -> NPC -> AFK -> decor)...")
    world.begin_layer("landscape_base")
    land_info = build_landscape_base(world, painter)
    world.commit_layer()

    world.begin_layer("main_platform")
    plat_info = build_main_platform(world, painter)
    world.commit_layer()

    world.begin_layer("npc_area")
    npc_info = build_npc_area(world, painter)
    world.commit_layer()

    world.begin_layer("afk_pit")
    afk_info = build_afk_pit(world, painter)
    world.commit_layer()

    world.begin_layer("landscaping_decor")
    decor_info = build_landscaping_decor(world, painter)
    world.commit_layer()

    print(f"      Landscape: {land_info}")
    print(f"      Platform:  {plat_info}")
    print(f"      NPC Area:  {npc_info}")
    print(f"      AFK Pit:   {afk_info}")
    print(f"      Decor:     {decor_info}")

    print("[3/6] Solving Java-parity blockstates & compacting palettes...")
    solve_stats = solve_blockstates(world, compact=True)
    print(f"      Solver stats: {solve_stats}")

    print("[4/6] Running unbypassable linter (markers, attachments, cohesion, A* reachability)...")
    reachability = [
        ("Main_Spawn", "NPC_1"),
        ("Main_Spawn", "NPC_2"),
        ("Main_Spawn", "NPC_3"),
        ("Main_Spawn", "NPC_4"),
        ("Main_Spawn", "NPC_5"),
        ("Main_Spawn", "AFK_Pit"),
    ]
    focus_bb = (26, 56, 30, 86, 84, 86)
    lint_report = lint_world(
        world,
        focus_bbox=focus_bb,
        reachability_pairs=reachability,
        check_cohesion=True,
    )
    print(f"      Lint: status={lint_report['status']} score={lint_report['score']} counts={lint_report['counts']}")
    print(f"      Cohesion: {lint_report['cohesion_metrics']}")
    if lint_report["issues"]:
        for iss in lint_report["issues"]:
            print(f"        [{iss['severity']}] {iss['code']}: {iss['message']}")

    print("[5/6] Exporting playable MC 26.3 Anvil .mca world + schematics + SHA-256 verification...")
    exports_dir = ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    world_dir = exports_dir / "smp_spawn_world"
    spawn_bb = (20, 52, 24, 96, 92, 96)

    # First verify exact SHA-256 round-trip on the pure 128x128 spawn world
    mca_res = export_anvil_world(world, world_dir, spawn_pos=(64, 65, 76), min_y=-64, world_height=384, bake_lighting=True)
    schem_p = exports_dir / "smp_spawn.schem"
    lite_p = exports_dir / "smp_spawn.litematic"
    nbt_p = exports_dir / "smp_spawn.nbt"
    export_sponge_v3(world, schem_p, bbox=spawn_bb)
    export_litematic(world, lite_p, bbox=spawn_bb)
    export_vanilla_nbt(world, nbt_p, bbox=spawn_bb)

    rt = {
        "anvil_mca": verify_export_roundtrip(world, world_dir, "anvil_mca", bbox=world.active_bbox())["ok"],
        "sponge_v3": verify_export_roundtrip(world, schem_p, "sponge_v3", bbox=spawn_bb)["ok"],
        "litematic": verify_export_roundtrip(world, lite_p, "litematic", bbox=spawn_bb)["ok"],
        "vanilla_nbt": verify_export_roundtrip(world, nbt_p, "vanilla_nbt", bbox=spawn_bb)["ok"],
    }
    print(f"      Anvil: {mca_res['chunks_written']} chunks ({mca_res['layout']}) | SHA-256 round-trip: {rt}")

    # Build padded BlueMap render copy (+16-block meadow rim on all 4 sides) so ALL 128x128 tiles render in crisp HIRES .prbm!
    bm_world = SparseWorld(name="private_smp_spawn_bm", size_x=160, size_y=128, size_z=160, min_x=-16, min_y=0, min_z=-16, target_version="26.3", default_biome="minecraft:meadow")
    bm_world.fill_box(-16, 0, -16, 143, 60, 143, "minecraft:stone")
    bm_world.fill_box(-16, 61, -16, 143, 62, 143, "minecraft:dirt")
    bm_world.fill_box(-16, 63, -16, 143, 63, 143, "minecraft:grass_block")
    # Clear core 0..127 completely before copying non-air voxels so lowered AFK pit stays carved!
    bm_world.fill_box(0, 0, 0, 127, 127, 127, "minecraft:air")
    for wx, wy, wz, st in world.iter_region_voxels((0, 0, 0, 127, 127, 127)):
        bm_world.set(wx, wy, wz, st, allow_oob=True)
    # Match outer rim skirt to actual border ground height cleanly
    for z in range(128):
        gy_w = world.find_ground(0, z, ignore_foliage=True) or 63
        gy_e = world.find_ground(127, z, ignore_foliage=True) or 63
        bm_world.fill_box(-16, 0, z, -1, gy_w - 1, z, "minecraft:dirt")
        bm_world.fill_box(-16, gy_w, z, -1, gy_w, z, "minecraft:grass_block")
        bm_world.fill_box(-16, gy_w + 1, z, -1, 70, z, "minecraft:air")
        bm_world.fill_box(128, 0, z, 143, gy_e - 1, z, "minecraft:dirt")
        bm_world.fill_box(128, gy_e, z, 143, gy_e, z, "minecraft:grass_block")
        bm_world.fill_box(128, gy_e + 1, z, 143, 70, z, "minecraft:air")
    for x in range(-16, 144):
        cx_c = max(0, min(127, x))
        gy_n = world.find_ground(cx_c, 0, ignore_foliage=True) or 63
        gy_s = world.find_ground(cx_c, 127, ignore_foliage=True) or 63
        bm_world.fill_box(x, 0, -16, x, gy_n - 1, -1, "minecraft:dirt")
        bm_world.fill_box(x, gy_n, -16, x, gy_n, -1, "minecraft:grass_block")
        bm_world.fill_box(x, gy_n + 1, -16, x, 70, -1, "minecraft:air")
        bm_world.fill_box(x, 0, 128, x, gy_s - 1, 143, "minecraft:dirt")
        bm_world.fill_box(x, gy_s, 128, x, gy_s, 143, "minecraft:grass_block")
        bm_world.fill_box(x, gy_s + 1, 128, x, 70, 143, "minecraft:air")
    bm_world_dir = exports_dir / "_smp_spawn_bluemap_padded"
    export_anvil_world(bm_world, bm_world_dir, spawn_pos=(64, 65, 76), min_y=-64, world_height=384, bake_lighting=True)

    plugin_coords = {
        "world": world.name,
        "target_version": world.target_version,
        "world_size": [world.size_x, world.size_y, world.size_z],
        "summary": world.summary(),
        "parts": {
            "landscape": land_info,
            "platform": plat_info,
            "npc_area": npc_info,
            "afk_pit": afk_info,
            "decor": decor_info,
            "total_lamp_posts": int(plat_info.get("plaza_lamps", 0)) + int(decor_info.get("trail_lamps", 0)),
        },
        "zones": {k: v.to_dict() for k, v in world.zones.items()},
        "markers": {k: v.to_dict() for k, v in world.markers.items()},
        "lint": lint_report,
        "roundtrip_verify": rt,
    }
    (exports_dir / "smp_spawn_plugin_coords.json").write_text(json.dumps(plugin_coords, indent=2), encoding="utf-8")

    print("[6/6] Rendering with REAL BlueMap v5.31 CLI + capturing 5 Chrome WebGL screenshots...")
    bm_out = ROOT / "preview-ui" / "bluemap_spawn"
    markers_list = [m.to_dict() for m in world.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=bm_world_dir,
        out_dir=bm_out,
        map_id="smp_spawn",
        spawn_pos=(64, 65, 76),
        markers=markers_list,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.28,
        timeout_s=300,
        java_mem="3G",
        compression="none",
    )
    print(f"      BlueMap CLI: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    views = [
        {"name": "02_spawn_plaza_centerpiece_bluemap", "x": 64, "y": 66, "z": 64, "distance": 28, "yaw": 0.52, "pitch": 1.05, "mode": "perspective"},
        {"name": "03_spawn_npc_area_bluemap",          "x": 64.5, "y": 67.0, "z": 48.0, "distance": 5, "yaw": 0.0, "pitch": 1.56, "mode": "perspective"},
        {"name": "04_spawn_afk_pit_bluemap",           "x": 38, "y": 62, "z": 68, "distance": 30, "yaw": 0.70, "pitch": 0.90, "mode": "perspective"},
        {"name": "05_spawn_arrival_pov_bluemap",       "x": 64, "y": 67, "z": 61, "distance": 26, "yaw": 0.00, "pitch": 1.24, "mode": "perspective"},
        {"name": "01_spawn_overview_bluemap",          "x": 56, "y": 64, "z": 60, "distance": 56, "yaw": 0.56, "pitch": 0.68, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="smp_spawn",
        views=views,
        out_dir=ROOT / "exports" / "smp_spawn_renders",
        width=1280,
        height=720,
        settle_ms=11000,
        hide_ui=True,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")
    if ss_res["console_errors"]:
        print("      Console errors:", ss_res["console_errors"][:5])
    print(f"DONE in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
