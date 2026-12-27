"""
Compile, lint, export (Sponge v3 .schem, Litematica .litematic, Vanilla .nbt),
round-trip verify, emit plugin_coords.json, and serialize WebGL2 preview data
for all 3 Private Minecraft SMP builds:
  1. smp_main_spawn   @ (0, 64, 0)
  2. smp_koth_arena   @ (500, 64, 0)
  3. smp_pvp_arena    @ (-500, 64, 0)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXPORTS_DIR = os.path.join(HERE, "exports")
PREVIEW_ASSETS_DIR = os.path.join(ROOT, "preview-ui", "assets")
os.makedirs(EXPORTS_DIR, exist_ok=True)
os.makedirs(PREVIEW_ASSETS_DIR, exist_ok=True)

sys.path.insert(0, HERE)
from world_mcp_engine import verify_exports
from generators import build_spawn, build_koth, build_pvp_arena

SPECS = [
    {
        "key": "smp_spawn",
        "module": build_spawn,
        "lint_args": {},
    },
    {
        "key": "smp_koth",
        "module": build_koth,
        "lint_args": {
            "require_sealed_perimeter": True,
            "min_wall_height": 12,
            "perimeter_margin": 2,
            "max_outer_y": 6,
            "center_pos": (56, 56),
            "inner_radius": 17.5,
            "symmetric_spawn_kinds": ["koth_entry"],
        },
    },
    {
        "key": "smp_pvp",
        "module": build_pvp_arena,
        "lint_args": {
            "require_sealed_perimeter": True,
            "min_wall_height": 12,
            "perimeter_margin": 1,
            "center_pos": (37, 37),
            "symmetric_spawn_kinds": ["spawn_1v1", "spawn_2v2", "spawn_ffa"],
        },
    },
]


def main():
    plugin_manifest = {
        "project": "Private Minecraft SMP — Spawn, KOTH & Multipurpose PvP Arena",
        "dataVersion": 5023,
        "targetMinecraft": "1.21.4 – 26.4.1 (exported with 26.3 DataVersion 5023)",
        "worldPlacement": {},
        "builds": {},
    }
    preview_bundle = {}
    summary_rows = []

    for spec in SPECS:
        key = spec["key"]
        wb = spec["module"].build()
        solved = wb.solve_blockstates()
        lint = wb.lint_smp_build(**spec["lint_args"])
        if not lint["passed"]:
            raise SystemExit(f"LINT FAILED for {wb.name}: {json.dumps(lint, indent=2)}")

        schem_p = os.path.join(EXPORTS_DIR, f"{wb.name}.schem")
        lite_p = os.path.join(EXPORTS_DIR, f"{wb.name}.litematic")
        nbt_p = os.path.join(EXPORTS_DIR, f"{wb.name}.nbt")

        wb.export_sponge_v3(schem_p, data_version=5023)
        wb.export_litematic(lite_p, data_version=5023)
        wb.export_vanilla_nbt(nbt_p, data_version=5023)
        rt = verify_exports(wb, schem_p, lite_p, nbt_p)

        ox, oy, oz = wb.world_origin
        plugin_manifest["worldPlacement"][wb.name] = {
            "origin": [ox, oy, oz],
            "bounds_min": [ox, oy, oz],
            "bounds_max": [ox + wb.sx - 1, oy + wb.sy - 1, oz + wb.sz - 1],
            "dimensions": [wb.sx, wb.sy, wb.sz],
        }
        plugin_manifest["builds"][wb.name] = {
            "lint": lint,
            "solver": solved,
            "exports": rt,
            "markers": wb.markers,
        }

        prev = wb.to_preview_payload()
        preview_bundle[key] = prev
        summary_rows.append((wb.name, lint, rt, prev["exposedVoxels"], len(prev["dataB64"])))
        print(
            f"[OK] {wb.name}: {lint['dimensions']} | {lint['non_air_blocks']:,} blocks | "
            f"{prev['exposedVoxels']:,} exposed ({len(prev['dataB64'])//1024} KB b64) | "
            f"floating={lint['floating_blocks']} gaps={lint['perimeter_gaps']} "
            f"lights={lint['light_emitters']} markers={lint['markers_count']} | "
            f"RT: schem={rt['schem_v3']['bytes']:,}B lite={rt['litematic']['bytes']:,}B nbt={rt['vanilla_nbt']['bytes']:,}B"
        )

    coords_path = os.path.join(HERE, "plugin_coords.json")
    with open(coords_path, "w", encoding="utf-8") as f:
        json.dump(plugin_manifest, f, indent=2)

    preview_js_path = os.path.join(PREVIEW_ASSETS_DIR, "smp_builds_data.js")
    with open(preview_js_path, "w", encoding="utf-8") as f:
        f.write("window.SMP_BUILDS = ")
        json.dump(preview_bundle, f, separators=(",", ":"))
        f.write(";\n")

    print(f"\nWrote plugin manifest: {coords_path} ({os.path.getsize(coords_path):,} B)")
    print(f"Wrote preview bundle:  {preview_js_path} ({os.path.getsize(preview_js_path):,} B)")


if __name__ == "__main__":
    main()
