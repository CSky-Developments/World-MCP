"""Build, lint, export (.schem + MC 1.21.11 save + 26.3 backup), render with REAL BlueMap v5.31 CLI,
and capture 5 clean Chrome WebGL2 views for Suncrest Sanctuary Compact (v4 client edit):
  - Keeps existing Suncrest Spawn courtyard (~45x45), cherry tree, NPC Cloister & sunken AFK Pit
  - Removes all surrounding mountains, cliffs, lake, waterfall, arch, wagon, well & outer trees
  - Adds a crisp RED SafeZone border (X=50..120, Z=53..120) matching client reference
  - Surrounds Spawn with a compact, flat, geometric-patterned PvP plain (X=24..146, Z=27..146)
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

from scripts.smp_spawn_v4.config import (
    MAIN_SPAWN_POS,
    MAIN_SPAWN_YAW,
    PLAZA_Y,
    WORLD_HEIGHT,
    WORLD_NAME,
    WORLD_SIZE,
)
from scripts.smp_spawn_v4.part_landscape import (
    PVP_BBOX,
    SAFEZONE_X0,
    SAFEZONE_X1,
    SAFEZONE_Z0,
    SAFEZONE_Z1,
    build_landscape_base,
    build_landscaping_decor,
)
from scripts.smp_spawn_v4.part_npc_and_afk import build_afk_pit, build_npc_area
from scripts.smp_spawn_v4.part_platform import build_main_platform

# Seamless flat meadow at Y=66 outside the 192x192 Suncrest Sanctuary Compact borders
FLAT_MEADOW_LAYERS = [
    ("minecraft:bedrock", 1),
    ("minecraft:stone", 126),
    ("minecraft:dirt", 3),
    ("minecraft:grass_block", 1),
]

# Compact .schem export bounding box (141 x 32 x 138 blocks)
COMPACT_SCHEM_BBOX = (16, 57, 19, 156, 88, 156)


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


def build_v4_world(target_version: str = "1.21.11"):
    world = SparseWorld(
        name=WORLD_NAME,
        size_x=WORLD_SIZE,
        size_y=WORLD_HEIGHT,
        size_z=WORLD_SIZE,
        min_y=0,
        target_version=target_version,
        default_biome="minecraft:meadow",
    )
    painter = MaterialPainter(seed=4044)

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
        "total_lamp_posts": int(plat_info.get("plaza_lamps", 0)) + int(decor_info.get("lamps_placed", 0)),
        "solver": solve_stats,
    }


def main() -> None:
    t0 = time.perf_counter()
    print(f"[1/6] Building {WORLD_SIZE}x{WORLD_HEIGHT}x{WORLD_SIZE} Suncrest Compact + Patterned PvP (1.21.11)...")
    world_121, parts_info = build_v4_world(target_version="1.21.11")
    print(f"      Landscape: {parts_info['landscape']}")
    print(f"      Platform:  {parts_info['platform']}")
    print(f"      NPC Area:  {parts_info['npc_area']}")
    print(f"      AFK Pit:   {parts_info['afk_pit']}")
    print(f"      Decor:     {parts_info['decor']}")
    print(f"      Solver:    {parts_info['solver']}")

    for ver in ("1.21.11", "26.3"):
        missing = check_version_block_compat(world_121, ver)
        print(f"      Compat check vs {ver}.jar: missing={missing}")
        if missing:
            raise RuntimeError(f"Incompatible blocks for {ver}: {missing}")

    # Strict client invariants: 0 gold_block, 0 extra trees, and ONLY low pass-through vegetation above Y=66 outside SafeZone!
    allowed_outer_veg = {
        "short_grass",
        "fern",
        "moss_carpet",
        "pink_petals",
        "oxeye_daisy",
        "dandelion",
        "poppy",
        "cornflower",
        "azure_bluet",
        "pink_tulip",
        "allium",
    }
    gold_count = 0
    illegal_outer_blocks = []
    for wx, wy, wz, st in world_121.iter_region_voxels((0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1)):
        nm, _ = parse_blockstate(st)
        if nm == "gold_block":
            gold_count += 1
        if wy > PLAZA_Y and not (SAFEZONE_X0 <= wx <= SAFEZONE_X1 and SAFEZONE_Z0 <= wz <= SAFEZONE_Z1):
            if wy > PLAZA_Y + 1 or nm not in allowed_outer_veg:
                illegal_outer_blocks.append((wx, wy, wz, nm))
    print(f"      Client checks: gold_block={gold_count}, illegal_outer={len(illegal_outer_blocks)}, trees_placed={parts_info['decor']['trees_placed']}, veg={parts_info['decor']['vegetation_placed']}")
    assert gold_count == 0, f"Found {gold_count} gold_block voxels!"
    assert not illegal_outer_blocks, f"Found illegal outer blocks above Y={PLAZA_Y}: {illegal_outer_blocks[:10]}"
    assert parts_info["decor"]["trees_placed"] == 0, "Expected 0 trees in surrounding area!"

    print("[2/6] Running unbypassable linter (markers, attachments, cohesion, A* reachability)...")
    reachability = [
        ("Main_Spawn", "NPC_1"),
        ("Main_Spawn", "NPC_2"),
        ("Main_Spawn", "NPC_3"),
        ("Main_Spawn", "NPC_4"),
        ("Main_Spawn", "NPC_5"),
        ("Main_Spawn", "AFK_Pit"),
    ]
    lint_report = lint_world(
        world_121,
        focus_bbox=COMPACT_SCHEM_BBOX,
        reachability_pairs=reachability,
        check_cohesion=True,
    )
    print(f"      Lint: status={lint_report['status']} score={lint_report['score']} counts={lint_report['counts']}")
    print(f"      Cohesion: {lint_report['cohesion_metrics']}")
    if lint_report["issues"]:
        for iss in lint_report["issues"]:
            print(f"        [{iss['severity']}] {iss['code']}: {iss['message']}")

    print("[3/6] Exporting compact .schem + native MC 1.21.11 save + 26.3 backup + SHA-256 checks...")
    exports_dir = ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    renders_dir = exports_dir / "smp_spawn_v4_renders"
    renders_dir.mkdir(parents=True, exist_ok=True)

    schem_p = exports_dir / "smp_spawn_v4.schem"
    lite_p = exports_dir / "smp_spawn_v4.litematic"
    nbt_p = exports_dir / "smp_spawn_v4.nbt"
    export_sponge_v3(world_121, schem_p, bbox=COMPACT_SCHEM_BBOX)
    export_litematic(world_121, lite_p, bbox=COMPACT_SCHEM_BBOX)
    export_vanilla_nbt(world_121, nbt_p, bbox=COMPACT_SCHEM_BBOX)

    # Install native MC 1.21.11 save directly into .minecraft/saves/Suncrest SMP Spawn
    saves_dir = Path(os.environ["APPDATA"]) / ".minecraft" / "saves"
    live_save = saves_dir / "Suncrest SMP Spawn"
    if live_save.exists():
        shutil.rmtree(live_save)
    export_anvil_world(
        world_121,
        live_save,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Suncrest SMP Spawn",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    sv_121 = verify_mca_save(live_save, modern=False, expected_chunks=144)

    # Also update 26.3 export backup (used by BlueMap)
    world_26, _ = build_v4_world(target_version="26.3")
    world_dir_26 = exports_dir / "smp_spawn_v4_world"
    if world_dir_26.exists():
        shutil.rmtree(world_dir_26)
    export_anvil_world(
        world_26,
        world_dir_26,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Suncrest SMP Spawn (26.3)",
        flat_layers=FLAT_MEADOW_LAYERS,
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )
    sv_26 = verify_mca_save(world_dir_26, modern=True, expected_chunks=144)

    rt_ok = {
        "live_1_21_11": verify_export_roundtrip(world_121, live_save, "anvil_mca", bbox=COMPACT_SCHEM_BBOX)["ok"],
        "backup_26_3": verify_export_roundtrip(world_26, world_dir_26, "anvil_mca", bbox=COMPACT_SCHEM_BBOX)["ok"],
        "sponge_v3": verify_export_roundtrip(world_121, schem_p, "sponge_v3", bbox=COMPACT_SCHEM_BBOX)["ok"],
        "litematic": verify_export_roundtrip(world_121, lite_p, "litematic", bbox=COMPACT_SCHEM_BBOX)["ok"],
        "vanilla_nbt": verify_export_roundtrip(world_121, nbt_p, "vanilla_nbt", bbox=COMPACT_SCHEM_BBOX)["ok"],
    }
    print(f"      Live 1.21.11: {sv_121}")
    print(f"      Backup 26.3:  {sv_26}")
    print(f"      Round-trip:   {rt_ok}")

    print("[4/6] Building 1-chunk meadow-padded copy at Y=66 for edge-free BlueMap v5.31 render...")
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
    bm_world.fill_box(-16, 0, -16, WORLD_SIZE + 15, PLAZA_Y - 1, WORLD_SIZE + 15, "minecraft:dirt")
    bm_world.fill_box(-16, PLAZA_Y, -16, WORLD_SIZE + 15, PLAZA_Y, WORLD_SIZE + 15, "minecraft:grass_block")
    bm_world.fill_box(0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1, "minecraft:air")
    for wx, wy, wz, st in world_26.iter_region_voxels((0, 0, 0, WORLD_SIZE - 1, WORLD_HEIGHT - 1, WORLD_SIZE - 1)):
        bm_world.set(wx, wy, wz, st)

    bm_world_dir = exports_dir / "_smp_spawn_v4_bluemap_padded"
    if bm_world_dir.exists():
        shutil.rmtree(bm_world_dir)
    export_anvil_world(
        bm_world,
        bm_world_dir,
        spawn_pos=MAIN_SPAWN_POS,
        spawn_yaw=MAIN_SPAWN_YAW,
        level_name="Suncrest Compact Padded",
        min_y=-64,
        world_height=384,
        bake_lighting=True,
    )

    plugin_coords = {
        "world": world_121.name,
        "installed_save": str(live_save),
        "installed_version": "1.21.11",
        "world_size": [world_121.size_x, world_121.size_y, world_121.size_z],
        "compact_schem_bbox": list(COMPACT_SCHEM_BBOX),
        "compact_schem_dims": [
            COMPACT_SCHEM_BBOX[3] - COMPACT_SCHEM_BBOX[0] + 1,
            COMPACT_SCHEM_BBOX[4] - COMPACT_SCHEM_BBOX[1] + 1,
            COMPACT_SCHEM_BBOX[5] - COMPACT_SCHEM_BBOX[2] + 1,
        ],
        "gold_blocks": gold_count,
        "illegal_outer_blocks": len(illegal_outer_blocks),
        "summary": world_121.summary(),
        "parts": parts_info,
        "zones": {k: v.to_dict() for k, v in world_121.zones.items()},
        "markers": {k: v.to_dict() for k, v in world_121.markers.items()},
        "lint": lint_report,
        "save_verify": {"1.21.11": sv_121, "26.3": sv_26},
        "roundtrip_verify": rt_ok,
    }
    (exports_dir / "smp_spawn_v4_plugin_coords.json").write_text(json.dumps(plugin_coords, indent=2), encoding="utf-8")

    print("[5/6] Rendering with REAL BlueMap v5.31 CLI...")
    bm_out = ROOT / "preview-ui" / "bluemap_spawn_v4"
    markers_list = [m.to_dict() for m in world_121.markers.values()]
    bm_res = render_bluemap_world(
        world_dir=bm_world_dir,
        out_dir=bm_out,
        map_id="smp_spawn_v4",
        spawn_pos=MAIN_SPAWN_POS,
        markers=markers_list,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.35,
        timeout_s=360,
        java_mem="4G",
        compression="none",
    )
    print(f"      BlueMap CLI: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    print("[6/6] Capturing 5 clean Chrome WebGL2 screenshots...")
    views = [
        {"name": "01_compact_overview_bluemap",     "x": 86, "y": 67,  "z": 87,  "distance": 155, "yaw": 0.35, "pitch": 0.62, "mode": "perspective"},
        {"name": "02_courtyard_tree_bluemap",       "x": 96, "y": 71,  "z": 96,  "distance": 42,  "yaw": 0.46, "pitch": 1.06, "mode": "perspective"},
        {"name": "03_npc_cloister_eyelevel_bluemap","x": 96, "y": 68.5,"z": 84,  "distance": 0,   "yaw": 0.0,  "pitch": 1.54, "mode": "free"},
        {"name": "04_afk_grotto_bluemap",           "x": 64, "y": 65,  "z": 102, "distance": 28,  "yaw": 0.90, "pitch": 0.94, "mode": "perspective"},
        {"name": "05_pvp_plain_vegetation_bluemap", "x": 124,"y": 67,  "z": 124, "distance": 48,  "yaw": 0.55, "pitch": 0.90, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="smp_spawn_v4",
        views=views,
        out_dir=renders_dir,
        width=1280,
        height=720,
        settle_ms=14000,
        hide_ui=True,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")

    ov_png = renders_dir / "01_compact_overview_bluemap.png"
    if ov_png.exists():
        im = Image.open(ov_png).convert("RGB")
        w, h = im.size
        s = min(w, h)
        crop = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((64, 64), Image.LANCZOS)
        crop.save(live_save / "icon.png", format="PNG")
        crop.save(world_dir_26 / "icon.png", format="PNG")

    print(f"DONE in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
