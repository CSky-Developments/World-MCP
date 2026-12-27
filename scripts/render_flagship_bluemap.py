"""Re-bake SkyLight/BlockLight onto exports/flagship_smp_1024_world/, render via real BlueMap v5.31 CLI,
and capture high-resolution real-engine 3D screenshots via headless Playwright Chromium.
"""
from __future__ import annotations

import json
import math
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.bluemap_engine import capture_bluemap_screenshots, render_bluemap_world
from world_mcp.codecs import (
    B,
    BA,
    COMP,
    LIST,
    TAG_COMPOUND,
    TAG_STRING,
    STR,
    _pack_nibbles_4096,
    _python_val_to_nbt,
    _unpack_non_spanning_longs,
    nbt_dumps,
    nbt_loads,
)
from world_mcp.registry import format_blockstate, get_registry


def _light_mca_file(mca_path: Path, reg) -> int:
    """Fast in-place SkyLight + BlockLight baker for an existing Anvil .mca region file."""
    raw = mca_path.read_bytes()
    locations = bytearray(4096)
    timestamps = bytearray(raw[4096:8192])
    body = bytearray()
    sector_cursor = 2
    chunks_updated = 0

    for i in range(1024):
        off_idx = i * 4
        sector_offset = (raw[off_idx] << 16) | (raw[off_idx + 1] << 8) | raw[off_idx + 2]
        sectors = raw[off_idx + 3]
        if sector_offset == 0 or sectors == 0:
            continue
        pos = sector_offset * 4096
        length, comp = struct.unpack_from(">IB", raw, pos)
        payload = raw[pos + 5 : pos + 4 + length]
        if comp != 2:
            # Copy unchanged
            chunk_bytes = raw[pos : pos + 4 + length]
        else:
            _, chunk = nbt_loads(zlib.decompress(payload))
            sections = chunk.get("sections", [])
            if sections:
                sec_by_y = {int(s["Y"]): s for s in sections}
                max_sy = max(sec_by_y.keys())
                # Add all-air sky cap section above top solid section if absent
                if max_sy + 1 < 20 and (max_sy + 1) not in sec_by_y:
                    sec_by_y[max_sy + 1] = {
                        "Y": max_sy + 1,
                        "block_states": {"palette": [{"Name": "minecraft:air"}]},
                        "biomes": {"palette": ["minecraft:meadow"]},
                    }
                    sections = list(sections) + [sec_by_y[max_sy + 1]]

                col_sky = np.full((16, 16), 15, dtype=np.int16)
                for sy in sorted(sec_by_y.keys(), reverse=True):
                    sec = sec_by_y[sy]
                    bs = sec["block_states"]
                    pal_raw = bs["palette"]
                    pal = [format_blockstate(e["Name"], e.get("Properties"), namespace=True) for e in pal_raw]
                    if len(pal) == 1 and reg.is_air(pal[0]):
                        sky_arr = np.broadcast_to(col_sky[None, :, :], (16, 16, 16)).copy()
                        sec["SkyLight"] = _pack_nibbles_4096(sky_arr)
                        sec["BlockLight"] = bytes(2048)
                        continue
                    if len(pal) == 1:
                        arr = np.zeros(4096, dtype=np.int32).reshape((16, 16, 16))
                    else:
                        bits = max(4, math.ceil(math.log2(len(pal))))
                        arr = np.array(_unpack_non_spanning_longs(bs["data"], 4096, bits), dtype=np.int32).reshape((16, 16, 16))
                    pal_op = np.array([reg.is_full_opaque(s) for s in pal], dtype=bool)
                    pal_att = np.array(
                        [15 if reg.is_full_opaque(s) else (2 if (reg.is_liquid(s) or reg.shape_of(s) == "leaves") else 0) for s in pal],
                        dtype=np.int16,
                    )
                    pal_emit = np.array([reg.light_level(s) for s in pal], dtype=np.int16)
                    sky_arr = np.zeros((16, 16, 16), dtype=np.int16)
                    for ly in range(15, -1, -1):
                        sl = arr[ly]
                        col_sky = np.where(pal_op[sl], 0, np.maximum(0, col_sky - pal_att[sl]))
                        sky_arr[ly] = col_sky
                    for _ in range(2):
                        nb_s = np.zeros_like(sky_arr)
                        nb_s[1:, :, :] = np.maximum(nb_s[1:, :, :], sky_arr[:-1, :, :])
                        nb_s[:-1, :, :] = np.maximum(nb_s[:-1, :, :], sky_arr[1:, :, :])
                        nb_s[:, 1:, :] = np.maximum(nb_s[:, 1:, :], sky_arr[:, :-1, :])
                        nb_s[:, :-1, :] = np.maximum(nb_s[:, :-1, :], sky_arr[:, 1:, :])
                        nb_s[:, :, 1:] = np.maximum(nb_s[:, :, 1:], sky_arr[:, :, :-1])
                        nb_s[:, :, :-1] = np.maximum(nb_s[:, :, :-1], sky_arr[:, :, 1:])
                        sky_arr = np.maximum(sky_arr, np.maximum(0, nb_s - 1))
                    sec["SkyLight"] = _pack_nibbles_4096(sky_arr)

                    if np.any(pal_emit > 0):
                        blk_arr = pal_emit[arr].copy()
                        for _ in range(3):
                            nb = np.zeros_like(blk_arr)
                            nb[1:, :, :] = np.maximum(nb[1:, :, :], blk_arr[:-1, :, :])
                            nb[:-1, :, :] = np.maximum(nb[:-1, :, :], blk_arr[1:, :, :])
                            nb[:, 1:, :] = np.maximum(nb[:, 1:, :], blk_arr[:, :-1, :])
                            nb[:, :-1, :] = np.maximum(nb[:, :-1, :], blk_arr[:, 1:, :])
                            nb[:, :, 1:] = np.maximum(nb[:, :, 1:], blk_arr[:, :, :-1])
                            nb[:, :, :-1] = np.maximum(nb[:, :, :-1], blk_arr[:, :, 1:])
                            blk_arr = np.maximum(blk_arr, np.maximum(0, nb - 1))
                        sec["BlockLight"] = _pack_nibbles_4096(blk_arr)
                    else:
                        sec["BlockLight"] = bytes(2048)

                # Rebuild sections list preserving exact Y order and proper NBT byte/longarray types
                rebuilt_secs = []
                for sy in sorted(sec_by_y.keys()):
                    s = sec_by_y[sy]
                    bs = s["block_states"]
                    pal_nbt = []
                    for pe in bs["palette"]:
                        pd = {"Name": STR(pe["Name"])}
                        if pe.get("Properties"):
                            pd["Properties"] = COMP({k: STR(str(v)) for k, v in pe["Properties"].items()})
                        pal_nbt.append(COMP(pd))
                    bs_d = {"palette": LIST(TAG_COMPOUND, pal_nbt)}
                    if "data" in bs:
                        from world_mcp.codecs import LA
                        bs_d["data"] = LA(bs["data"])
                    bi = s["biomes"]
                    bi_d = {"palette": LIST(TAG_STRING, [STR(x) for x in bi["palette"]])}
                    if "data" in bi:
                        from world_mcp.codecs import LA
                        bi_d["data"] = LA(bi["data"])
                    rebuilt_secs.append(COMP({
                        "Y": B(sy),
                        "block_states": COMP(bs_d),
                        "biomes": COMP(bi_d),
                        "SkyLight": BA(s["SkyLight"]),
                        "BlockLight": BA(s["BlockLight"]),
                    }))
                chunk["sections"] = rebuilt_secs
            chunk["isLightOn"] = B(1)
            # Re-serialize full chunk compound with exact NBT types
            from world_mcp.codecs import I, L, LA
            hm_d = {k: LA(v) for k, v in chunk["Heightmaps"].items()}
            root_tag = COMP({
                "DataVersion": I(int(chunk["DataVersion"])),
                "xPos": I(int(chunk["xPos"])),
                "yPos": I(int(chunk["yPos"])),
                "zPos": I(int(chunk["zPos"])),
                "Status": STR(chunk.get("Status", "minecraft:full")),
                "LastUpdate": L(int(chunk.get("LastUpdate", 0))),
                "InhabitedTime": L(int(chunk.get("InhabitedTime", 0))),
                "isLightOn": B(1),
                "Heightmaps": COMP(hm_d),
                "sections": LIST(TAG_COMPOUND, chunk["sections"]),
                "block_entities": _python_val_to_nbt(chunk.get("block_entities", [])),
                "entities": LIST(TAG_COMPOUND, []),
                "block_ticks": LIST(TAG_COMPOUND, []),
                "fluid_ticks": LIST(TAG_COMPOUND, []),
            })
            zdata = zlib.compress(nbt_dumps("", root_tag), level=3)
            chunk_bytes = struct.pack(">IB", len(zdata) + 1, 2) + zdata

        n_sec = (len(chunk_bytes) + 4095) // 4096
        pad = n_sec * 4096 - len(chunk_bytes)
        body.extend(chunk_bytes)
        if pad > 0:
            body.extend(b"\x00" * pad)
        locations[off_idx] = (sector_cursor >> 16) & 0xFF
        locations[off_idx + 1] = (sector_cursor >> 8) & 0xFF
        locations[off_idx + 2] = sector_cursor & 0xFF
        locations[off_idx + 3] = min(255, n_sec)
        sector_cursor += n_sec
        chunks_updated += 1

    with open(mca_path, "wb") as f:
        f.write(locations)
        f.write(timestamps)
        f.write(body)
    return chunks_updated


def main() -> None:
    t0 = time.perf_counter()
    world_dir = ROOT / "exports" / "flagship_smp_1024_world"
    reg_dir = world_dir / "dimensions" / "minecraft" / "overworld" / "region"
    meta = json.loads((ROOT / "exports" / "plugin_coords.json").read_text(encoding="utf-8"))
    markers = list(meta["markers"].values())

    print("[1/3] Baking real SkyLight & BlockLight into 4 Anvil .mca region files...")
    reg = get_registry()
    total_chunks = 0
    for mp in sorted(reg_dir.glob("*.mca")):
        c = _light_mca_file(mp, reg)
        total_chunks += c
        print(f"      Lit {mp.name}: {c} chunks")
    print(f"      Lighting complete ({total_chunks} chunks) in {time.perf_counter() - t0:.1f}s")

    print("[2/3] Running real BlueMap v5.31 CLI render (Minecraft 26.3 official models & textures)...")
    bm_out = ROOT / "preview-ui" / "bluemap_build"
    bm_res = render_bluemap_world(
        world_dir=world_dir,
        out_dir=bm_out,
        map_id="world",
        spawn_pos=(480, 79, 548),
        markers=markers,
        mc_version="26.3",
        force_render=True,
        ignore_missing_light_data=False,
        ambient_light=0.22,
        timeout_s=480,
        java_mem="4G",
        compression="none",
    )
    print(f"      BlueMap result: ok={bm_res['ok']} rc={bm_res['returncode']} elapsed={bm_res['elapsed_s']}s prbm={bm_res['prbm_tiles']} png={bm_res['png_tiles']}")
    if not bm_res["ok"]:
        print("STDOUT:", bm_res["stdout_tail"])
        print("STDERR:", bm_res["stderr_tail"])
        sys.exit(1)

    print("[3/3] Capturing high-res real-engine 3D screenshots via Playwright Chromium...")
    views = [
        {"name": "01_world_overview_bluemap", "x": 512, "y": 78, "z": 512, "distance": 760, "yaw": 0.45, "pitch": 0.72, "mode": "perspective"},
        {"name": "02_spawn_citadel_bluemap", "x": 484, "y": 84, "z": 502, "distance": 135, "yaw": 0.35, "pitch": 0.56, "mode": "perspective"},
        {"name": "03_harbor_ship_bluemap", "x": 492, "y": 70, "z": 712, "distance": 105, "yaw": 2.45, "pitch": 0.54, "mode": "perspective"},
        {"name": "04_koth_canyon_bluemap", "x": 240, "y": 82, "z": 290, "distance": 135, "yaw": 0.68, "pitch": 0.62, "mode": "perspective"},
        {"name": "05_pvp_colosseum_bluemap", "x": 780, "y": 84, "z": 310, "distance": 120, "yaw": 0.85, "pitch": 0.58, "mode": "perspective"},
        {"name": "06_spawn_street_pov_bluemap", "x": 480, "y": 81, "z": 526, "distance": 42, "yaw": 0.0, "pitch": 0.24, "mode": "perspective"},
    ]
    ss_res = capture_bluemap_screenshots(
        web_dir=bm_res["web_dir"],
        map_id="world",
        views=views,
        out_dir=ROOT / "exports" / "bluemap_renders",
        width=1280,
        height=720,
        settle_ms=6500,
    )
    print(f"      Screenshots: ok={ss_res['ok']} count={len(ss_res['captured'])} errors={len(ss_res['console_errors'])}")
    if ss_res["console_errors"]:
        print("      Console errors:", ss_res["console_errors"][:5])
    print(f"DONE in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
