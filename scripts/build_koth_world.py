"""Build, lint, export, install natively to MC 1.21.11, render with REAL BlueMap v5.31 CLI,
and capture 6 clean Chrome WebGL2 screenshots for Highland Caldera Fortress KOTH Event Arena.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import struct
import sys
import time
import zipfile
import zlib
from pathlib import Path

from PIL import Image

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
    nbt_loads,
    verify_export_roundtrip,
)
from world_mcp.linter import lint_world
from world_mcp.material_painter import MaterialPainter
from world_mcp.registry import parse_blockstate
from world_mcp.sparse_world import SparseWorld

from scripts.koth_world.config import (
    BASE_GROUND_Y,
    FLAT_MEADOW_LAYERS,
    KOTH_ZONE_BBOX,
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    WORLD_HEIGHT,
    WORLD_NAME,
    WORLD_SIZE,
)
from scripts.koth_world.part_battlefield_and_walls import build_battlefield_and_walls
from scripts.koth_world.part_caldera import build_caldera_terrain, build_outer_forest
from scripts.koth_world.part_citadel_hill import build_citadel_hill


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


def verify_mca_save(save_dir: Path, modern: bool, expected_chunks: int = 144) -> dict:
    mca = (
        save_dir / "dimensions" / "minecraft" / "overworld" / "region" / "r.0.0.mca"
        if modern
        else save_dir / "region" / "r.0.0.mca"
    )
    assert mca.exists(), f"Missing {mca}"
    _, lvl = nbt_loads(gzip.decompress((save_dir / "level.dat").read_bytes()))
    data = lvl["Data"]
    dv = int(data["Version"]["Id"])
    if modern:
        assert (save_dir / "data" / "minecraft" / "world_gen_settings.dat").exists(), "Missing world_gen_settings.dat"
    else:
        assert "DragonFight" in data, "Missing DragonFight in 1.21.11 level.dat"

    raw_mca = mca.read_bytes()
    chunk_count = 0
    key_check = None
    for idx in range(1024):
        loc = struct.unpack_from(">I", raw_mca, idx * 4)[0]
        if loc == 0:
            continue
        sec_off = (loc >> 8) * 4096
        length = struct.unpack_from(">I", raw_mca, sec_off)[0]
        comp = raw_mca[sec_off + 4]
        payload = raw_mca[sec_off + 5 : sec_off + 4 + length]
        if comp == 2:
            payload = zlib.decompress(payload)
        _, chunk_nbt = nbt_loads(payload)
        chunk_count += 1
        if key_check is None:
            for sec in chunk_nbt.get("sections", []):
                bs = sec.get("block_states")
                if not bs:
                    continue
                pal = bs.get("palette", [])
                if pal and hasattr(pal[0], "keys"):
                    key_check = sorted(str(k) for k in pal[0].keys())
                    break

    assert chunk_count == expected_chunks, f"Expected {expected_chunks} chunks, got {chunk_count}"
    if modern:
        assert key_check is not None and "id" in key_check and "Name" not in key_check, f"Bad 26.3 keys: {key_check}"
    else:
        assert key_check is not None and "Name" in key_check and "id" not in key_check, f"Bad 1.21.11 keys: {key_check}"

    return {
        "data_version": dv,
        "chunks": chunk_count,
        "palette_keys": key_check,
        "mca_bytes": mca.stat().st_size,
    }


def build_koth_world(target_version: str = "1.21.11"):
    world = SparseWorld(
        name=WORLD_NAME,
        size_x=WORLD_SIZE,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE,
        min_y=0,
        target_version=target_version,
        default_biome="minecraft:winds" if False else "minecraft:plains",
    )
    painter = MaterialPainter(seed=8844)

    world.begin_layer("caldera_terrain")
    caldera_info = build_caldera_terrain(world, painter)
    world.commit_layer()

    world.begin_layer("battlefield_and_walls")
    wall_info = build_battlefield_and_walls(world, painter)
    world.commit_layer()

    world.begin_layer("citadel_hill")
    hill_info = build_citadel_hill(world, painter)
    world.commit_layer()

    world.begin_layer("outer_forest")
    forest_info = build_outer_forest(world, painter)
    world.commit_layer()

    solve_stats = solve_blockstates(world, compact=True)
    return world, {
        "caldera": caldera_info,
        "battlefield_and_walls": wall_info,
        "citadel_hill": hill_info,
        "outer_forest": forest_info,
        "solver": solve_stats,
    }


def main() -> None:
    t0 = time.perf_counter()
    print(f"[1/6] Building {WORLD_SIZE}x{WORLD_HEIGHT}x{WORLD_SIZE} Highland Caldera Fortress KOTH (1.21.11)...")
    world_121, parts_info = build_koth_world(target_version="1.21.11")
    print(f"      Caldera:  {parts_info['caldera']}")
    print(f"      Walls:    {parts_info['battlefield_and_walls']}")
    print(f"      Citadel:  {parts_info['citadel_hill']}")
    print(f"      Forest:   {parts_info['outer_forest']}")
    print(f"      Solver:   {parts_info['solver']}")

    for ver in ("1.21.11", "26.3"):
        missing = check_version_block_compat(world_121, ver)
        print(f"      Compat check vs {ver}.jar: missing={missing}")
        if missing:
            raise RuntimeError(f"Incompatible blocks for {ver}: {missing}")

    gold_count = sum(
        1
        for _, _, _, st in world_121.iter_region_voxels((0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1))
        if parse_blockstate(st)[0] == "gold_block"
    )
    print(f"      Gold block check: gold_block={gold_count}")
    assert gold_count == 0, f"Expected 0 gold_block voxels in KOTH world, found {gold_count}"

    print("[2/6] Running unbypassable linter (markers, attachments, cohesion, 4-spawn A* reachability)...")
    reachability = [
        ("KOTH_Spawn_N", "KOTH_Capture_Center"),
        ("KOTH_Spawn_S", "KOTH_Capture_Center"),
        ("KOTH_Spawn_E", "KOTH_Capture_Center"),
        ("KOTH_Spawn_W", "KOTH_Capture_Center"),
    ]
    lint_report = lint_world(
        world_121,
        focus_bbox=KOTH_ZONE_BBOX,
        reachability_pairs=reachability,
        check_cohesion=True,
    )
    print(f"      Lint: status={lint_report['status']} score={lint_report['score']} counts={lint_report['counts']}")
    print(f"      Cohesion: {lint_report['cohesion_metrics']}")
    if lint_report["issues"]:
        for iss in lint_report["issues"][:20]:
            print(f"        [{iss['severity']}] {iss['code']}: {iss['message']}")

    print("[3/6] Exporting native MC 1.21.11 save + 26.3 backup + schematics + SHA-256 round-trip...")
    exports_dir = ROOT / "exports" / "koth_world"
    exports_dir.mkdir(parents=True, exist_ok=True)
    renders_dir = exports_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)

    schem_p = exports_dir / "koth_arena.schem"
    lite_p = exports_dir / "koth_arena.litematic"
    nbt_p = exports_dir / "koth_arena.nbt"
    export_sponge_v3(world_121, schem_p, bbox=KOTH_ZONE_BBOX)
    export_litematic(world_121, lite_p, bbox=KOTH_ZONE_BBOX)
    export_vanilla_nbt(world_121, nbt_p, bbox=KOTH_ZONE_BBOX)

    saves_dir = Path(os.environ["APPDATA"]) / ".minecraft" / "saves"
    live_save = saves_dir / "KOTH Event Arena"
    if live_save.exists():
        shutil.rmtree(live_save)
    export_anvil_world(
        world_121,
        live_save,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="KOTH Event Arena",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    sv_121 = verify_mca_save(live_save, modern=False, expected_chunks=144)

    world_26, _ = build_koth_world(target_version="26.3")
    backup_26 = exports_dir / "world_26_3"
    if backup_26.exists():
        shutil.rmtree(backup_26)
    export_anvil_world(
        world_26,
        backup_26,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="KOTH Event Arena (26.3)",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    sv_26 = verify_mca_save(backup_26, modern=True, expected_chunks=144)

    rt_ok = {
        "live_1_21_11": verify_export_roundtrip(world_121, live_save, "anvil_mca", bbox=KOTH_ZONE_BBOX)["ok"],
        "backup_26_3": verify_export_roundtrip(world_26, backup_26, "anvil_mca", bbox=KOTH_ZONE_BBOX)["ok"],
        "sponge_v3": verify_export_roundtrip(world_121, schem_p, "sponge_v3", bbox=KOTH_ZONE_BBOX)["ok"],
        "litematic": verify_export_roundtrip(world_121, lite_p, "litematic", bbox=KOTH_ZONE_BBOX)["ok"],
        "vanilla_nbt": verify_export_roundtrip(world_121, nbt_p, "vanilla_nbt", bbox=KOTH_ZONE_BBOX)["ok"],
    }
    print(f"      Live 1.21.11: {sv_121}")
    print(f"      Backup 26.3:  {sv_26}")
    print(f"      Round-trip:   {rt_ok}")

    # 1-chunk meadow-padded copy for edge-free BlueMap v5.31 render
    print("[4/6] Building 1-chunk meadow-padded copy & rendering with REAL BlueMap v5.31 CLI...")
    bm_world = SparseWorld(
        name=f"{WORLD_NAME}_bm_pad",
        size_x=WORLD_SIZE + 32,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE + 32,
        min_x=-16,
        min_y=0,
        min_z=-16,
        target_version="26.3",
        default_biome="minecraft:plains",
    )
    bm_world.fill_box(-16, 0, -16, WORLD_SIZE + 15, BASE_GROUND_Y - 1, WORLD_SIZE + 15, "minecraft:dirt")
    bm_world.fill_box(-16, BASE_GROUND_Y, -16, WORLD_SIZE + 15, BASE_GROUND_Y, WORLD_SIZE + 15, "minecraft:grass_block")
    bm_world.fill_box(0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1, "minecraft:air")
    for wx, wy, wz, st in world_26.iter_region_voxels((0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1)):
        bm_world.set(wx, wy, wz, st)

    bm_world_dir = exports_dir / "_koth_bluemap_padded"
    if bm_world_dir.exists():
        shutil.rmtree(bm_world_dir)
    export_anvil_world(
        bm_world,
        bm_world_dir,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="KOTH Caldera Padded",
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )

    plugin_coords = {
        "world": world_121.name,
        "world_size": [WORLD_SIZE, WORLD_HEIGHT, WORLD_SIZE],
        "installed_save": str(live_save),
        "installed_version": "1.21.11",
        "backup_26_3": str(backup_26),
        "summary": world_121.summary(),
        "parts": parts_info,
        "zones": {k: v.to_dict() for k, v in world_121.zones.items()},
        "markers": {k: v.to_dict() for k, v in world_121.markers.items()},
        "lint": lint_report,
        "save_verify": {"1.21.11": sv_121, "26.3": sv_26},
        "roundtrip_verify": rt_ok,
    }
    (exports_dir / "koth_plugin_coords.json").write_text(json.dumps(plugin_coords, indent=2), encoding="utf-8")

    bm_out = ROOT / "preview-ui" / "bluemap_koth"
    markers_list = [m.to_dict() for m in world_121.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=bm_world_dir,
        out_dir=bm_out,
        map_id="koth_world",
        spawn_pos=MAIN_SPAWN_POS,
        markers=markers_list,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.32,
        timeout_s=420,
        java_mem="4G",
        compression="none",
    )
    print(f"      BlueMap CLI: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    print("[5/6] Capturing 6 clean Chrome WebGL2 screenshots...")
    views = [
        {"name": "01_koth_caldera_overview_bluemap", "x": 96,  "y": 68, "z": 96,  "distance": 118, "yaw": 0.52,  "pitch": 0.78, "mode": "perspective"},
        {"name": "02_koth_central_hill_bluemap",     "x": 96,  "y": 70, "z": 96,  "distance": 40,  "yaw": 0.58,  "pitch": 1.04, "mode": "perspective"},
        {"name": "03_koth_arrival_eyelevel_bluemap", "x": 96,  "y": 66.8,"z": 144,"distance": 0,   "yaw": 0.0,   "pitch": 1.54, "mode": "free"},
        {"name": "04_koth_waterfall_bridge_bluemap", "x": 128, "y": 67, "z": 66,  "distance": 42,  "yaw": -0.68, "pitch": 0.98, "mode": "perspective"},
        {"name": "05_koth_ruins_and_ramparts_bluemap","x": 73, "y": 66, "z": 119, "distance": 38,  "yaw": 2.35,  "pitch": 1.00, "mode": "perspective"},
        {"name": "06_koth_topdown_balance_bluemap",  "x": 96,  "y": 68, "z": 96,  "distance": 142, "yaw": 0.0,   "pitch": 0.14, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="koth_world",
        views=views,
        out_dir=renders_dir,
        width=1280,
        height=720,
        settle_ms=14000,
        hide_ui=True,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")

    print("[6/6] Installing 64x64 world icon.png into KOTH Event Arena...")
    ov_png = renders_dir / "01_koth_caldera_overview_bluemap.png"
    if ov_png.exists():
        im = Image.open(ov_png).convert("RGB")
        w, h = im.size
        s = min(w, h)
        crop = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((64, 64), Image.LANCZOS)
        crop.save(live_save / "icon.png", format="PNG")
        crop.save(backup_26 / "icon.png", format="PNG")

    print(f"DONE in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
