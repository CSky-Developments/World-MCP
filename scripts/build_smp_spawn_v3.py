"""Build, lint, export, render with REAL BlueMap v5.31 CLI, and capture 6 Chrome WebGL views
for Suncrest Grove — Private SMP Spawn v3 (160x160, ground-up circular & copper redesign).
"""
from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.blockstate_solver import solve_blockstates
from world_mcp.bluemap_engine import capture_bluemap_screenshots, render_bluemap_world
from world_mcp.codecs import (
    export_anvil_world,
    export_litematic,
    export_sponge_v3,
    export_vanilla_nbt,
    verify_export_roundtrip,
)
from world_mcp.linter import lint_world
from world_mcp.material_painter import MaterialPainter
from world_mcp.registry import parse_blockstate
from world_mcp.sparse_world import SparseWorld

from scripts.smp_spawn_v3.config import (
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    PLAZA_Y,
    WORLD_HEIGHT,
    WORLD_NAME,
    WORLD_SIZE,
)
from scripts.smp_spawn_v3.part_landscape import build_landscape_base, build_landscaping_decor
from scripts.smp_spawn_v3.part_npc_and_afk import build_afk_pit, build_npc_area
from scripts.smp_spawn_v3.part_platform import build_main_platform

# Seamless flat meadow at Y=64 outside the 160x160 Suncrest Grove borders
FLAT_MEADOW_LAYERS = [
    ("minecraft:bedrock", 1),
    ("minecraft:stone", 124),
    ("minecraft:dirt", 3),
    ("minecraft:grass_block", 1),
]


def check_version_block_compat(world: SparseWorld, version: str) -> list[str]:
    jar_path = Path(os.environ.get("APPDATA", "")) / ".minecraft" / "versions" / version / f"{version}.jar"
    if not jar_path.exists():
        return []
    with zipfile.ZipFile(jar_path) as zf:
        valid = {
            n.split("/")[-1].replace(".json", "")
            for n in zf.namelist()
            if n.startswith("assets/minecraft/blockstates/") and n.endswith(".json")
        }
    used = set()
    for col in world.chunks.values():
        for sec in col.values():
            for st in sec.palette:
                nm, _ = parse_blockstate(st)
                if nm != "air":
                    used.add(nm)
    return sorted(nm for nm in used if nm not in valid)


def build_v3_world(target_version: str = "26.3"):
    world = SparseWorld(
        name=WORLD_NAME,
        size_x=WORLD_SIZE,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE,
        min_y=0,
        target_version=target_version,
        default_biome="minecraft:meadow",
    )
    painter = MaterialPainter(seed=3033)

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

    solve_stats = solve_blockstates(world, compact=True)
    return world, {
        "landscape": land_info,
        "platform": plat_info,
        "npc_area": npc_info,
        "afk_pit": afk_info,
        "decor": decor_info,
        "total_lamp_posts": int(plat_info.get("plaza_lamps", 0)) + int(decor_info.get("trail_lamps", 0)),
        "solver": solve_stats,
    }


def main() -> None:
    t0 = time.perf_counter()
    print(f"[1/6] Building {WORLD_SIZE}×{WORLD_SIZE}×{WORLD_HEIGHT} Suncrest Grove SMP Spawn v3 (MC 26.3)...")
    world, parts_info = build_v3_world(target_version="26.3")
    print(f"      Landscape: {parts_info['landscape']}")
    print(f"      Platform:  {parts_info['platform']}")
    print(f"      NPC Area:  {parts_info['npc_area']}")
    print(f"      AFK Pit:   {parts_info['afk_pit']}")
    print(f"      Decor:     {parts_info['decor']}")
    print(f"      Solver:    {parts_info['solver']}")

    for ver in ("1.21.11", "26.3"):
        missing = check_version_block_compat(world, ver)
        print(f"      Compat check vs {ver}.jar: missing={missing}")

    print("[2/6] Running unbypassable linter (markers, attachments, cohesion, A* reachability)...")
    reachability = [
        ("Main_Spawn", "NPC_1"),
        ("Main_Spawn", "NPC_2"),
        ("Main_Spawn", "NPC_3"),
        ("Main_Spawn", "NPC_4"),
        ("Main_Spawn", "NPC_5"),
        ("Main_Spawn", "AFK_Pit"),
    ]
    focus_bb = (36, 56, 40, 128, 88, 124)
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

    print("[3/6] Exporting playable MC 26.3 Anvil .mca + schematics + SHA-256 round-trip checks...")
    exports_dir = ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    world_dir = exports_dir / "smp_spawn_v3_world"
    export_anvil_world(
        world,
        world_dir,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Suncrest SMP Spawn (26.3)",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    schem_p = exports_dir / "smp_spawn_v3.schem"
    lite_p = exports_dir / "smp_spawn_v3.litematic"
    nbt_p = exports_dir / "smp_spawn_v3.nbt"
    spawn_bb = (36, 54, 40, 134, 92, 130)
    export_sponge_v3(world, schem_p, bbox=spawn_bb)
    export_litematic(world, lite_p, bbox=spawn_bb)
    export_vanilla_nbt(world, nbt_p, bbox=spawn_bb)
    rt_ok = {
        "anvil_mca": verify_export_roundtrip(world, world_dir, "anvil_mca", bbox=spawn_bb)["ok"],
        "sponge_v3": verify_export_roundtrip(world, schem_p, "sponge_v3", bbox=spawn_bb)["ok"],
        "litematic": verify_export_roundtrip(world, lite_p, "litematic", bbox=spawn_bb)["ok"],
        "vanilla_nbt": verify_export_roundtrip(world, nbt_p, "vanilla_nbt", bbox=spawn_bb)["ok"],
    }
    print(f"      SHA-256 round-trip: {rt_ok}")

    print("[4/6] Building 1-chunk meadow-padded copy for edge-free BlueMap v5.31 render...")
    bm_world = SparseWorld(
        name=f"{WORLD_NAME}_bm_pad",
        size_x=WORLD_SIZE + 32,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE + 32,
        min_x=-16,
        min_y=0,
        min_z=-16,
        target_version="26.3",
        default_biome="minecraft:meadow",
    )
    bm_world.fill_box(-16, 0, -16, WORLD_SIZE + 15, PLAZA_Y - 2, WORLD_SIZE + 15, "minecraft:dirt")
    bm_world.fill_box(-16, PLAZA_Y - 1, -16, WORLD_SIZE + 15, PLAZA_Y - 1, WORLD_SIZE + 15, "minecraft:grass_block")
    bm_world.fill_box(0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1, "minecraft:air")
    for wx, wy, wz, st in world.iter_region_voxels((0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1)):
        bm_world.set(wx, wy, wz, st)
    last = WORLD_SIZE - 1
    for z in range(WORLD_SIZE):
        gy_w = world.find_ground(0, z, ignore_foliage=True) or (PLAZA_Y - 1)
        gy_e = world.find_ground(last, z, ignore_foliage=True) or (PLAZA_Y - 1)
        bm_world.fill_box(-16, 0, z, -1, gy_w - 1, z, "minecraft:dirt")
        bm_world.fill_box(-16, gy_w, z, -1, gy_w, z, "minecraft:grass_block")
        bm_world.fill_box(-16, gy_w + 1, z, -1, 80, z, "minecraft:air")
        bm_world.fill_box(WORLD_SIZE, 0, z, WORLD_SIZE + 15, gy_e - 1, z, "minecraft:dirt")
        bm_world.fill_box(WORLD_SIZE, gy_e, z, WORLD_SIZE + 15, gy_e, z, "minecraft:grass_block")
        bm_world.fill_box(WORLD_SIZE, gy_e + 1, z, WORLD_SIZE + 15, 80, z, "minecraft:air")
    for x in range(-16, WORLD_SIZE + 16):
        xc = max(0, min(last, x))
        gy_n = world.find_ground(xc, 0, ignore_foliage=True) or (PLAZA_Y - 1)
        gy_s = world.find_ground(xc, last, ignore_foliage=True) or (PLAZA_Y - 1)
        bm_world.fill_box(x, 0, -16, x, gy_n - 1, -1, "minecraft:dirt")
        bm_world.fill_box(x, gy_n, -16, x, gy_n, -1, "minecraft:grass_block")
        bm_world.fill_box(x, gy_n + 1, -16, x, 80, -1, "minecraft:air")
        bm_world.fill_box(x, 0, WORLD_SIZE, x, gy_s - 1, WORLD_SIZE + 15, "minecraft:dirt")
        bm_world.fill_box(x, gy_s, WORLD_SIZE, x, gy_s, WORLD_SIZE + 15, "minecraft:grass_block")
        bm_world.fill_box(x, gy_s + 1, WORLD_SIZE, x, 80, WORLD_SIZE + 15, "minecraft:air")

    bm_world_dir = exports_dir / "_smp_spawn_v3_bluemap_padded"
    export_anvil_world(
        bm_world,
        bm_world_dir,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Suncrest Grove v3 Padded",
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )

    plugin_coords = {
        "world": world.name,
        "target_version": world.target_version,
        "world_size": [world.size_x, world.size_y, world.size_z],
        "summary": world.summary(),
        "parts": parts_info,
        "zones": {k: v.to_dict() for k, v in world.zones.items()},
        "markers": {k: v.to_dict() for k, v in world.markers.items()},
        "lint": lint_report,
        "roundtrip_verify": rt_ok,
    }
    (exports_dir / "smp_spawn_v3_plugin_coords.json").write_text(json.dumps(plugin_coords, indent=2), encoding="utf-8")

    print("[5/6] Rendering with REAL BlueMap v5.31 CLI...")
    bm_out = ROOT / "preview-ui" / "bluemap_spawn_v3"
    markers_list = [m.to_dict() for m in world.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=bm_world_dir,
        out_dir=bm_out,
        map_id="smp_spawn_v3",
        spawn_pos=MAIN_SPAWN_POS,
        markers=markers_list,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.30,
        timeout_s=300,
        java_mem="3G",
        compression="none",
    )
    print(f"      BlueMap CLI: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    print("[6/6] Capturing 6 Chrome WebGL2 screenshots...")
    views = [
        {"name": "02_courtyard_tree_bluemap",      "x": 80, "y": 69, "z": 80, "distance": 32, "yaw": 0.50, "pitch": 1.05, "mode": "perspective"},
        {"name": "03_npc_cloister_eyelevel_bluemap","x": 80, "y": 69.0, "z": 63.0, "distance": 8, "yaw": 0.0, "pitch": 1.44, "mode": "perspective"},
        {"name": "04_afk_amphitheater_bluemap",    "x": 50, "y": 64, "z": 86, "distance": 30, "yaw": 0.72, "pitch": 0.90, "mode": "perspective"},
        {"name": "05_arrival_pov_bluemap",         "x": 80, "y": 69, "z": 78, "distance": 29, "yaw": 0.00, "pitch": 1.24, "mode": "perspective"},
        {"name": "06_lake_pier_bluemap",           "x": 116, "y": 64, "z": 110, "distance": 32, "yaw": -0.60, "pitch": 1.02, "mode": "perspective"},
        {"name": "01_suncrest_overview_bluemap",   "x": 79, "y": 67, "z": 80, "distance": 74, "yaw": 0.52, "pitch": 0.70, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="smp_spawn_v3",
        views=views,
        out_dir=ROOT / "exports" / "smp_spawn_v3_renders",
        width=1280,
        height=720,
        settle_ms=14000,
        hide_ui=True,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")
    print(f"DONE in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
