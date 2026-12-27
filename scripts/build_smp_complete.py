"""Build, lint, export, install natively to MC 1.21.11, render with REAL BlueMap v5.31 CLI,
and capture 8 clean UI-free Chrome WebGL2 screenshots for the Complete Private SMP World:
  1. Main SMP Spawn (37x37 platform, centerpiece fountain, 19x11 NPC area, 17x17 AFK pit)
  2. King of the Hill (KOTH) Arena (116x116 battlefield, 31x31 hill, 13x13 capture platform)
  3. Multipurpose PvP Arena (72x72 shared 1v1 + 2v2 + FFA arena)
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

from scripts.smp_complete.config import (
    BASE_GROUND_Y,
    FLAT_MEADOW_LAYERS,
    KOTH_ZONE_BBOX,
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    PVP_ZONE_BBOX,
    SPAWN_SECTOR_BBOX,
    WORLD_HEIGHT,
    WORLD_NAME,
    WORLD_SIZE_X,
    WORLD_SIZE_Z,
)
from scripts.smp_complete.part_koth import build_koth_arena
from scripts.smp_complete.part_pvp import build_pvp_arena
from scripts.smp_complete.part_spawn import build_spawn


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


def verify_mca_save(save_dir: Path, modern: bool, expected_chunks: int = 336) -> dict:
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


def build_complete_world(target_version: str = "1.21.11"):
    world = SparseWorld(
        name=WORLD_NAME,
        size_x=WORLD_SIZE_X,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE_Z,
        min_y=0,
        target_version=target_version,
        default_biome="minecraft:plains",
    )
    painter = MaterialPainter(seed=7331)

    # Seamless flat meadow base (Y=0..64) matching FLAT_MEADOW_LAYERS outside world borders
    world.begin_layer("base_meadow")
    world.fill_box(0, 0, 0, WORLD_SIZE_X - 1, 0, WORLD_SIZE_Z - 1, "minecraft:bedrock")
    world.fill_box(0, 1, 0, WORLD_SIZE_X - 1, BASE_GROUND_Y - 4, WORLD_SIZE_Z - 1, "minecraft:stone")
    world.fill_box(0, BASE_GROUND_Y - 3, 0, WORLD_SIZE_X - 1, BASE_GROUND_Y - 1, WORLD_SIZE_Z - 1, "minecraft:dirt")
    world.fill_box(0, BASE_GROUND_Y, 0, WORLD_SIZE_X - 1, BASE_GROUND_Y, WORLD_SIZE_Z - 1, "minecraft:grass_block")
    world.commit_layer()

    world.begin_layer("main_smp_spawn")
    spawn_info = build_spawn(world, painter)
    world.commit_layer()

    world.begin_layer("koth_arena")
    koth_info = build_koth_arena(world, painter)
    world.commit_layer()

    world.begin_layer("multipurpose_pvp_arena")
    pvp_info = build_pvp_arena(world, painter)
    world.commit_layer()

    solve_stats = solve_blockstates(world, compact=True)
    return world, {
        "spawn": spawn_info,
        "koth": koth_info,
        "pvp": pvp_info,
        "solver": solve_stats,
    }


def main() -> None:
    t0 = time.perf_counter()
    print(f"[1/6] Building {WORLD_SIZE_X}x{WORLD_HEIGHT}x{WORLD_SIZE_Z} Complete Private SMP World (1.21.11)...")
    world_121, parts_info = build_complete_world(target_version="1.21.11")
    print(f"      Spawn:  {parts_info['spawn']}")
    print(f"      KOTH:   {parts_info['koth']}")
    print(f"      PvP:    {parts_info['pvp']}")
    print(f"      Solver: {parts_info['solver']}")

    for ver in ("1.21.11", "26.3"):
        missing = check_version_block_compat(world_121, ver)
        print(f"      Compat check vs {ver}.jar: missing={missing}")
        if missing:
            raise RuntimeError(f"Incompatible blocks for {ver}: {missing}")

    print("[2/6] Running unbypassable linter across Spawn, KOTH & PvP Arena...")
    reachability = [
        ("Main_Spawn", "NPC_1"),
        ("Main_Spawn", "NPC_2"),
        ("Main_Spawn", "NPC_3"),
        ("Main_Spawn", "NPC_4"),
        ("Main_Spawn", "NPC_5"),
        ("Main_Spawn", "AFK_Pit"),
        ("KOTH_Spawn_N", "KOTH_Capture_Center"),
        ("KOTH_Spawn_S", "KOTH_Capture_Center"),
        ("KOTH_Spawn_E", "KOTH_Capture_Center"),
        ("KOTH_Spawn_W", "KOTH_Capture_Center"),
        ("PvP_1v1_A", "PvP_Center"),
        ("PvP_1v1_B", "PvP_Center"),
        ("PvP_FFA_1", "PvP_Center"),
    ]
    focus_bbs = {
        "spawn": SPAWN_SECTOR_BBOX,
        "koth": KOTH_ZONE_BBOX,
        "pvp": PVP_ZONE_BBOX,
    }
    lint_reports = {}
    for label, fbb in focus_bbs.items():
        # Filter reachability pairs per build sector
        if label == "spawn":
            pairs = [p for p in reachability if p[0] == "Main_Spawn"]
        elif label == "koth":
            pairs = [p for p in reachability if p[0].startswith("KOTH_")]
        else:
            pairs = [p for p in reachability if p[0].startswith("PvP_")]
        rep = lint_world(world_121, focus_bbox=fbb, reachability_pairs=pairs, check_cohesion=True)
        lint_reports[label] = rep
        print(f"      Lint[{label}]: status={rep['status']} score={rep['score']} counts={rep['counts']}")
        if rep["issues"]:
            for iss in rep["issues"][:15]:
                print(f"        [{iss['severity']}] {iss['code']}: {iss['message']}")

    print("[3/6] Exporting native MC 1.21.11 save + 26.3 backup + per-build schematics...")
    exports_dir = ROOT / "exports" / "smp_complete"
    exports_dir.mkdir(parents=True, exist_ok=True)
    renders_dir = exports_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)

    # Per-build schematics (from world_121)
    rt_ok = {}
    for bname, bb in [("spawn", SPAWN_SECTOR_BBOX), ("koth", KOTH_ZONE_BBOX), ("pvp", PVP_ZONE_BBOX)]:
        sp = exports_dir / f"smp_{bname}.schem"
        lp = exports_dir / f"smp_{bname}.litematic"
        np_p = exports_dir / f"smp_{bname}.nbt"
        export_sponge_v3(world_121, sp, bbox=bb)
        export_litematic(world_121, lp, bbox=bb)
        export_vanilla_nbt(world_121, np_p, bbox=bb)
        rt_ok[f"{bname}_schem"] = verify_export_roundtrip(world_121, sp, "sponge_v3", bbox=bb)["ok"]
        rt_ok[f"{bname}_litematic"] = verify_export_roundtrip(world_121, lp, "litematic", bbox=bb)["ok"]
        rt_ok[f"{bname}_nbt"] = verify_export_roundtrip(world_121, np_p, "vanilla_nbt", bbox=bb)["ok"]

    # Native MC 1.21.11 save installed DIRECTLY into .minecraft/saves/Private SMP World
    saves_dir = Path(os.environ["APPDATA"]) / ".minecraft" / "saves"
    live_save = saves_dir / "Private SMP World"
    if live_save.exists():
        shutil.rmtree(live_save)
    export_anvil_world(
        world_121,
        live_save,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Private SMP World",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    save_verify_121 = verify_mca_save(live_save, modern=False, expected_chunks=336)
    rt_ok["live_1_21_11_spawn"] = verify_export_roundtrip(world_121, live_save, "anvil_mca", bbox=SPAWN_SECTOR_BBOX)["ok"]
    rt_ok["live_1_21_11_koth"] = verify_export_roundtrip(world_121, live_save, "anvil_mca", bbox=KOTH_ZONE_BBOX)["ok"]
    rt_ok["live_1_21_11_pvp"] = verify_export_roundtrip(world_121, live_save, "anvil_mca", bbox=PVP_ZONE_BBOX)["ok"]
    print(f"      Live 1.21.11 save: {save_verify_121}")

    # MC 26.3 backup world
    world_26, _ = build_complete_world(target_version="26.3")
    backup_26 = exports_dir / "world_26_3"
    if backup_26.exists():
        shutil.rmtree(backup_26)
    export_anvil_world(
        world_26,
        backup_26,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Private SMP World (26.3)",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    save_verify_26 = verify_mca_save(backup_26, modern=True, expected_chunks=336)
    rt_ok["backup_26_3_spawn"] = verify_export_roundtrip(world_26, backup_26, "anvil_mca", bbox=SPAWN_SECTOR_BBOX)["ok"]
    print(f"      Backup 26.3 save: {save_verify_26}")
    print(f"      Round-trip checks: {rt_ok}")

    # Save plugin coordinates metadata
    plugin_coords = {
        "world": world_121.name,
        "world_size": [WORLD_SIZE_X, WORLD_HEIGHT, WORLD_SIZE_Z],
        "installed_save": str(live_save),
        "installed_version": "1.21.11",
        "backup_26_3": str(backup_26),
        "summary": world_121.summary(),
        "parts": parts_info,
        "zones": {k: v.to_dict() for k, v in world_121.zones.items()},
        "markers": {k: v.to_dict() for k, v in world_121.markers.items()},
        "lint": lint_reports,
        "save_verify": {"1.21.11": save_verify_121, "26.3": save_verify_26},
        "roundtrip_verify": rt_ok,
    }
    (exports_dir / "smp_complete_plugin_coords.json").write_text(
        json.dumps(plugin_coords, indent=2), encoding="utf-8"
    )

    print("[4/6] Rendering with REAL BlueMap v5.31 CLI...")
    bm_out = ROOT / "preview-ui" / "bluemap_smp_complete"
    markers_list = [m.to_dict() for m in world_121.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=backup_26,
        out_dir=bm_out,
        map_id="smp_complete",
        spawn_pos=MAIN_SPAWN_POS,
        markers=markers_list,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.35,
        timeout_s=480,
        java_mem="4G",
        compression="none",
    )
    print(f"      BlueMap CLI: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    print("[5/6] Capturing 8 clean UI-free Chrome WebGL2 screenshots...")
    views = [
        {"name": "01_world_overview_bluemap",     "x": 226, "y": 66, "z": 96,  "distance": 265, "yaw": 0.12,  "pitch": 0.72, "mode": "perspective"},
        {"name": "02_spawn_overview_bluemap",     "x": 92,  "y": 66, "z": 94,  "distance": 72,  "yaw": 0.42,  "pitch": 0.80, "mode": "perspective"},
        {"name": "03_spawn_npc_eyelevel_bluemap", "x": 96,  "y": 67.2,"z": 68, "distance": 11,  "yaw": 0.0,   "pitch": 1.56, "mode": "perspective"},
        {"name": "04_spawn_afk_pit_bluemap",      "x": 62,  "y": 63, "z": 96,  "distance": 28,  "yaw": 0.82,  "pitch": 0.90, "mode": "perspective"},
        {"name": "05_koth_overview_bluemap",      "x": 232, "y": 66, "z": 96,  "distance": 98,  "yaw": 0.52,  "pitch": 0.76, "mode": "perspective"},
        {"name": "06_koth_hill_closeup_bluemap",  "x": 232, "y": 69, "z": 96,  "distance": 38,  "yaw": 0.58,  "pitch": 1.02, "mode": "perspective"},
        {"name": "07_pvp_arena_overview_bluemap", "x": 368, "y": 65, "z": 96,  "distance": 66,  "yaw": 0.44,  "pitch": 0.78, "mode": "perspective"},
        {"name": "08_pvp_arena_eyelevel_bluemap", "x": 368, "y": 66.5,"z": 96, "distance": 24,  "yaw": 1.57,  "pitch": 1.38, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="smp_complete",
        views=views,
        out_dir=renders_dir,
        width=1280,
        height=720,
        settle_ms=14000,
        hide_ui=True,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")

    print("[6/6] Installing 64x64 world icon.png into Private SMP World...")
    ov_png = renders_dir / "01_world_overview_bluemap.png"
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
