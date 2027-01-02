"""
Extract authentic Minecraft block & entity textures from the user's local
Minecraft client JAR (prefers 26.3.jar) and pack them into:
  - preview-ui/assets/blocks_atlas.png
  - preview-ui/assets/entities_atlas.png
  - preview-ui/assets/atlas_data.js  (window.MC_ATLAS with base64 PNGs + UV rects)
"""
import base64
import io
import json
import os
import zipfile
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PREVIEW_DIR = os.path.dirname(HERE)
ASSETS_DIR = os.path.join(PREVIEW_DIR, "assets")
os.makedirs(ASSETS_DIR, exist_ok=True)


def find_mc_jar():
    appdata = os.environ.get("APPDATA", "")
    versions_dir = os.path.join(appdata, ".minecraft", "versions")
    preferred = ["26.3", "26.4.1", "26.2", "26.1.2", "1.21.11", "1.21.4"]
    for ver in preferred:
        p = os.path.join(versions_dir, ver, f"{ver}.jar")
        if os.path.exists(p):
            return ver, p
    raise FileNotFoundError(f"No local Minecraft JAR found under {versions_dir}")


def read_png(zf, path):
    with zf.open(path) as f:
        return Image.open(io.BytesIO(f.read())).convert("RGBA")


def crop_first_frame(img):
    w, h = img.size
    if h > w:
        return img.crop((0, 0, w, w))
    return img


def tint_image(img, rgb, alpha_override=None):
    tr, tg, tb = rgb
    px = img.load()
    out = Image.new("RGBA", img.size)
    opx = out.load()
    w, h = img.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if alpha_override is not None and a > 0:
                a = int(a * alpha_override)
            opx[x, y] = (
                int(r * tr / 255),
                int(g * tg / 255),
                int(b * tb / 255),
                a,
            )
    return out


def sample_plains_colormap(zf, cmap_name, fallback_rgb):
    path = f"assets/minecraft/textures/colormap/{cmap_name}.png"
    if path not in zf.namelist():
        return fallback_rgb
    cm = read_png(zf, path)
    # Standard Plains: temperature=0.8, downfall=0.4 -> adjDownfall = 0.32
    t = 0.8
    d = 0.4 * t
    cx = int((1.0 - t) * 255)
    cy = int((1.0 - d) * 255)
    r, g, b, _ = cm.getpixel((cx, cy))
    return (r, g, b)


# Verified 26.3 block tile specs: (alias, jar_name, tint_kind)
BLOCK_TILES = [
    # Stone / Masonry
    ("polished_deepslate", "polished_deepslate", None),
    ("deepslate_tiles", "deepslate_tiles", None),
    ("deepslate_bricks", "deepslate_bricks", None),
    ("stone_bricks", "stone_bricks", None),
    ("cracked_stone_bricks", "cracked_stone_bricks", None),
    ("mossy_stone_bricks", "mossy_stone_bricks", None),
    ("cobblestone", "cobblestone", None),
    ("calcite", "calcite", None),
    ("tuff", "tuff", None),
    ("tuff_bricks", "tuff_bricks", None),
    ("polished_basalt_side", "polished_basalt_side", None),
    ("polished_basalt_top", "polished_basalt_top", None),
    ("blackstone", "blackstone", None),
    ("blackstone_top", "blackstone_top", None),
    ("gilded_blackstone", "gilded_blackstone", None),
    ("crying_obsidian", "crying_obsidian", None),
    ("obsidian", "obsidian", None),
    ("nether_bricks", "nether_bricks", None),
    ("red_nether_bricks", "red_nether_bricks", None),
    ("diorite", "diorite", None),
    ("polished_diorite", "polished_diorite", None),

    # Terrain / Nature
    ("moss_block", "moss_block", None),
    ("dirt", "dirt", None),
    ("grass_block_top", "grass_block_top", "grass"),
    ("grass_block_side", "grass_block_side", "grass_side"),
    ("snow", "snow", None),
    ("packed_ice", "packed_ice", None),
    ("blue_ice", "blue_ice", None),
    ("water_still", "water_still", "water"),
    ("lava_still", "lava_still", None),
    ("magma", "magma", None),

    # Wood / Plaster / Barrel
    ("spruce_log", "spruce_log", None),
    ("spruce_log_top", "spruce_log_top", None),
    ("spruce_planks", "spruce_planks", None),
    ("spruce_trapdoor", "spruce_trapdoor", None),
    ("oak_log", "oak_log", None),
    ("oak_log_top", "oak_log_top", None),
    ("oak_planks", "oak_planks", None),
    ("pale_oak_log", "pale_oak_log", None),
    ("pale_oak_planks", "pale_oak_planks", None),
    ("poplar_log", "poplar_log", None),
    ("poplar_log_top", "poplar_log_top", None),
    ("poplar_planks", "poplar_planks", None),
    ("cherry_log", "cherry_log", None),
    ("cherry_log_top", "cherry_log_top", None),
    ("cherry_planks", "cherry_planks", None),
    ("bone_block_side", "bone_block_side", None),
    ("bone_block_top", "bone_block_top", None),
    ("barrel_side", "barrel_side", None),
    ("barrel_top", "barrel_top", None),
    ("barrel_bottom", "barrel_bottom", None),

    # Leaves / Foliage
    ("cherry_leaves", "cherry_leaves", None),
    ("oak_leaves", "oak_leaves", "foliage"),
    ("orange_poplar_leaves", "orange_poplar_leaves", None),
    ("red_poplar_leaves", "red_poplar_leaves", None),
    ("yellow_poplar_leaves", "yellow_poplar_leaves", None),

    # Copper / Metal / Roof
    ("gold_block", "gold_block", None),
    ("iron_block", "iron_block", None),
    ("copper_block", "copper_block", None),
    ("exposed_copper", "exposed_copper", None),
    ("weathered_copper", "weathered_copper", None),
    ("oxidized_copper", "oxidized_copper", None),
    ("cut_copper", "cut_copper", None),
    ("oxidized_cut_copper", "oxidized_cut_copper", None),
    ("copper_grate", "copper_grate", None),
    ("oxidized_copper_grate", "oxidized_copper_grate", None),
    ("copper_bulb_lit", "copper_bulb_lit", None),
    ("dark_prismarine", "dark_prismarine", None),
    ("prismarine_bricks", "prismarine_bricks", None),

    # Wool / Concrete / Terracotta / Nether
    ("red_wool", "red_wool", None),
    ("pink_wool", "pink_wool", None),
    ("white_wool", "white_wool", None),
    ("white_concrete", "white_concrete", None),
    ("cyan_concrete", "cyan_concrete", None),
    ("magenta_concrete", "magenta_concrete", None),
    ("red_concrete", "red_concrete", None),
    ("orange_terracotta", "orange_terracotta", None),
    ("light_blue_terracotta", "light_blue_terracotta", None),
    ("blue_terracotta", "blue_terracotta", None),
    ("crimson_nylium", "crimson_nylium", None),
    ("crimson_nylium_side", "crimson_nylium_side", None),
    ("crimson_planks", "crimson_planks", None),

    # Glass / Light / Non-full Props
    ("light_blue_stained_glass", "light_blue_stained_glass", None),
    ("lime_stained_glass", "lime_stained_glass", None),
    ("cyan_stained_glass", "cyan_stained_glass", None),
    ("purple_stained_glass", "purple_stained_glass", None),
    ("blue_stained_glass", "blue_stained_glass", None),
    ("orange_stained_glass", "orange_stained_glass", None),
    ("yellow_stained_glass", "yellow_stained_glass", None),
    ("red_stained_glass", "red_stained_glass", None),
    ("magenta_stained_glass", "magenta_stained_glass", None),
    ("honey_block_side", "honey_block_side", None),
    ("honey_block_top", "honey_block_top", None),
    ("shroomlight", "shroomlight", None),
    ("sea_lantern", "sea_lantern", None),
    ("lantern", "lantern", None),
    ("copper_lantern", "copper_lantern", None),
    ("iron_chain", "iron_chain", None),
    ("copper_chain", "copper_chain", None),
    ("iron_bars", "iron_bars", None),
    ("iron_trapdoor", "iron_trapdoor", None),
    ("rail", "rail", None),
    ("torch", "torch", None),
    ("campfire_fire", "campfire_fire", None),
    ("campfire_log_lit", "campfire_log_lit", None),
    ("prismarine", "prismarine", None),
    ("deepslate_top", "deepslate_top", None),
    ("smooth_stone", "smooth_stone", None),
    ("stone", "stone", None),
    ("glowstone", "glowstone", None),
]

# Fallbacks for textures whose exact filename can vary across 1.21–26.3
BLOCK_FALLBACKS = {
    "iron_chain": ["chain", "copper_chain"],
    "red_poplar_leaves": ["orange_poplar_leaves", "oak_leaves"],
    "yellow_poplar_leaves": ["orange_poplar_leaves", "oak_leaves"],
    "copper_lantern": ["lantern"],
    "copper_chain": ["iron_chain", "chain"],
}

ENTITY_SPECS = [
    # (alias, path, x, y, w, h) inside 512x384 atlas
    ("iron_golem",   "assets/minecraft/textures/entity/iron_golem/iron_golem.png",               0,   0, 128, 128),
    ("chest_normal", "assets/minecraft/textures/entity/chest/normal.png",                      128,   0,  64,  64),
    ("chest_copper", "assets/minecraft/textures/entity/chest/copper.png",                      192,   0,  64,  64),
    ("villager",     "assets/minecraft/textures/entity/villager/villager.png",                 256,   0,  64,  64),
    ("copper_golem", "assets/minecraft/textures/entity/copper_golem/copper_golem.png",         320,   0,  64,  64),
    ("steve",        "assets/minecraft/textures/entity/player/wide/steve.png",                 384,   0,  64,  64),
    ("armorstand",   "assets/minecraft/textures/entity/armorstand/armorstand.png",             448,   0,  64,  64),
    ("banner_base",  "assets/minecraft/textures/entity/banner/banner_base.png",                128,  64,  64,  64),
    ("bell_body",    "assets/minecraft/textures/entity/bell/bell_body.png",                    192,  64,  32,  32),
    ("end_crystal",  "assets/minecraft/textures/entity/end_crystal/end_crystal.png",           224,  64,  64,  32),
    ("minecart",     "assets/minecraft/textures/entity/minecart/minecart.png",                 288,  64,  64,  32),
    ("armor_gold",   "assets/minecraft/textures/entity/equipment/humanoid/gold.png",           352,  64,  64,  32),
    ("armor_iron",   "assets/minecraft/textures/entity/equipment/humanoid/iron.png",           416,  64,  64,  32),
]


def main():
    ver, jar_path = find_mc_jar()
    print(f"Using Minecraft JAR: {ver} ({jar_path})")

    cols = 16
    rows = (len(BLOCK_TILES) + cols - 1) // cols
    tile_sz = 16
    block_w, block_h = cols * tile_sz, rows * tile_sz
    block_atlas = Image.new("RGBA", (block_w, block_h), (0, 0, 0, 0))
    tiles_meta = {}
    missing_blocks = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        grass_rgb = sample_plains_colormap(zf, "grass", (121, 192, 90))
        foliage_rgb = sample_plains_colormap(zf, "foliage", (89, 174, 48))
        print(f"Plains colormaps: grass={grass_rgb}, foliage={foliage_rgb}")

        for idx, (alias, jar_name, tint_kind) in enumerate(BLOCK_TILES):
            candidates = [jar_name] + BLOCK_FALLBACKS.get(alias, [])
            resolved = None
            for cand in candidates:
                p = f"assets/minecraft/textures/block/{cand}.png"
                if p in names:
                    resolved = p
                    break
            if not resolved:
                missing_blocks.append(alias)
                continue

            img = crop_first_frame(read_png(zf, resolved))
            if img.size != (16, 16):
                img = img.resize((16, 16), Image.NEAREST)

            if tint_kind == "grass":
                img = tint_image(img, grass_rgb)
            elif tint_kind == "foliage":
                img = tint_image(img, foliage_rgb)
            elif tint_kind == "water":
                img = tint_image(img, (63, 118, 228), alpha_override=0.78)
            elif tint_kind == "grass_side":
                ov_path = "assets/minecraft/textures/block/grass_block_side_overlay.png"
                if ov_path in names:
                    ov = tint_image(crop_first_frame(read_png(zf, ov_path)).resize((16, 16), Image.NEAREST), grass_rgb)
                    base = img.copy()
                    base.alpha_composite(ov)
                    img = base

            cx = (idx % cols) * tile_sz
            cy = (idx // cols) * tile_sz
            block_atlas.paste(img, (cx, cy))
            tiles_meta[alias] = {
                "x": cx, "y": cy, "w": tile_sz, "h": tile_sz,
                "src": os.path.basename(resolved),
            }

        # Entity atlas
        ent_w, ent_h = 512, 128
        ent_atlas = Image.new("RGBA", (ent_w, ent_h), (0, 0, 0, 0))
        ents_meta = {}
        missing_ents = []

        for alias, path, x, y, w, h in ENTITY_SPECS:
            if path not in names:
                missing_ents.append(alias)
                continue
            img = read_png(zf, path)
            if img.size != (w, h):
                # Preserve exact aspect ratio if modern jar resized texture; store actual pasted w/h
                print(f"  NOTE entity {alias} size {img.size} != expected {(w, h)} -> resizing nearest")
                img = img.resize((w, h), Image.NEAREST)
            ent_atlas.paste(img, (x, y))
            ents_meta[alias] = {"x": x, "y": y, "w": w, "h": h, "src": os.path.basename(path)}

    # Save standalone PNGs
    block_png_path = os.path.join(ASSETS_DIR, "blocks_atlas.png")
    ent_png_path = os.path.join(ASSETS_DIR, "entities_atlas.png")
    block_atlas.save(block_png_path, format="PNG", optimize=True)
    ent_atlas.save(ent_png_path, format="PNG", optimize=True)

    # Encode base64 URIs
    buf_b = io.BytesIO()
    block_atlas.save(buf_b, format="PNG", optimize=True)
    b64_blocks = base64.b64encode(buf_b.getvalue()).decode("ascii")

    buf_e = io.BytesIO()
    ent_atlas.save(buf_e, format="PNG", optimize=True)
    b64_ents = base64.b64encode(buf_e.getvalue()).decode("ascii")

    atlas_obj = {
        "mcVersion": ver,
        "blockW": block_w,
        "blockH": block_h,
        "tileSize": tile_sz,
        "tiles": tiles_meta,
        "entityW": ent_w,
        "entityH": ent_h,
        "entities": ents_meta,
        "blockPngDataUri": f"data:image/png;base64,{b64_blocks}",
        "entityPngDataUri": f"data:image/png;base64,{b64_ents}",
    }

    js_path = os.path.join(ASSETS_DIR, "atlas_data.js")
    with open(js_path, "w", encoding="utf-8") as f:
        f.write("window.MC_ATLAS = ")
        json.dump(atlas_obj, f, separators=(",", ":"))
        f.write(";\n")

    print(f"Packed {len(tiles_meta)} block tiles ({block_w}x{block_h}, {os.path.getsize(block_png_path):,} B PNG)")
    print(f"Packed {len(ents_meta)} entity sheets ({ent_w}x{ent_h}, {os.path.getsize(ent_png_path):,} B PNG)")
    print(f"Wrote {js_path} ({os.path.getsize(js_path):,} B)")
    print(f"Missing blocks: {missing_blocks}")
    print(f"Missing entities: {missing_ents}")


if __name__ == "__main__":
    main()
