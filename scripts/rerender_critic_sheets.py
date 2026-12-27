"""Fast re-render of critic ortho & upright POV contact sheets from exported .schem POIs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from world_mcp.codecs import load_sponge_v3
from world_mcp.renderer import _render_fpv_panel, render_ortho_contact_sheet
from world_mcp.sparse_world import SparseWorld


def main() -> None:
    meta = json.loads((ROOT / "exports" / "plugin_coords.json").read_text(encoding="utf-8"))
    out = ROOT / "exports" / "critic_package"
    out.mkdir(parents=True, exist_ok=True)

    zone_map = {
        "spawn_district": ("Main_Spawn_District", 2),
        "koth_canyon": ("Canyon_KOTH_Arena", 3),
        "pvp_colosseum": ("Colosseum_PvP_Arena", 4),
    }
    cache: dict[str, SparseWorld] = {}

    for name, (zkey, idx) in zone_map.items():
        (sx, sy, sz), _, voxels = load_sponge_v3(ROOT / "exports" / f"{name}.schem")
        w = SparseWorld(name=name, size_x=sx, size_y=sy, size_z=sz, target_version="26.3")
        for (x, y, z), st in voxels.items():
            w.set(x, y, z, st)
        cache[name] = w
        res = render_ortho_contact_sheet(
            w, (0, 0, 0, sx - 1, sy - 1, sz - 1),
            out / f"{idx:02d}_{name}_ortho_sheet.png",
            title=name,
        )
        print(f"ortho {name}: {res}")

    sheet = Image.new("RGB", (640, 360), (14, 18, 26))
    panels = [
        ("spawn_district", "Main_Spawn", "Main_Spawn_District"),
        ("spawn_district", "NPC_Guide", "Main_Spawn_District"),
        ("koth_canyon", "KOTH_Capture", "Canyon_KOTH_Arena"),
        ("pvp_colosseum", "1v1_Red", "Colosseum_PvP_Arena"),
    ]
    for i, (sname, mname, zkey) in enumerate(panels):
        w = cache[sname]
        bbox = meta["zones"][zkey]["bbox"]
        m = meta["markers"][mname]
        lx, ly, lz = m["pos"][0] - bbox[0], m["pos"][1] - bbox[1], m["pos"][2] - bbox[2]
        kind = m["kind"]
        tile = _render_fpv_panel(
            w,
            (lx + 0.5, ly + 1.62, lz + 0.5),
            yaw_deg=float(m["facing_yaw"]),
            pitch_deg=-5.0,
            width=320,
            height=180,
            label=f"POV: {mname} ({kind})",
        )
        sheet.paste(tile, ((i % 2) * 320, (i // 2) * 180))
    pov_path = out / "99_player_pov_sheet.png"
    sheet.save(pov_path)
    print(f"pov saved: {pov_path}")


if __name__ == "__main__":
    main()
