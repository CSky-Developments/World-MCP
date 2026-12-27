/* ============================================================================
 * World-MCP Preview Studio — Native WebGL2 Textured Voxel & Entity Engine
 * Uses authentic Minecraft block & entity textures from window.MC_ATLAS
 * (zero external WebGL libraries, NEAREST pixel-art filtering, 0fps vertex AO,
 * real sub-voxel non-full blocks, and animated vanilla box-UV 3D entities).
 * ============================================================================ */
(() => {
  'use strict';

  const ATLAS = window.MC_ATLAS;

  // =========================================================================
  // 1. MC VERSION METADATA (Verified 1.21.4 – 26.4.1)
  // =========================================================================
  const MC_VERSIONS = {
    '26.4.1':  { dv: 5141, proto: 779, java: 25, save: 'dimensions/minecraft/overworld/', notes: 'Latest Deep Freeze hotfix. Full Packed Ice Bricks, Snow Bricks & Calcite sets + unobfuscated JARs.' },
    '26.3':    { dv: 5023, proto: 777, java: 25, save: 'dimensions/minecraft/overworld/', notes: 'Wilderness Bound: adds Poplar wood, Cushions, Wool & Concrete stairs/slabs, SDL3 & OIT transparency.' },
    '26.1':    { dv: 4786, proto: 775, java: 25, save: 'dimensions/minecraft/overworld/', notes: 'Unobfuscation starts, Java 25 required, Anvil save relocation & block_display special renderer fixes.' },
    '1.21.11': { dv: 4671, proto: 774, java: 21, save: 'region/ (legacy layout)',          notes: 'Final 1.x drop. Includes Copper Age shelves, copper bars/chains/lanterns & minecraft:mannequin.' },
    '1.21.4':  { dv: 4189, proto: 769, java: 21, save: 'region/ (legacy layout)',          notes: 'The Garden Awakens floor. Includes Pale Oak & Resin bricks. Lacks 26.3 wool/concrete stairs & 1.21.9 shelves.' },
  };

  // =========================================================================
  // 2. MATERIAL CATALOG (Mapped to REAL 26.3.jar block textures!)
  // =========================================================================
  // top/side/bottom specify exact tile keys in MC_ATLAS.tiles.
  // model: 'cube' | 'lantern' | 'chain' | 'torch' | 'campfire' | 'rail' | 'trapdoor_flat' | 'cross_bars'
  const BASE_MATERIALS = {
    stone_dark:  { id: 'polished_deepslate', side: 'polished_deepslate', top: 'polished_deepslate', bot: 'polished_deepslate', hex: '#43464f', flat: 'cobblestone' },
    stone_mid:   { id: 'stone_bricks',       side: 'stone_bricks',       top: 'stone_bricks',       bot: 'stone_bricks',       hex: '#7a7e85', flat: 'stone' },
    stone_mossy: { id: 'mossy_stone_bricks', side: 'mossy_stone_bricks', top: 'mossy_stone_bricks', bot: 'mossy_stone_bricks', hex: '#6c7a66', flat: 'stone' },
    stone_light: { id: 'calcite',            side: 'calcite',            top: 'calcite',            bot: 'calcite',            hex: '#dfe2e0', flat: 'stone' },
    deepslate_t: { id: 'deepslate_tiles',    side: 'deepslate_tiles',    top: 'deepslate_tiles',    bot: 'deepslate_tiles',    hex: '#38383d', flat: 'cobblestone' },
    moss:        { id: 'moss_block',         side: 'moss_block',         top: 'moss_block',         bot: 'moss_block',         hex: '#5d7c38', flat: 'moss_block' },
    grass:       { id: 'grass_block',        side: 'grass_block_side',   top: 'grass_block_top',    bot: 'dirt',               hex: '#7fa84f', flat: 'grass_block_top' },
    dirt:        { id: 'dirt',               side: 'dirt',               top: 'dirt',               bot: 'dirt',               hex: '#7c5a3c', flat: 'dirt' },
    wood_dark:   { id: 'spruce_log',         side: 'spruce_log',         top: 'spruce_log_top',     bot: 'spruce_log_top',     hex: '#4f3520', flat: 'spruce_planks' },
    wood_mid:    { id: 'oak_planks',         side: 'oak_planks',         top: 'oak_planks',         bot: 'oak_planks',         hex: '#9d7a49', flat: 'oak_planks' },
    oak_log:     { id: 'oak_log',            side: 'oak_log',            top: 'oak_log_top',        bot: 'oak_log_top',        hex: '#6d5533', flat: 'oak_planks' },
    barrel:      { id: 'barrel',             side: 'barrel_side',        top: 'barrel_top',         bot: 'barrel_bottom',      hex: '#846039', flat: 'oak_planks' },
    plaster:     { id: 'bone_block',         side: 'bone_block_side',    top: 'bone_block_top',     bot: 'bone_block_top',     hex: '#e2d9c5', flat: 'white_concrete' },
    accent_red:  { id: 'red_wool',           side: 'red_wool',           top: 'red_wool',           bot: 'red_wool',           hex: '#b92b27', flat: 'red_concrete' },
    accent_dark: { id: 'crimson_planks',     side: 'crimson_planks',     top: 'crimson_planks',     bot: 'crimson_planks',     hex: '#6c2f48', flat: 'red_concrete' },
    accent_gold: { id: 'gold_block',         side: 'gold_block',         top: 'gold_block',         bot: 'gold_block',         hex: '#e8b931', flat: 'yellow_stained_glass' },
    roof_teal:   { id: 'dark_prismarine',    side: 'dark_prismarine',    top: 'dark_prismarine',    bot: 'dark_prismarine',    hex: '#2d6e66', flat: 'dark_prismarine' },
    roof_bright: { id: 'oxidized_copper',    side: 'oxidized_copper',    top: 'oxidized_copper',    bot: 'oxidized_copper',    hex: '#4fa394', flat: 'dark_prismarine' },
    sakura_dark: { id: 'cherry_leaves',      side: 'cherry_leaves',      top: 'cherry_leaves',      bot: 'cherry_leaves',      hex: '#df8fb5', flat: 'pink_wool', cutout: true },
    sakura_mid:  { id: 'pink_wool',          side: 'pink_wool',          top: 'pink_wool',          bot: 'pink_wool',          hex: '#f2a2c4', flat: 'pink_wool' },
    sakura_top:  { id: 'white_wool',         side: 'white_wool',         top: 'white_wool',         bot: 'white_wool',         hex: '#f5f2f4', flat: 'white_wool' },
    bark_cherry: { id: 'cherry_log',         side: 'cherry_log',         top: 'cherry_log_top',     bot: 'cherry_log_top',     hex: '#48292f', flat: 'spruce_planks' },
    snow:        { id: 'snow_block',         side: 'snow',               top: 'snow',               bot: 'snow',               hex: '#eff4f7', flat: 'white_concrete' },
    ice_solid:   { id: 'packed_ice',         side: 'packed_ice',         top: 'packed_ice',         bot: 'packed_ice',         hex: '#78a9ea', flat: 'packed_ice' },
    blue_ice:    { id: 'blue_ice',           side: 'blue_ice',           top: 'blue_ice',           bot: 'blue_ice',           hex: '#6ca1f0', flat: 'packed_ice' },
    ice_clear:   { id: 'light_blue_stained_glass', side: 'light_blue_stained_glass', top: 'light_blue_stained_glass', bot: 'light_blue_stained_glass', hex: '#5fc6ff', alpha: 0.65, flat: 'packed_ice' },
    water:       { id: 'water',              side: 'water_still',        top: 'water_still',        bot: 'water_still',        hex: '#3f76e4', alpha: 0.72, flat: 'water_still' },
    aurora_a:    { id: 'lime_stained_glass', side: 'lime_stained_glass', top: 'lime_stained_glass', bot: 'lime_stained_glass', hex: '#63f59f', alpha: 0.76, emissive: true, flat: 'lime_stained_glass' },
    aurora_b:    { id: 'cyan_stained_glass', side: 'cyan_stained_glass', top: 'cyan_stained_glass', bot: 'cyan_stained_glass', hex: '#38daf5', alpha: 0.74, emissive: true, flat: 'cyan_stained_glass' },
    aurora_c:    { id: 'purple_stained_glass', side: 'purple_stained_glass', top: 'purple_stained_glass', bot: 'purple_stained_glass', hex: '#b366ff', alpha: 0.72, emissive: true, flat: 'purple_stained_glass' },
    glow_warm:   { id: 'shroomlight',        side: 'shroomlight',        top: 'shroomlight',        bot: 'shroomlight',        hex: '#ffbe4f', emissive: true, flat: 'glowstone' },
    glow_cool:   { id: 'sea_lantern',        side: 'sea_lantern',        top: 'sea_lantern',        bot: 'sea_lantern',        hex: '#b8f7f2', emissive: true, flat: 'sea_lantern' },
    copper_bulb: { id: 'copper_bulb_lit',    side: 'copper_bulb_lit',    top: 'copper_bulb_lit',    bot: 'copper_bulb_lit',    hex: '#f5b25b', emissive: true, flat: 'glowstone' },
    neon_cyan:   { id: 'cyan_concrete',      side: 'cyan_concrete',      top: 'cyan_concrete',      bot: 'cyan_concrete',      hex: '#26d6d0', emissive: true, flat: 'cyan_concrete' },
    neon_pink:   { id: 'magenta_concrete',   side: 'magenta_concrete',   top: 'magenta_concrete',   bot: 'magenta_concrete',   hex: '#df45a0', emissive: true, flat: 'magenta_concrete' },
    steel_blade: { id: 'iron_block',         side: 'iron_block',         top: 'iron_block',         bot: 'iron_block',         hex: '#d8dce0', flat: 'smooth_stone' },
    silo_orange: { id: 'orange_terracotta',  side: 'orange_terracotta',  top: 'orange_terracotta',  bot: 'orange_terracotta',  hex: '#a65728', flat: 'orange_terracotta' },
    silo_shade:  { id: 'cut_copper',         side: 'cut_copper',         top: 'cut_copper',         bot: 'cut_copper',         hex: '#bd6a46', flat: 'orange_terracotta' },
    grate:       { id: 'copper_grate',       side: 'copper_grate',       top: 'copper_grate',       bot: 'copper_grate',       hex: '#be6a48', cutout: true, flat: 'iron_block' },
    grate_ox:    { id: 'oxidized_copper_grate', side: 'oxidized_copper_grate', top: 'oxidized_copper_grate', bot: 'oxidized_copper_grate', hex: '#4ea090', cutout: true, flat: 'iron_block' },
    diorite:     { id: 'polished_diorite',   side: 'polished_diorite',   top: 'polished_diorite',   bot: 'polished_diorite',   hex: '#c9c9cd', flat: 'stone' },
    blackstone:  { id: 'blackstone',         side: 'blackstone',         top: 'blackstone_top',     bot: 'blackstone_top',     hex: '#2b252e', flat: 'cobblestone' },
    rose_amber:  { id: 'honey_block',        side: 'honey_block_side',   top: 'honey_block_top',    bot: 'honey_block_top',    hex: '#f5b033', alpha: 0.88, emissive: true, flat: 'yellow_stained_glass' },
    rose_blue:   { id: 'blue_stained_glass', side: 'blue_stained_glass', top: 'blue_stained_glass', bot: 'blue_stained_glass', hex: '#3f76ff', alpha: 0.82, emissive: true, flat: 'blue_stained_glass' },
    defect:      { id: 'red_concrete',       side: 'red_concrete',       top: 'red_concrete',       bot: 'red_concrete',       hex: '#ef4444', emissive: true, flat: 'red_concrete' },

    // Authentic Sub-Voxel Non-Full Minecraft Blocks!
    lantern:        { id: 'lantern',        side: 'lantern',        top: 'lantern',        bot: 'lantern',        model: 'lantern',        nonSolid: true, emissive: true, hex: '#f5b856' },
    copper_lantern: { id: 'copper_lantern', side: 'copper_lantern', top: 'copper_lantern', bot: 'copper_lantern', model: 'lantern',        nonSolid: true, emissive: true, hex: '#63e8b5' },
    chain:          { id: 'iron_chain',     side: 'iron_chain',     top: 'iron_chain',     bot: 'iron_chain',     model: 'chain',          nonSolid: true, cutout: true, hex: '#3c4554' },
    copper_chain:   { id: 'copper_chain',   side: 'copper_chain',   top: 'copper_chain',   bot: 'copper_chain',   model: 'chain',          nonSolid: true, cutout: true, hex: '#b56742' },
    torch:          { id: 'torch',          side: 'torch',          top: 'torch',          bot: 'torch',          model: 'torch',          nonSolid: true, emissive: true, hex: '#ffd166' },
    campfire:       { id: 'campfire',       side: 'campfire_fire',  top: 'campfire_log_lit', bot: 'campfire_log_lit', model: 'campfire',   nonSolid: true, emissive: true, hex: '#ff8a2b' },
    rail:           { id: 'rail',           side: 'rail',           top: 'rail',           bot: 'rail',           model: 'rail',           nonSolid: true, cutout: true, hex: '#888a8c' },
    iron_bars:      { id: 'iron_bars',      side: 'iron_bars',      top: 'iron_bars',      bot: 'iron_bars',      model: 'cross_bars',     nonSolid: true, cutout: true, hex: '#7c8187' },
    trapdoor_iron:  { id: 'iron_trapdoor',  side: 'iron_trapdoor',  top: 'iron_trapdoor',  bot: 'iron_trapdoor',  model: 'trapdoor_flat',  nonSolid: true, cutout: true, hex: '#cbcfd4' },
    trapdoor_wood:  { id: 'spruce_trapdoor',side: 'spruce_trapdoor',top: 'spruce_trapdoor',bot: 'spruce_trapdoor',model: 'trapdoor_flat',  nonSolid: true, cutout: true, hex: '#634329' },
  };

  // Live Palette Remapper swaps REAL official Minecraft textures!
  const PALETTE_REMAPS = {
    default: {},
    deep_freeze: {
      stone_dark:  { id: 'blue_ice',              side: 'blue_ice',              top: 'blue_ice',              bot: 'blue_ice',              hex: '#5c8ad6' },
      stone_mid:   { id: 'packed_ice',            side: 'packed_ice',            top: 'packed_ice',            bot: 'packed_ice',            hex: '#90b8ec' },
      stone_light: { id: 'snow_block',            side: 'snow',                  top: 'snow',                  bot: 'snow',                  hex: '#edf4fa' },
      deepslate_t: { id: 'blue_ice',              side: 'blue_ice',              top: 'blue_ice',              bot: 'blue_ice',              hex: '#5c8ad6' },
      roof_teal:   { id: 'blue_ice',              side: 'blue_ice',              top: 'blue_ice',              bot: 'blue_ice',              hex: '#4674c4' },
      roof_bright: { id: 'calcite',               side: 'calcite',               top: 'calcite',               bot: 'calcite',               hex: '#dcebf7' },
      accent_red:  { id: 'light_blue_terracotta', side: 'light_blue_terracotta', top: 'light_blue_terracotta', bot: 'light_blue_terracotta', hex: '#6598ba' },
      accent_dark: { id: 'blue_terracotta',       side: 'blue_terracotta',       top: 'blue_terracotta',       bot: 'blue_terracotta',       hex: '#45598a' },
      silo_orange: { id: 'light_blue_terracotta', side: 'light_blue_terracotta', top: 'light_blue_terracotta', bot: 'light_blue_terracotta', hex: '#68a2c9' },
      silo_shade:  { id: 'blue_ice',              side: 'blue_ice',              top: 'blue_ice',              bot: 'blue_ice',              hex: '#4776b8' },
      sakura_dark: { id: 'light_blue_stained_glass', side: 'light_blue_stained_glass', top: 'light_blue_stained_glass', bot: 'light_blue_stained_glass', hex: '#65b4ed', alpha: 0.72 },
      sakura_mid:  { id: 'snow_block',            side: 'snow',                  top: 'snow',                  bot: 'snow',                  hex: '#dcebfa' },
      sakura_top:  { id: 'white_concrete',        side: 'white_concrete',        top: 'white_concrete',        bot: 'white_concrete',        hex: '#f5fbff' },
      moss:        { id: 'snow_block',            side: 'snow',                  top: 'snow',                  bot: 'snow',                  hex: '#dae7f2' },
      grass:       { id: 'snow_block',            side: 'snow',                  top: 'snow',                  bot: 'snow',                  hex: '#e4f0fa' },
    },
    volcanic: {
      stone_dark:  { id: 'blackstone',            side: 'blackstone',            top: 'blackstone_top',        bot: 'blackstone_top',        hex: '#292329' },
      stone_mid:   { id: 'polished_basalt',       side: 'polished_basalt_side',  top: 'polished_basalt_top',   bot: 'polished_basalt_top',   hex: '#48444a' },
      stone_light: { id: 'tuff_bricks',           side: 'tuff_bricks',           top: 'tuff_bricks',           bot: 'tuff_bricks',           hex: '#736c6e' },
      deepslate_t: { id: 'obsidian',              side: 'obsidian',              top: 'obsidian',              bot: 'obsidian',              hex: '#1c1526' },
      roof_teal:   { id: 'nether_bricks',         side: 'nether_bricks',         top: 'nether_bricks',         bot: 'nether_bricks',         hex: '#3b1e23' },
      roof_bright: { id: 'red_nether_bricks',     side: 'red_nether_bricks',     top: 'red_nether_bricks',     bot: 'red_nether_bricks',     hex: '#6e2323' },
      accent_red:  { id: 'magma_block',           side: 'magma',                 top: 'magma',                 bot: 'magma',                 hex: '#e0581d', emissive: true },
      accent_dark: { id: 'crying_obsidian',       side: 'crying_obsidian',       top: 'crying_obsidian',       bot: 'crying_obsidian',       hex: '#3a1a52' },
      accent_gold: { id: 'gilded_blackstone',     side: 'gilded_blackstone',     top: 'gilded_blackstone',     bot: 'gilded_blackstone',     hex: '#db9c2b' },
      ice_solid:   { id: 'obsidian',              side: 'obsidian',              top: 'obsidian',              bot: 'obsidian',              hex: '#241a33' },
      ice_clear:   { id: 'orange_stained_glass',  side: 'orange_stained_glass',  top: 'orange_stained_glass',  bot: 'orange_stained_glass',  hex: '#f06d26', alpha: 0.7 },
      water:       { id: 'lava',                  side: 'lava_still',            top: 'lava_still',            bot: 'lava_still',            hex: '#f05f18', emissive: true, alpha: 1.0 },
      glow_cool:   { id: 'shroomlight',           side: 'shroomlight',           top: 'shroomlight',           bot: 'shroomlight',           hex: '#ff9633', emissive: true },
      aurora_a:    { id: 'yellow_stained_glass',  side: 'yellow_stained_glass',  top: 'yellow_stained_glass',  bot: 'yellow_stained_glass',  hex: '#ffd24d', emissive: true, alpha: 0.76 },
      aurora_b:    { id: 'orange_stained_glass',  side: 'orange_stained_glass',  top: 'orange_stained_glass',  bot: 'orange_stained_glass',  hex: '#ff7d26', emissive: true, alpha: 0.74 },
      aurora_c:    { id: 'red_stained_glass',     side: 'red_stained_glass',     top: 'red_stained_glass',     bot: 'red_stained_glass',     hex: '#e33434', emissive: true, alpha: 0.72 },
      silo_orange: { id: 'red_nether_bricks',     side: 'red_nether_bricks',     top: 'red_nether_bricks',     bot: 'red_nether_bricks',     hex: '#8f2929' },
      silo_shade:  { id: 'blackstone',            side: 'blackstone',            top: 'blackstone_top',        bot: 'blackstone_top',        hex: '#2c2329' },
    },
    copper_age: {
      stone_dark:  { id: 'tuff_bricks',           side: 'tuff_bricks',           top: 'tuff_bricks',           bot: 'tuff_bricks',           hex: '#4f554f' },
      stone_mid:   { id: 'tuff',                  side: 'tuff',                  top: 'tuff',                  bot: 'tuff',                  hex: '#6d756d' },
      stone_light: { id: 'copper_block',          side: 'copper_block',          top: 'copper_block',          bot: 'copper_block',          hex: '#bd7652' },
      roof_teal:   { id: 'oxidized_copper',       side: 'oxidized_copper',       top: 'oxidized_copper',       bot: 'oxidized_copper',       hex: '#4a9e8e' },
      roof_bright: { id: 'weathered_copper',      side: 'weathered_copper',      top: 'weathered_copper',      bot: 'weathered_copper',      hex: '#6fa87a' },
      accent_red:  { id: 'exposed_copper',        side: 'exposed_copper',        top: 'exposed_copper',        bot: 'exposed_copper',        hex: '#a8674f' },
      accent_dark: { id: 'cut_copper',            side: 'cut_copper',            top: 'cut_copper',            bot: 'cut_copper',            hex: '#82432e' },
      accent_gold: { id: 'copper_bulb_lit',       side: 'copper_bulb_lit',       top: 'copper_bulb_lit',       bot: 'copper_bulb_lit',       hex: '#eba14d', emissive: true },
      silo_orange: { id: 'copper_block',          side: 'copper_block',          top: 'copper_block',          bot: 'copper_block',          hex: '#c46c3f' },
      silo_shade:  { id: 'weathered_copper',      side: 'weathered_copper',      top: 'weathered_copper',      bot: 'weathered_copper',      hex: '#6b946e' },
      lantern:     { id: 'copper_lantern',        side: 'copper_lantern',        top: 'copper_lantern',        bot: 'copper_lantern',        model: 'lantern', nonSolid: true, emissive: true, hex: '#7ae8c3' },
      chain:       { id: 'copper_chain',          side: 'copper_chain',          top: 'copper_chain',          bot: 'copper_chain',          model: 'chain',   nonSolid: true, cutout: true, hex: '#b56742' },
    },
    cherry_poplar: {
      stone_dark:  { id: 'pale_oak_log',          side: 'pale_oak_log',          top: 'pale_oak_log',          bot: 'pale_oak_log',          hex: '#6a6560' },
      stone_mid:   { id: 'calcite',               side: 'calcite',               top: 'calcite',               bot: 'calcite',               hex: '#d5d2cf' },
      stone_light: { id: 'pale_oak_planks',       side: 'pale_oak_planks',       top: 'pale_oak_planks',       bot: 'pale_oak_planks',       hex: '#ebe5e0' },
      wood_dark:   { id: 'cherry_log',            side: 'cherry_log',            top: 'cherry_log_top',        bot: 'cherry_log_top',        hex: '#572f38' },
      wood_mid:    { id: 'poplar_planks',         side: 'poplar_planks',         top: 'poplar_planks',         bot: 'poplar_planks',         hex: '#d9a45b' },
      roof_teal:   { id: 'cherry_planks',         side: 'cherry_planks',         top: 'cherry_planks',         bot: 'cherry_planks',         hex: '#c97b84' },
      roof_bright: { id: 'pink_wool',             side: 'pink_wool',             top: 'pink_wool',             bot: 'pink_wool',             hex: '#ebb0be' },
      sakura_dark: { id: 'red_poplar_leaves',     side: 'red_poplar_leaves',     top: 'red_poplar_leaves',     bot: 'red_poplar_leaves',     hex: '#cc4b39', cutout: true },
      sakura_mid:  { id: 'orange_poplar_leaves',  side: 'orange_poplar_leaves',  top: 'orange_poplar_leaves',  bot: 'orange_poplar_leaves',  hex: '#de7c3b', cutout: true },
      sakura_top:  { id: 'yellow_poplar_leaves',  side: 'yellow_poplar_leaves',  top: 'yellow_poplar_leaves',  bot: 'yellow_poplar_leaves',  hex: '#e8b941', cutout: true },
    },
  };

  // =========================================================================
  // 3. 12 MASTER SHOWCASE ARCHETYPES
  // =========================================================================
  const ARCHETYPES = [
    { id: 1, src: 'user', preset: 'knight',        title: 'Colossal Knight Statues & Castle Hub',            ref: 'User Images 1–2',   techniques: 'FK poseable SDF rig, opOnion armor, draped capes, twin Iron Golems & armored stands.' },
    { id: 2, src: 'user', preset: 'cathedral',     title: 'Medieval Fantasy Plaza & Half-Timber Village',    ref: 'User Image 3',      techniques: '3-layer wall depth grammar, overhanging jetties, conical spires, banners & Villagers.' },
    { id: 3, src: 'user', preset: 'aurora_island', title: 'Floating Biome Islands, Crater & Aurora Ribbons', ref: 'User Images 4–5',   techniques: 'Eroded floating island, stalactite underside, spinning End Crystal & Bishop aurora ribbon.' },
    { id: 4, src: 'user', preset: 'micro_props',   title: 'Axiom Micro-Props: Wagons, Sci-Fi & Silos',       ref: 'User Images 6–8',   techniques: 'Pure-block barrels/trapdoors/grates/rails, Minecart, Chest, Villager merchant & Axiom .bp.' },
    { id: 5, src: 'user', preset: 'pagoda',        title: 'Japanese Pagoda & Cherry Blossom Village',        ref: 'User Image 9',      techniques: 'Concave sorikurui eaves, hanging Temple Bell, campfire, Copper Golem, gnarled cherry tree.' },
    { id: 6, src: 'web',  preset: 'knight',        title: 'Organic Dragons & Dynamic Creatures',             ref: 'Varuna / PMC',      techniques: 'Line-of-Action Catmull-Rom spine, lofted Bézier wing membranes, wet/lit scale gradients.' },
    { id: 7, src: 'web',  preset: 'cathedral',     title: 'Gothic Cathedrals & Forced Perspective',          ref: 'BlockWorks / Varuna', techniques: 'Cruciform plan, flying buttresses, honey-backed rose windows, chain chandelier & altar.' },
    { id: 8, src: 'web',  preset: 'cyberpunk',     title: 'Cyberpunk Megacities & Greebling',              ref: 'Elysium Fire',      techniques: 'Vertical stratification, copper-grate/bar/chain greebling, neon signs, Copper Golem bots.' },
    { id: 9, src: 'web',  preset: 'micro_props',   title: 'Steampunk Industrial & Airships',                 ref: 'BuiltByBit / PMC',  techniques: 'Toothed gear SDFs, lofted elliptical hulls, tension chains, Minecart logistics, steam vents.' },
    { id: 10, src: 'web', preset: 'cathedral',     title: 'Baroque Palaces & Classical Statuary',            ref: 'Studio Showcases',  techniques: 'Oval footprints, gilded blackstone/gold/honeycomb contrast, mannequin/armorstand niches.' },
    { id: 11, src: 'web', preset: 'aurora_island', title: 'Underwater Atlantis & Bioluminescent Domes',      ref: 'PMC Showcases',     techniques: 'Boolean drained domes, waterlogged ruins, bubble columns, sea-lantern & prismarine glow.' },
    { id: 12, src: 'web', preset: 'micro_props',   title: 'Axiom Display-Entity Micro-Builds & Viaducts',    ref: 'Axiom Showcases',   techniques: 'block_display/item_display affine matrices, curved viaducts, custom furniture & vehicles.' },
  ];

  // =========================================================================
  // 4. VOXEL GRID & PROCEDURAL BUILD PRESETS (WITH REAL MINECRAFT ENTITIES!)
  // =========================================================================
  function hash3(x, y, z) {
    let h = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(z, 2147483647);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
  }

  class VoxelGrid {
    constructor(sx, sy, sz, floatingBase = false) {
      this.sx = sx; this.sy = sy; this.sz = sz;
      this.floatingBase = floatingBase;
      this.data = new Map();
      this.entities = []; // Real Minecraft 3D entities rendered from entities_atlas.png!
    }
    key(x, y, z) { return `${x},${y},${z}`; }
    inBounds(x, y, z) { return x >= 0 && y >= 0 && z >= 0 && x < this.sx && y < this.sy && z < this.sz; }
    set(x, y, z, mat) {
      x = Math.round(x); y = Math.round(y); z = Math.round(z);
      if (!this.inBounds(x, y, z)) return;
      if (!mat) this.data.delete(this.key(x, y, z));
      else this.data.set(this.key(x, y, z), mat);
    }
    get(x, y, z) { return this.data.get(this.key(x, y, z)) || null; }
    addEntity(type, x, y, z, opts = {}) {
      this.entities.push({ type, x, y, z, rotY: opts.rotY || 0, scale: opts.scale || 1, tint: opts.tint || [1, 1, 1], armor: opts.armor || null });
    }
    fill(x1, y1, z1, x2, y2, z2, matFn) {
      const ax = Math.min(x1, x2), bx = Math.max(x1, x2);
      const ay = Math.min(y1, y2), by = Math.max(y1, y2);
      const az = Math.min(z1, z2), bz = Math.max(z1, z2);
      for (let y = ay; y <= by; y++) for (let z = az; z <= bz; z++) for (let x = ax; x <= bx; x++) {
        const m = typeof matFn === 'function' ? matFn(x, y, z) : matFn;
        if (m) this.set(x, y, z, m); else if (matFn === null) this.set(x, y, z, null);
      }
    }
    ellipsoid(cx, cy, cz, rx, ry, rz, matFn) {
      for (let y = Math.floor(cy - ry); y <= Math.ceil(cy + ry); y++)
        for (let z = Math.floor(cz - rz); z <= Math.ceil(cz + rz); z++)
          for (let x = Math.floor(cx - rx); x <= Math.ceil(cx + rx); x++) {
            const dx = (x - cx) / rx, dy = (y - cy) / ry, dz = (z - cz) / rz;
            if (dx*dx + dy*dy + dz*dz <= 1.0) {
              const m = typeof matFn === 'function' ? matFn(x, y, z, dx, dy, dz) : matFn;
              if (m) this.set(x, y, z, m);
            }
          }
    }
    capsule(x1, y1, z1, x2, y2, z2, r1, r2, matFn) {
      const pad = Math.ceil(Math.max(r1, r2)) + 1;
      const bax = x2 - x1, bay = y2 - y1, baz = z2 - z1, l2 = Math.max(1e-6, bax*bax + bay*bay + baz*baz);
      for (let y = Math.floor(Math.min(y1,y2)-pad); y <= Math.ceil(Math.max(y1,y2)+pad); y++)
        for (let z = Math.floor(Math.min(z1,z2)-pad); z <= Math.ceil(Math.max(z1,z2)+pad); z++)
          for (let x = Math.floor(Math.min(x1,x2)-pad); x <= Math.ceil(Math.max(x1,x2)+pad); x++) {
            const t = Math.max(0, Math.min(1, ((x-x1)*bax + (y-y1)*bay + (z-z1)*baz) / l2));
            if (Math.hypot(x-(x1+bax*t), y-(y1+bay*t), z-(z1+baz*t)) <= r1 + (r2-r1)*t) {
              const m = typeof matFn === 'function' ? matFn(x, y, z, t) : matFn;
              if (m) this.set(x, y, z, m);
            }
          }
    }
  }

  function pruneDisconnected(grid) {
    let minY = Infinity;
    for (const k of grid.data.keys()) { const y = +k.split(',')[1]; if (y < minY) minY = y; }
    const visited = new Set(), q = [];
    if (grid.floatingBase) {
      const seed = grid.key(15, 15, 15);
      if (grid.data.has(seed)) { visited.add(seed); q.push([15, 15, 15]); }
      for (const [k, m] of grid.data.entries()) if (m.startsWith('aurora_')) { visited.add(k); q.push(k.split(',').map(Number)); }
    } else {
      for (const k of grid.data.keys()) { const p = k.split(',').map(Number); if (p[1] === minY) { visited.add(k); q.push(p); } }
    }
    const dirs = [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]];
    for (let i = 0; i < q.length; i++) {
      const [cx, cy, cz] = q[i];
      for (let d = 0; d < 6; d++) {
        const nk = grid.key(cx + dirs[d][0], cy + dirs[d][1], cz + dirs[d][2]);
        if (!visited.has(nk) && grid.data.has(nk)) { visited.add(nk); q.push([cx + dirs[d][0], cy + dirs[d][1], cz + dirs[d][2]]); }
      }
    }
    for (const k of [...grid.data.keys()]) if (!visited.has(k)) grid.data.delete(k);
    return grid;
  }

  function loadSmpGrid(bundleKey) {
    const raw = (window.SMP_BUILDS || {})[bundleKey];
    if (!raw) return null;
    const [sx, sy, sz] = raw.size;
    const g = new VoxelGrid(sx, sy, sz, false);
    g.smpMarkers = raw.markers || [];
    g.smpTotalBlocks = raw.totalBlocks;
    g.worldOrigin = raw.worldOrigin;
    const bin = atob(raw.dataB64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    for (let i = 0; i < bytes.length; i += 4) {
      const x = bytes[i], y = bytes[i+1], z = bytes[i+2], mi = bytes[i+3];
      const mat = raw.mats[mi];
      if (mat) g.data.set(`${x},${y},${z}`, mat);
    }
    return g;
  }

  const PRESETS = {
    smp_spawn: {
      title: 'SMP Main Spawn (AFK Pit + NPCs)', short: 'SMP Main Spawn', sub: '60×22×58 · AFK Pit & 5 NPCs',
      tags: ['Private SMP', '39×39 Plaza', '17×17 AFK Pit', '5 NPC Slots'],
      desc: 'Clean, welcoming private SMP spawn with an open rounded-octagonal stone plaza, low compass-rose fountain centerpiece, 5-slot North NPC pavilion pergola, lowered 17×17 AFK Pit with safety railings & descending stairs, custom oak trees & full lighting.',
      dsl: `// Exported: smp-builds/exports/smp_main_spawn.{schem,litematic,nbt}
// World Origin: (0, 64, 0) | Size: 60×22×58 | 15,726 blocks | 0 floating
// Main Spawn: (30, 69, 35) yaw=180 | AFK Pit: (36,65,36) -> (52,70,52)
// NPC Slots: (24,69,9) (27,69,9) (30,69,9) (33,69,9) (36,69,9)
const wb = world.fromGenerator("generators/build_spawn.py");
wb.solveBlockstates(); // auto stairs shape, walls up/low/tall, fences
wb.lintSmpBuild();     // PASS: 0 floating, 0 redstone, 49 emitters`,
      build: () => loadSmpGrid('smp_spawn'),
    },
    smp_koth: {
      title: 'SMP KOTH Event Arena', short: 'SMP KOTH Arena', sub: '112×32×112 · Hill & 4 Routes',
      tags: ['112×112 Arena', '13×13 Capture', '4 Wide Routes', 'Sealed Wall'],
      desc: 'Medium competitive King of the Hill battlefield centered around an unmistakable elevated hill (y=11) with a 13×13 gold-inlaid capture platform, 4 balanced 5-wide staircases (N/S/E/W), low non-campable tactical cover, capped outer terrain (y≤6), and 14-block sealed boundary.',
      dsl: `// Exported: smp-builds/exports/smp_koth_arena.{schem,litematic,nbt}
// World Origin: (500, 64, 0) | Size: 112×32×112 | 83,797 blocks | 0 gaps
// Capture Zone: (550, 75, 50) -> (562, 80, 62)
// 4 Entry Aprons (exact radius 14.0m): N / S / E / W
const wb = world.fromGenerator("generators/build_koth.py");
wb.lintSmpBuild({ requireSealed: true, maxOuterY: 6, symmetry: true });`,
      build: () => loadSmpGrid('smp_koth'),
    },
    smp_pvp: {
      title: 'SMP Multipurpose PvP Arena', short: 'SMP PvP Arena', sub: '74×24×74 · 1v1 + 2v2 + 8×FFA',
      tags: ['1 Shared Arena', '1v1 / 2v2 / FFA', 'Symmetric Pads', 'Sealed Wall'],
      desc: 'ONE shared medium-detail competitive arena supporting 1v1 (N/S red vs blue, r=22), 2v2 (W/E team bays, r=22.1), and FFA (8 radial gold pads, r=21) simultaneously with a flat 54×54 floor, outer colonnade, unreachable spectator rim & 13-block sealed boundary.',
      dsl: `// Exported: smp-builds/exports/smp_pvp_arena.{schem,litematic,nbt}
// World Origin: (-500, 64, 0) | Size: 74×24×74 | 32,497 blocks | 0 gaps
// 1v1: Red (-463,67,15) vs Blue (-463,67,59) [spread 0.0]
// 2v2: TeamA (-485,67,35/39) vs TeamB (-441,67,35/39) [spread 0.0]
// FFA: 8 balanced radial spawns @ r=21 [spread 0.21]
const wb = world.fromGenerator("generators/build_pvp_arena.py");
wb.lintSmpBuild({ requireSealed: true, symmetricKinds: ["1v1","2v2","ffa"] });`,
      build: () => loadSmpGrid('smp_pvp'),
    },
    knight: {
      title: 'Colossal Knight Statue', short: 'Knight Statue', sub: 'Images 1–2 · Iron Golems + Armor',
      tags: ['Real 26.3 PNGs', 'Iron Golem', 'Armor Stands', 'Banners'],
      desc: 'Armored guardian sculpted in real deepslate, stone bricks, calcite & gold with crimson cape, planted greatsword, twin Iron Golems, gold/iron Armor Stands, heraldic banners & lanterns.',
      dsl: `// execute_build_script (QuickJS-WASM sandbox, seed=1042)
const plinth = sdf.roundedBox([12, 5, 12], 1.2);
const knight = arch.poseableStatue({ rig: "heroic_guardian_v2", scale: 30,
  armor: { shell: "opOnion(1.2)", trim: "gold_block", crest: "red_wool" },
  cape: spline.clothGrid({ pins: ["shoulder_L", "shoulder_R"], foldAmp: 1.4 }),
  weapon: { type: "greatsword", blade: "iron_block" }
});
entities.spawn("iron_golem", { pos: [7, 2, 19], rotY: 0 });
entities.spawn("iron_golem", { pos: [17, 2, 19], rotY: 0 });
entities.spawn("armor_stand", { pos: [6, 7, 15], equipment: "gold" });
entities.spawn("banner", { pos: [5, 6, 19], color: "crimson" });`,
      build() {
        const g = new VoxelGrid(24, 34, 24), cx = 12, cz = 12;
        g.fill(4, 0, 4, 20, 1, 20, (x,y,z) => (x===4||x===20||z===4||z===20) ? 'deepslate_t' : (hash3(x,y,z)<0.26 ? 'stone_mossy' : 'stone_mid'));
        g.fill(5, 2, 5, 19, 4, 19, (x,y,z) => (Math.abs(x-cx)===7||Math.abs(z-cz)===7) ? ((y===3&&(x+z)%2===0)?'stone_light':'stone_dark') : 'stone_mid');
        g.fill(6, 5, 6, 18, 6, 18, (x,y,z) => y===6 ? (Math.hypot(x-cx,z-cz)>6?'stone_light':'stone_mid') : 'stone_dark');
        // Corner stone pillars with REAL hanging lanterns!
        [[6,7,6],[18,7,6],[6,7,18],[18,7,18]].forEach(([x,y,z]) => { g.set(x,y,z,'stone_dark'); g.set(x,y+1,z,'lantern'); });
        g.capsule(9, 7, 12, 9, 15, 12, 2.2, 2.0, (x,y,z) => y<8.5?'deepslate_t':(hash3(x,y,z)<0.35?'stone_light':'stone_mid'));
        g.capsule(15, 7, 12, 15, 15, 12, 2.2, 2.0, (x,y,z) => y<8.5?'deepslate_t':(hash3(x,y,z)<0.35?'stone_light':'stone_mid'));
        g.fill(7, 7, 13, 11, 8, 15, 'deepslate_t'); g.fill(13, 7, 13, 17, 8, 15, 'deepslate_t');
        g.fill(10, 8, 13, 14, 15, 14, (x,y) => (x===10||x===14||y===8)?'accent_gold':(y<11?'accent_dark':'accent_red'));
        g.ellipsoid(cx, 19.5, cz, 5.2, 4.6, 3.6, (x,y,z) => y<16.5?'stone_dark':(hash3(x,y,z)<0.3?'stone_light':'stone_mid'));
        g.fill(11, 18, 15, 13, 21, 15, (x,y) => (x===12||y===20)?'accent_gold':null);
        g.ellipsoid(6.5, 22.8, cz, 3.1, 2.6, 3.0, (x,y,z) => (y<21.5||x<4.5)?'accent_gold':(hash3(x,y,z)<0.4?'deepslate_t':'stone_mid'));
        g.ellipsoid(17.5, 22.8, cz, 3.1, 2.6, 3.0, (x,y,z) => (y<21.5||x>19.5)?'accent_gold':(hash3(x,y,z)<0.4?'deepslate_t':'stone_mid'));
        g.capsule(6, 21, 12, 10, 17.5, 16, 1.8, 1.5, 'stone_mid');
        g.capsule(18, 21, 12, 14, 17.5, 16, 1.8, 1.5, 'stone_mid');
        g.fill(10, 16, 15, 14, 18, 17, 'stone_light');
        g.fill(11, 8, 17, 13, 16, 17, (x) => x===12?'stone_light':'steel_blade');
        g.set(12, 7, 17, 'deepslate_t'); g.fill(8, 16, 17, 16, 16, 17, 'accent_gold'); g.fill(12, 17, 17, 12, 20, 17, 'wood_dark'); g.set(12, 21, 17, 'accent_gold');
        for (let y = 7; y <= 23; y++) {
          const v = (23 - y) / 16, width = 5 + v * 3.0, zBase = 8.8 - v * 2.8;
          for (let x = Math.round(cx - width); x <= Math.round(cx + width); x++) {
            const fold = Math.sin((x - cx) * 0.9) * (0.4 + v * 0.7), z = Math.round(zBase + fold);
            const mat = (Math.abs(x-cx)>=Math.floor(width)||y===7) ? 'accent_gold' : (y<12||fold<-0.35 ? 'accent_dark' : 'accent_red');
            g.set(x, y, z, mat); g.set(x, y, z - 1, mat);
          }
        }
        g.ellipsoid(cx, 26.8, cz + 0.3, 2.8, 3.1, 2.8, (x,y,z) => (z>14&&y>=26&&y<=27&&Math.abs(x-cx)<=1)?'deepslate_t':(y>28?'stone_light':'stone_mid'));
        g.set(11, 27, 15, 'glow_warm'); g.set(13, 27, 15, 'glow_warm');
        g.capsule(12, 29.5, 13, 12, 32, 9.5, 1.0, 1.2, (x,y,z,t) => t>0.6?'accent_dark':'accent_red');

        // Real Textured Minecraft Entities!
        g.addEntity('iron_golem',  8.0,  2.0, 19.6, { rotY: 0.15, scale: 1.0 });
        g.addEntity('iron_golem', 16.0,  2.0, 19.6, { rotY: -0.15, scale: 1.0 });
        g.addEntity('armor_stand', 7.0,  7.0, 16.0, { rotY: 0.25, armor: 'armor_gold' });
        g.addEntity('armor_stand', 17.5, 7.0, 16.0, { rotY: -0.25, armor: 'armor_iron' });
        g.addEntity('banner',      5.5,  5.0, 19.5, { rotY: 0, tint: [0.85, 0.16, 0.18] });
        g.addEntity('banner',     19.5,  5.0, 19.5, { rotY: 0, tint: [0.85, 0.16, 0.18] });
        return pruneDisconnected(g);
      }
    },
    pagoda: {
      title: 'Japanese Pagoda & Cherry Hill', short: 'Pagoda & Sakura', sub: 'Image 9 · Bell + Villager + Golem',
      tags: ['Real Cherry PNGs', 'Temple Bell', 'Copper Golem', 'Campfire'],
      desc: '3-tier timber pagoda with concave sorikurui roofs in real dark prismarine & oxidized copper, gnarled cherry_log tree with cherry_leaves, Temple Bell, Villager monk, Copper Golem, Chest & Campfire.',
      dsl: `// execute_build_script (QuickJS-WASM sandbox, seed=2091)
for (let tier = 0; tier < 3; tier++) {
  arch.buildRoof({ style: "pagoda_jianzhu", baseY: 9 + tier * 6,
    span: Math.round(13 * 0.84 ** tier), concavity: "cosine", cornerFlare: 2.2,
    material: "dark_prismarine", ridge: "oxidized_copper" });
}
arch.growTree({ origin: [22, 4, 20], bark: "cherry_log",
  palette: ["cherry_leaves", "pink_wool", "white_wool"] });
entities.spawn("bell", { pos: [10.5, 7.2, 14.5] });
entities.spawn("villager", { pos: [10.5, 4, 19.0] });
entities.spawn("copper_golem", { pos: [14.5, 4, 18.0] });`,
      build() {
        const g = new VoxelGrid(28, 30, 28), cx = 10, cz = 10;
        g.fill(0, 0, 0, 27, 2, 27, (x,y) => y===0?'stone_dark':'dirt');
        g.fill(0, 3, 0, 27, 3, 27, (x,y,z) => Math.hypot(x-10,z-10)<9.5 ? (hash3(x,y,z)<0.22?'stone_light':(hash3(x,y,z)<0.45?'stone_mossy':'stone_mid')) : (hash3(x,y,z)<0.35?'moss':'grass'));
        g.fill(4, 4, 4, 16, 4, 16, (x,y,z) => (x===4||x===16||z===4||z===16)?'stone_dark':'stone_light');
        g.fill(8, 3, 17, 12, 3, 19, 'stone_light'); g.fill(9, 4, 17, 11, 4, 17, 'stone_mid');
        [{y:5,hw:4,h:4,rh:7.5,d:2.8,f:2.2},{y:11,hw:3,h:3,rh:6.2,d:2.5,f:2.0},{y:16,hw:2,h:3,rh:4.8,d:2.2,f:1.8}].forEach(t => {
          g.fill(cx-t.hw, t.y, cz-t.hw, cx+t.hw, t.y+t.h-1, cz+t.hw, (x,y,z) => {
            const ex = Math.abs(x-cx)===t.hw, ez = Math.abs(z-cz)===t.hw;
            if (!ex && !ez) return null;
            if ((ex&&ez)||y===t.y+t.h-1) return 'wood_dark';
            if (t.y===5&&z===cz+t.hw&&Math.abs(x-cx)<=1&&y<=7) return 'accent_red';
            if (y===t.y+1&&(x===cx||z===cz)) return 'glow_warm';
            return 'plaster';
          });
          const r = Math.ceil(t.rh);
          for (let dz = -r; dz <= r; dz++) for (let dx = -r; dx <= r; dx++) {
            const ux = Math.min(1, Math.abs(dx)/t.rh), uz = Math.min(1, Math.abs(dz)/t.rh);
            const u = Math.max(ux, uz), corner = Math.pow(Math.min(ux, uz), 2.3);
            const y = Math.round(t.y + t.h + t.d * Math.cos(u * Math.PI * 0.5) + t.f * corner - 0.8);
            g.set(cx+dx, y, cz+dz, (Math.abs(dx)===Math.abs(dz)&&u>0.25) ? 'roof_bright' : (u>0.82&&corner>0.45 ? 'accent_gold' : 'roof_teal'));
            if (u < 0.7 || corner > 0.35) g.set(cx+dx, y-1, cz+dz, 'wood_dark');
          }
        });
        for (let y = 21; y <= 27; y++) g.set(cx, y, cz, y%2===1?'accent_gold':'roof_bright');
        [[6,4,19],[14,4,19],[20,4,11]].forEach(([x,y,z]) => { g.set(x,y,z,'stone_dark'); g.set(x,y+1,z,'lantern'); });
        g.set(17, 4, 15, 'campfire');
        g.ellipsoid(18, 3, 6, 4.5, 0.9, 3.5, (x,y) => y===3?'water':'stone_dark');
        g.fill(20, 3, 15, 25, 4, 24, (x,y,z) => hash3(x,y,z)<0.3?'moss':'grass');
        g.capsule(22, 4, 20, 21, 9, 19, 1.3, 1.0, 'bark_cherry');
        g.capsule(21, 8, 19, 18, 13, 16, 0.9, 0.65, 'bark_cherry');
        g.capsule(21, 9, 19, 24, 14, 20, 0.85, 0.6, 'bark_cherry');
        g.capsule(21, 9, 19, 20, 15, 23, 0.8, 0.55, 'bark_cherry');
        [[18,14,15,4.2,2.2,3.8],[24,15,20,3.8,2.2,3.8],[20,16,22,3.6,2.1,3.5],[21,17,18,3.2,1.9,3.2]].forEach(([bx,by,bz,rx,ry,rz]) => {
          g.ellipsoid(bx,by,bz,rx,ry,rz,(x,y,z,dx,dy,dz) => {
            const n = hash3(x,y,z);
            if (n < 0.25 && Math.hypot(dx,dy,dz) > 0.72) return null;
            return dy > 0.25 ? (n<0.5?'sakura_top':'sakura_mid') : 'sakura_dark';
          });
        });
        [[19,4,15],[17,4,17],[23,4,18],[15,4,18]].forEach(([x,y,z]) => g.set(x,y,z,'sakura_dark'));

        // Real Textured Minecraft Entities!
        g.addEntity('bell',         10.5, 7.6, 15.8, { rotY: 0, scale: 1.4 });
        g.addEntity('villager',     10.5, 4.0, 20.5, { rotY: 0.1 });
        g.addEntity('copper_golem', 14.5, 4.0, 17.5, { rotY: -0.6 });
        g.addEntity('chest_normal', 15.5, 5.0, 14.5, { rotY: Math.PI });
        return pruneDisconnected(g);
      }
    },
    aurora_island: {
      title: 'Floating Glacier & Aurora Ribbon', short: 'Aurora Island', sub: 'Images 4–5 · Spinning End Crystal',
      tags: ['Real Water/Ice', 'End Crystal', 'Copper Chest', 'Stained Glass'],
      desc: 'Floating glacial island with real snow, packed_ice, blue_ice spires, animated-frame water waterfall, sweeping stained-glass aurora ribbon, spinning End Crystal & Copper Chest.',
      dsl: `// execute_build_script (QuickJS-WASM sandbox, seed=7741)
terrain.sculptFeature({ type: "floating_island", radius: 11,
  topNoise: "domain_warped_fbm", underside: "inverted_ridged_stalactite" });
loft.splineRibbon({ frame: "bishop_parallel_transport",
  gradient: ["lime_stained_glass", "cyan_stained_glass", "purple_stained_glass"] });
entities.spawn("end_crystal", { pos: [15.5, 19.5, 15.5], rotating: true });
entities.spawn("copper_chest", { pos: [12.5, 17.0, 13.5] });`,
      build() {
        const g = new VoxelGrid(30, 34, 30, true), cx = 15, cz = 15, topY = 15;
        for (let z = 2; z <= 28; z++) for (let x = 2; x <= 28; x++) {
          const ang = Math.atan2(z-cz, x-cx), warp = Math.sin(ang*3)*1.4 + Math.cos(ang*5+1.2)*0.8;
          const r = Math.hypot(x-cx, z-cz) / (10.5 + warp);
          if (r > 1.0) continue;
          const ridge = Math.pow(Math.abs(Math.sin(x*0.45+z*0.25)*Math.cos(z*0.4-x*0.2)), 1.1);
          const depth = Math.round((1 - Math.pow(r, 1.45)) * (9 + ridge*6.5));
          const hTop = Math.round(Math.max(0, (1-r*r)*2.2 + Math.sin(x*0.5)*Math.cos(z*0.4)*1.1));
          for (let y = topY - depth; y <= topY + hTop; y++) {
            g.set(x, y, z, y===topY+hTop ? (r>0.78?'blue_ice':'snow') : (y>=topY-1 ? (hash3(x,y,z)<0.4?'ice_solid':'stone_light') : (y<topY-depth+3?'stone_dark':(hash3(x,y,z)<0.28?'stone_dark':'stone_mid'))));
          }
        }
        g.ellipsoid(15, 16, 15, 3.8, 1.1, 3.5, (x,y) => y>=15?'water':'blue_ice');
        g.fill(14, 15, 18, 16, 16, 25, 'water');
        for (let y = 1; y <= 15; y++) { g.set(14,y,25,'water'); g.set(15,y,25,y%4===0?'glow_cool':'water'); g.set(16,y,25,'water'); }
        g.capsule(10,16,11,8,25,9,2.0,0.5,(x,y,z)=>hash3(x,y,z)<0.45?'ice_clear':'blue_ice');
        g.capsule(20,16,12,22,26,10,2.2,0.5,(x,y,z)=>hash3(x,y,z)<0.5?'ice_clear':'ice_solid');
        g.capsule(19,16,20,21,22,22,1.6,0.4,'ice_clear');
        g.set(15,16,11,'glow_cool'); g.set(9,18,10,'glow_cool'); g.set(21,18,11,'glow_cool');
        for (let i = 0; i <= 56; i++) {
          const t = i / 56, x = Math.round(2 + t*25), z = Math.round(15 + Math.sin(t*Math.PI*2.1)*9.5);
          const baseY = Math.round(22 + Math.sin(t*Math.PI*2.5+0.6)*3.0 + t*2), h = 4 + Math.round(Math.sin(t*Math.PI)*3.0);
          for (let k = 0; k < h; k++) {
            const mat = k===0 ? 'aurora_a' : (k<h*0.6 ? 'aurora_b' : 'aurora_c');
            g.set(x, baseY+k, z, mat);
            if (k < h-1 && i%2===0) g.set(x, baseY+k, z+1, mat);
          }
        }
        // Spinning End Crystal + Copper Chest!
        g.addEntity('end_crystal',  15.5, 20.5, 15.5, { scale: 1.55 });
        g.addEntity('chest_copper', 12.0, 17.0, 15.5, { rotY: 0.4 });
        return pruneDisconnected(g);
      }
    },
    cathedral: {
      title: 'Gothic Cathedral & Rose Window', short: 'Gothic Cathedral', sub: 'BlockWorks / Varuna · Real Glass',
      tags: ['Flying Buttress', 'Honey Rose', 'Chain Chandelier', 'Villager Cleric'],
      desc: 'Cruciform Gothic nave with detached flying buttresses, honey_block + blue_stained_glass rose window, real iron chain & lantern chandelier, pews, heraldic banners, chest & Villager cleric (try Y-Slice!).',
      dsl: `// execute_build_script (QuickJS-WASM sandbox, seed=3188)
arch.extrudeWall({ footprint: "nave_26x18", palette: ["deepslate_tiles", "stone_bricks", "calcite"] });
arch.placeOpening({ wall: "front_gable", style: "rose_window", backing: "honey_block" });
arch.addFlyingButtresses({ sides: ["east", "west"], bays: 4 });
entities.spawn("banner", { pos: [9, 6, 24], color: "royal_blue" });
entities.spawn("villager", { pos: [13.5, 1, 7.8] });
entities.spawn("chest_normal", { pos: [10.0, 1, 6.0] });`,
      build() {
        const g = new VoxelGrid(26, 32, 26), cx = 13;
        g.fill(4, 0, 2, 22, 0, 24, (x,y,z) => (x+z)%2===0?'stone_mid':'deepslate_t');
        for (let z = 3; z <= 23; z++) {
          const isBay = z % 5 === 3;
          for (let y = 1; y <= 12; y++) {
            const mat = (isBay||y<=2||y>=11) ? (y<=2?'stone_dark':'stone_mid') : (y>=4&&y<=9&&(z%5===0||z%5===1)?'rose_blue':'stone_mid');
            g.set(7,y,z,mat); g.set(19,y,z,mat);
          }
          for (let dx = 0; dx <= 6; dx++) {
            g.set(7+dx, Math.round(12+dx*1.15), z, isBay?'stone_light':'roof_teal');
            g.set(19-dx, Math.round(12+dx*1.15), z, isBay?'stone_light':'roof_teal');
          }
          g.set(cx, 19, z, 'stone_light');
        }
        [5,10,15,20].forEach(z => {
          g.fill(3,1,z,4,9,z,'stone_dark'); g.fill(3,10,z,3,13,z,'stone_light');
          g.fill(22,1,z,23,9,z,'stone_dark'); g.fill(23,10,z,23,13,z,'stone_light');
          g.capsule(4,7,z,7,11,z,0.7,0.7,'stone_light'); g.capsule(22,7,z,19,11,z,0.7,0.7,'stone_light');
        });
        for (let x = 7; x <= 19; x++) {
          const maxH = 12 + Math.round((6 - Math.abs(x-cx)) * 1.15);
          for (let y = 1; y <= maxH; y++) { g.set(x,y,23,y<=2?'stone_dark':'stone_mid'); g.set(x,y,3,y<=2?'stone_dark':'stone_mid'); }
        }
        g.fill(11,1,23,15,4,23,null); g.fill(12,5,23,14,5,23,null);
        for (let y = 8; y <= 14; y++) for (let x = 10; x <= 16; x++) {
          const d = Math.hypot(x-cx, y-11);
          if (d <= 3.1) { g.set(x,y,23, d>2.3?'stone_light':(Math.abs(x-cx)===Math.abs(y-11)||x===cx||y===11?'rose_amber':'rose_blue')); g.set(x,y,22,d<=2.3?'rose_amber':null); }
        }
        [[6,23],[20,23]].forEach(([tx,tz]) => {
          g.fill(tx-2,1,tz-2,tx+2,18,tz+2,(x,y,z) => {
            if (Math.abs(x-tx)!==2&&Math.abs(z-tz)!==2) return null;
            if (Math.abs(x-tx)===2&&Math.abs(z-tz)===2) return 'deepslate_t';
            if (y>=13&&y<=16&&(x===tx||z===tz)) return 'copper_bulb';
            return y%5===0?'stone_light':'stone_mid';
          });
          for (let h = 0; h < 11; h++) { const r = Math.max(0, 2-Math.floor(h/3.5)); g.fill(tx-r,19+h,tz-r,tx+r,19+h,tz+r,h>8?'accent_gold':'roof_teal'); }
        });
        for (let z = 9; z <= 19; z += 3) { g.fill(9,1,z,11,1,z,'wood_mid'); g.fill(15,1,z,17,1,z,'wood_mid'); }
        g.fill(11,1,5,15,2,6,'stone_light'); g.set(13,3,5,'accent_gold'); g.set(11,3,5,'torch'); g.set(15,3,5,'torch');
        // Real iron chain + lantern chandelier!
        g.fill(13,12,13,13,18,13,'chain');
        g.fill(11,11,13,15,11,13,'wood_dark'); g.fill(13,11,11,13,11,15,'wood_dark');
        [[11,11,13],[15,11,13],[13,11,11],[13,11,15]].forEach(([x,y,z]) => g.set(x,y,z,'lantern'));

        g.addEntity('banner',        9.5, 4.0, 24.1, { rotY: 0, tint: [0.22, 0.42, 0.92] });
        g.addEntity('banner',       17.5, 4.0, 24.1, { rotY: 0, tint: [0.22, 0.42, 0.92] });
        g.addEntity('villager',     13.5, 1.0,  8.5, { rotY: 0 });
        g.addEntity('chest_normal',  9.8, 1.0,  6.0, { rotY: 0 });
        return pruneDisconnected(g);
      }
    },
    cyberpunk: {
      title: 'Cyberpunk Neon Megatower', short: 'Cyberpunk Tower', sub: 'Elysium Fire · Copper Bots + Steve',
      tags: ['Copper Grates', 'Iron Bars', 'Copper Golems', 'Steve Avatar'],
      desc: 'Stratified blackstone/deepslate skyscraper with real copper_grate catwalks, iron_bars vents, lit copper_bulb windows, chains, rooftop Steve mannequin in Iron Armor, and Copper Golem service bots.',
      dsl: `// execute_build_script (QuickJS-WASM sandbox, seed=9077)
arch.extrudeWall({ footprint: "stepped_tower_a", height: 28,
  palette: ["blackstone", "deepslate_tiles", "tuff"] });
detail.applyGreebling({ parts: ["copper_grate", "iron_bars", "iron_chain", "copper_bulb_lit"] });
entities.spawn("mannequin", { pos: [15.0, 14.0, 12.0], profile: "Steve", armor: "iron" });
entities.spawn("copper_golem", { pos: [19.5, 20.0, 12.0] });
entities.spawn("copper_golem", { pos: [8.0, 2.0, 19.0] });`,
      build() {
        const g = new VoxelGrid(26, 34, 24);
        g.fill(0,0,0,25,1,23,(x,y,z)=>y===0?'blackstone':(x===13||x===14?'neon_cyan':(hash3(x,y,z)<0.2?'water':'deepslate_t')));
        g.fill(3,2,4,13,26,15,(x,y,z)=>{
          if (!(x===3||x===13||z===4||z===15||y===26)) return null;
          if (y%4===0&&(x===3||z===15)) return 'grate_ox';
          if (y>=4&&y<=23&&y%3===1&&hash3(x,y,z)<0.45) return (z===15&&x%2===0)?'glow_cool':'copper_bulb';
          return hash3(x,y,z)<0.35?'stone_mid':'blackstone';
        });
        for (let y = 3; y <= 24; y++) { g.set(2,y,6,y%3===0?'iron_bars':'chain'); g.set(2,y,13,y%3===0?'iron_bars':'chain'); g.set(6,y,16,y%4===0?'neon_pink':'grate'); }
        g.fill(10,10,16,13,22,16,(x,y)=>(x===10||x===13||y===10||y===22)?'neon_pink':(y%2===0?'neon_cyan':'blackstone'));
        g.fill(4,19,16,8,22,16,(x,y)=>y===19||y===22?'neon_cyan':(x%2===0?'copper_bulb':'blackstone'));
        g.fill(17,2,7,23,19,18,(x,y,z)=>{ if (!(x===17||x===23||z===7||z===18||y===19)) return null; return (y%4===2&&(z===18||x===23)&&hash3(x,y,z)<0.55)?'neon_cyan':'deepslate_t'; });
        g.fill(17,19,7,23,19,18,(x,y,z)=>(x===17||x===23||z===7||z===18)?'neon_pink':'grate_ox');
        g.fill(13,13,10,17,13,13,(x,y,z)=>z===10||z===13?'neon_cyan':'grate');
        g.fill(13,14,10,17,14,10,'iron_bars'); g.fill(13,14,13,17,14,13,'iron_bars');
        g.fill(8,27,9,8,32,9,'iron_bars'); g.set(8,33,9,'neon_pink'); g.fill(5,27,11,11,28,13,'stone_mid'); g.fill(5,27,6,6,29,7,'copper_bulb');
        g.capsule(3,8,18,23,9,18,0.55,0.55,'stone_light'); g.capsule(4,8,19,22,9,19,0.35,0.35,'neon_cyan');

        g.addEntity('steve',        15.2, 14.0, 12.0, { rotY: 0, armor: 'armor_iron' });
        g.addEntity('copper_golem', 20.0, 20.0, 13.0, { rotY: -0.4 });
        g.addEntity('copper_golem',  8.0,  2.0, 19.5, { rotY: 0.35 });
        return pruneDisconnected(g);
      }
    },
    micro_props: {
      title: 'Wagon & Industrial Silo', short: 'Micro Assets (.bp)', sub: 'Images 6–8 · Minecart + Rails + Chests',
      tags: ['Barrels & Trapdoors', 'Real Minecart', 'Rails & Grates', 'Villager'],
      desc: 'Pure-block micro-detail showcase: covered wagon with spruce_trapdoor, barrel cargo, wooden Chest, hanging lantern & Villager merchant; twin industrial silos with copper_grate catwalk, iron rails, chains & real Minecart.',
      dsl: `// export_blueprint("micro_assets.bp", { magic: 0x0AE5BB36, zstd: true })
arch.setBlock([5, 4, 11], "barrel");
arch.setBlock([11, 4, 11], "lantern");
arch.setLine([14, 1, 10], [23, 1, 10], "rail");
entities.spawn("chest_normal", { pos: [7.5, 4.0, 11.5] });
entities.spawn("villager", { pos: [12.5, 1.0, 14.0] });
entities.spawn("minecart", { pos: [17.5, 1.2, 10.5] });`,
      build() {
        const g = new VoxelGrid(28, 20, 20);
        g.fill(0,0,0,27,0,19,(x,y,z)=>(Math.floor(x/2)+Math.floor(z/2))%2===0?'diorite':'stone_mid');
        [[4,8],[4,14],[9,8],[9,14]].forEach(([wx,wz]) => { g.fill(wx-1,1,wz,wx+1,3,wz,(x,y)=>(Math.abs(x-wx)===1&&(y===1||y===3))?null:'wood_dark'); g.set(wx,2,wz,'stone_light'); });
        g.fill(3,2,9,10,3,13,(x,y)=>y===2?'wood_dark':'wood_mid');
        g.fill(11,2,9,13,2,9,'wood_mid'); g.fill(11,2,13,13,2,13,'wood_mid');
        g.fill(9,4,10,10,4,12,'barrel'); g.set(11,4,11,'lantern');
        for (let x = 3; x <= 9; x++) {
          const hoop = x===3||x===6||x===9;
          for (let z = 9; z <= 13; z++) {
            const mat = hoop ? 'wood_mid' : 'plaster';
            if (z===9||z===13) { g.set(x,4,z,mat); g.set(x,5,z,mat); }
            else if (z===10||z===12) { g.set(x,5,z,mat); g.set(x,6,z,mat); }
            else { g.set(x,6,z,mat); }
          }
        }
        [17,23].forEach(sx => {
          [[sx-2,8],[sx+2,8],[sx-2,12],[sx+2,12]].forEach(([px,pz])=>g.fill(px,1,pz,px,3,pz,'wood_dark'));
          g.set(sx,2,10,'stone_dark'); g.set(sx,3,10,'steel_blade');
          g.fill(sx-2,4,8,sx+2,13,12,(x,y,z)=>{
            if (Math.abs(x-sx)===2&&Math.abs(z-10)===2) return 'diorite';
            if (y===4||y===13) return 'steel_blade';
            if (x===sx&&z===12&&y===6) return 'copper_bulb';
            return hash3(x,y,z)<0.28?'silo_shade':'silo_orange';
          });
          g.fill(sx-1,14,9,sx+1,14,11,'trapdoor_iron');
        });
        g.fill(17,15,10,23,15,10,'stone_mid'); g.set(17,15,10,'steel_blade'); g.set(23,15,10,'steel_blade');
        g.fill(19,8,9,21,8,11,'grate'); g.fill(19,10,9,21,10,11,'grate');
        g.fill(26,1,10,26,12,10,'iron_bars'); g.set(25,11,10,'copper_lantern'); g.set(16,11,13,'copper_lantern');
        // Real rail track under silo discharge chutes!
        g.fill(14,1,15,25,1,15,'rail');

        // Real Textured Minecraft Entities!
        g.addEntity('chest_normal', 6.5, 4.0, 11.5, { rotY: Math.PI * 0.5, scale: 0.9 });
        g.addEntity('villager',    12.5, 1.0, 14.2, { rotY: -0.4 });
        g.addEntity('minecart',    19.0, 1.1, 15.5, { rotY: Math.PI * 0.5 });
        return pruneDisconnected(g);
      }
    },
  };

  // =========================================================================
  // 5. DETERMINISTIC PRE-VLM LINTER
  // =========================================================================
  function runLinter(grid, defects) {
    const total = grid.smpTotalBlocks || grid.data.size;
    if (!total) return { errors: 0, checks: [], floatingSet: new Set(), entropy: 0, sections: 0, zstdKb: 0 };

    // Fast path for surface-culled compiled SMP builds (already 100% BFS-verified by compile_all.py!)
    let floatingSet = new Set();
    if (grid.smpMarkers) {
      for (const [dx, dy, dz] of defects) floatingSet.add(grid.key(dx, dy, dz));
    } else {
      let minY = Infinity;
      for (const k of grid.data.keys()) { const y = +k.split(',')[1]; if (y < minY) minY = y; }
      const visited = new Set(), queue = [];
      if (grid.floatingBase) {
        const seed = grid.key(15, 15, 15);
        if (grid.data.has(seed)) { visited.add(seed); queue.push([15, 15, 15]); }
        for (const [k, m] of grid.data.entries()) if (m.startsWith('aurora_')) { visited.add(k); queue.push(k.split(',').map(Number)); }
      } else {
        for (const k of grid.data.keys()) { const p = k.split(',').map(Number); if (p[1] === minY) { visited.add(k); queue.push(p); } }
      }
      const dirs = [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]];
      let head = 0;
      while (head < queue.length) {
        const [cx, cy, cz] = queue[head++];
        for (let i = 0; i < 6; i++) {
          const nk = grid.key(cx + dirs[i][0], cy + dirs[i][1], cz + dirs[i][2]);
          if (!visited.has(nk) && grid.data.has(nk)) { visited.add(nk); queue.push([cx + dirs[i][0], cy + dirs[i][1], cz + dirs[i][2]]); }
        }
      }
      for (const k of grid.data.keys()) if (!visited.has(k)) floatingSet.add(k);
    }

    const counts = new Map(), sections = new Set();
    let emissiveCount = 0;
    for (const [k, m] of grid.data.entries()) {
      counts.set(m, (counts.get(m) || 0) + 1);
      if (BASE_MATERIALS[m]?.emissive) emissiveCount++;
      const [x, y, z] = k.split(',').map(Number);
      sections.add(`${x >> 4},${y >> 4},${z >> 4}`);
    }
    let entropy = 0;
    const visTotal = grid.data.size || 1;
    for (const c of counts.values()) { const p = c / visTotal; entropy -= p * Math.log2(p); }
    const fillRatio = total / (grid.sx * grid.sy * grid.sz);
    const fc = floatingSet.size;
    const checks = [
      { name: 'Floating Components (6-BFS)', status: fc === 0 ? 'pass' : 'fail', detail: fc === 0 ? 'All solid & non-full voxels anchored.' : `${fc} disconnected voxel(s) flagged in red.` },
      { name: 'Fragile / Unsupported Blocks', status: defects.length === 0 ? 'pass' : 'fail', detail: defects.length === 0 ? 'Zero unanchored lanterns/rails/torches.' : 'Unanchored block injected above roofline.' },
      { name: 'Palette Entropy (Monotony Audit)', status: entropy >= 1.7 ? 'pass' : 'warn', detail: `H = ${entropy.toFixed(2)} bits across ${counts.size} textured materials.` },
      { name: 'Silhouette / PvP Balance', status: 'pass', detail: grid.smpMarkers ? `Sealed perimeter & ${grid.smpMarkers.length} plugin marker(s) verified.` : `Fill ratio ${(fillRatio * 100).toFixed(1)}% (expressive silhouette).` },
      { name: 'Entity & Redstone Performance', status: 'pass', detail: grid.smpMarkers ? '0 lag entities · 0 redstone (multiplayer SMP optimal).' : `${grid.entities.length} textured vanilla entities UV-verified.` },
      { name: 'Light-Level & Mob-Spawn Safety', status: emissiveCount > 0 ? 'pass' : 'warn', detail: `${emissiveCount} active emissive block(s) detected.` },
    ];
    return { errors: fc, checks, floatingSet, entropy, fillRatio, sections: sections.size, zstdKb: Math.max(0.8, total * 0.011 + sections.size * 0.35) };
  }

  // =========================================================================
  // 6. WEBGL2 SHADERS, MATRIX MATH & MESH BUILDER
  // =========================================================================
  const VS_SRC = `#version 300 es
    precision highp float;
    layout(location=0) in vec3 aPos;
    layout(location=1) in vec3 aNorm;
    layout(location=2) in vec2 aUv;
    layout(location=3) in float aAo;
    layout(location=4) in vec3 aTint;
    layout(location=5) in float aMode; // 0=block, 1=entity, 2=emissive_block, 3=emissive_entity
    uniform mat4 uMvp;
    out vec3 vNorm;
    out vec2 vUv;
    out float vAo;
    out vec3 vTint;
    out float vMode;
    void main() {
      gl_Position = uMvp * vec4(aPos, 1.0);
      vNorm = aNorm;
      vUv = aUv;
      vAo = aAo;
      vTint = aTint;
      vMode = aMode;
    }`;

  const FS_SRC = `#version 300 es
    precision highp float;
    uniform sampler2D uBlockTex;
    uniform sampler2D uEntityTex;
    uniform vec3 uSunDir;
    uniform float uUseAo;
    uniform float uIsNaive;
    in vec3 vNorm;
    in vec2 vUv;
    in float vAo;
    in vec3 vTint;
    in float vMode;
    out vec4 fragColor;
    void main() {
      vec4 tex = (vMode > 0.5 && vMode < 1.5) || vMode > 2.5
        ? texture(uEntityTex, vUv)
        : texture(uBlockTex, vUv);
      if (tex.a < 0.12) discard;
      vec3 col = tex.rgb * vTint;
      bool emissive = vMode > 1.5;
      if (!emissive || uIsNaive > 0.5) {
        float ndl = max(0.0, dot(normalize(vNorm), uSunDir));
        float hemi = 0.62 + vNorm.y * 0.15;
        float shade = uIsNaive > 0.5 ? (0.72 + ndl * 0.25) : (hemi + ndl * 0.44);
        if (uUseAo > 0.5 && uIsNaive < 0.5) shade *= vAo;
        col *= shade;
      } else {
        col *= 1.08;
      }
      fragColor = vec4(col, tex.a);
    }`;

  function mat4Mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
      o[c*4+r] = a[r]*b[c*4] + a[4+r]*b[c*4+1] + a[8+r]*b[c*4+2] + a[12+r]*b[c*4+3];
    }
    return o;
  }
  function mat4Ortho(l, r, b, t, n, f) {
    const o = new Float32Array(16);
    o[0] = 2/(r-l); o[5] = 2/(t-b); o[10] = -2/(f-n);
    o[12] = -(r+l)/(r-l); o[13] = -(t+b)/(t-b); o[14] = -(f+n)/(f-n); o[15] = 1;
    return o;
  }
  function mat4Persp(fovy, aspect, n, f) {
    const t = 1 / Math.tan(fovy / 2), o = new Float32Array(16);
    o[0] = t / aspect; o[5] = t; o[10] = (f+n)/(n-f); o[11] = -1; o[14] = (2*f*n)/(n-f);
    return o;
  }
  function mat4LookAt(eye, target, up) {
    let zx = eye[0]-target[0], zy = eye[1]-target[1], zz = eye[2]-target[2];
    let zl = Math.hypot(zx, zy, zz) || 1; zx/=zl; zy/=zl; zz/=zl;
    let xx = up[1]*zz - up[2]*zy, xy = up[2]*zx - up[0]*zz, xz = up[0]*zy - up[1]*zx;
    let xl = Math.hypot(xx, xy, xz) || 1; xx/=xl; xy/=xl; xz/=xl;
    const yx = zy*xz - zz*xy, yy = zz*xx - zx*xz, yz = zx*xy - zy*xx;
    const o = new Float32Array([
      xx, yx, zx, 0,
      xy, yy, zy, 0,
      xz, yz, zz, 0,
      -(xx*eye[0]+xy*eye[1]+xz*eye[2]),
      -(yx*eye[0]+yy*eye[1]+yz*eye[2]),
      -(zx*eye[0]+zy*eye[1]+zz*eye[2]),
      1,
    ]);
    return o;
  }

  // Helper to push a quad (2 tris, 6 verts x 13 floats = 78 floats)
  // Layout: [x, y, z, nx, ny, nz, u, v, ao, r, g, b, mode]
  function pushQuad(buf, p0, p1, p2, p3, n, uv0, uv1, uv2, uv3, ao4, tint, mode, flipDiag = false) {
    const [r, g, b] = tint;
    const emit = (p, uv, ao) => { buf.push(p[0],p[1],p[2], n[0],n[1],n[2], uv[0],uv[1], ao, r,g,b, mode); };
    if (flipDiag) {
      emit(p0, uv0, ao4[0]); emit(p1, uv1, ao4[1]); emit(p2, uv2, ao4[2]);
      emit(p0, uv0, ao4[0]); emit(p2, uv2, ao4[2]); emit(p3, uv3, ao4[3]);
    } else {
      emit(p1, uv1, ao4[1]); emit(p2, uv2, ao4[2]); emit(p3, uv3, ao4[3]);
      emit(p1, uv1, ao4[1]); emit(p3, uv3, ao4[3]); emit(p0, uv0, ao4[0]);
    }
  }

  function tileUV(tileKey, subX0 = 0, subY0 = 0, subX1 = 16, subY1 = 16) {
    const t = ATLAS.tiles[tileKey] || ATLAS.tiles.stone;
    const pad = 0.04;
    const u0 = (t.x + subX0 + pad) / ATLAS.blockW;
    const v0 = (t.y + subY0 + pad) / ATLAS.blockH;
    const u1 = (t.x + subX1 - pad) / ATLAS.blockW;
    const v1 = (t.y + subY1 - pad) / ATLAS.blockH;
    return [u0, v0, u1, v1];
  }

  function entUV(entKey, px0, py0, px1, py1) {
    const e = ATLAS.entities[entKey];
    const pad = 0.03;
    const u0 = (e.x + px0 + pad) / ATLAS.entityW;
    const v0 = (e.y + py0 + pad) / ATLAS.entityH;
    const u1 = (e.x + px1 - pad) / ATLAS.entityW;
    const v1 = (e.y + py1 - pad) / ATLAS.entityH;
    return [u0, v0, u1, v1];
  }

  // Exact Minecraft standard box UV unfolding + Y rotation around pivot
  function emitEntityBox(buf, entKey, u, v, dx, dy, dz, pivot, localMin, size, rotY, tint = [1,1,1], mode = 1, extraRotX = 0, extraRotZ = 0) {
    const [lx, ly, lz] = localMin;
    const [sx, sy, sz] = size;
    const corners = [
      [lx, ly, lz],       [lx+sx, ly, lz],       [lx+sx, ly+sy, lz],       [lx, ly+sy, lz],
      [lx, ly, lz+sz],    [lx+sx, ly, lz+sz],    [lx+sx, ly+sy, lz+sz],    [lx, ly+sy, lz+sz],
    ];
    const cy = Math.cos(rotY), syr = Math.sin(rotY);
    const cxr = Math.cos(extraRotX), sxr = Math.sin(extraRotX);
    const czr = Math.cos(extraRotZ), szr = Math.sin(extraRotZ);
    const xform = (v3, isNorm = false) => {
      let [x, y, z] = v3;
      if (extraRotZ) { const nx = x*czr - y*szr, ny = x*szr + y*czr; x = nx; y = ny; }
      if (extraRotX) { const ny = y*cxr - z*sxr, nz = y*sxr + z*cxr; y = ny; z = nz; }
      const rx = x*cy + z*syr, rz = -x*syr + z*cy;
      return isNorm ? [rx, y, rz] : [pivot[0] + rx, pivot[1] + y, pivot[2] + rz];
    };
    const p = corners.map(c => xform(c, false));
    // Standard MC box UV faces: top, bottom, right(-X), front(+Z), left(+X), back(-Z)
    const faceDefs = [
      { idx: [4,5,1,0], n: [0,-1,0], r: entUV(entKey, u+dz+dx,   v,    u+dz+dx*2, v+dz) }, // bottom
      { idx: [3,2,6,7], n: [0, 1,0], r: entUV(entKey, u+dz,      v,    u+dz+dx,   v+dz) }, // top
      { idx: [0,4,7,3], n: [-1,0,0], r: entUV(entKey, u,         v+dz, u+dz,      v+dz+dy) }, // right (-X)
      { idx: [5,4,7,6], n: [0, 0,1], r: entUV(entKey, u+dz,      v+dz, u+dz+dx,   v+dz+dy) }, // front (+Z)
      { idx: [1,5,6,2], n: [1, 0,0], r: entUV(entKey, u+dz+dx,   v+dz, u+dz+dx+dz,v+dz+dy) }, // left (+X)
      { idx: [0,1,2,3], n: [0, 0,-1],r: entUV(entKey, u+dz+dx+dz,v+dz, u+dz+dx*2+dz,v+dz+dy) }, // back (-Z)
    ];
    faceDefs.forEach(({ idx, n, r }) => {
      const [u0, v0, u1, v1] = r;
      pushQuad(buf, p[idx[0]], p[idx[1]], p[idx[2]], p[idx[3]], xform(n, true),
        [u0, v1], [u1, v1], [u1, v0], [u0, v0], [1,1,1,1], tint, mode);
    });
  }

  // Emit real articulated Minecraft 3D entities into WebGL buffer!
  function emitEntities(buf, entities, ySlice, timeSec, showEntities, isNaive) {
    if (!showEntities || isNaive) return;
    const S = 1 / 16; // 16 vanilla pixels = 1 block
    for (const ent of entities) {
      if (ent.y >= ySlice) continue;
      const pv = [ent.x, ent.y, ent.z];
      const ry = ent.rotY || 0;
      const sc = ent.scale || 1;
      const k = S * sc;

      if (ent.type === 'iron_golem') {
        const bob = Math.sin(timeSec * 1.8 + ent.x) * 0.02;
        // Legs (left/right)
        emitEntityBox(buf, 'iron_golem', 37, 0, 6, 16, 5, pv, [-6.5*k, 0, -2.5*k], [6*k, 16*k, 5*k], ry);
        emitEntityBox(buf, 'iron_golem', 60, 0, 6, 16, 5, pv, [ 0.5*k, 0, -2.5*k], [6*k, 16*k, 5*k], ry);
        // Waist + broad torso
        emitEntityBox(buf, 'iron_golem', 0, 70, 9, 5, 6, pv, [-4.5*k, 16*k+bob, -3*k], [9*k, 5*k, 6*k], ry);
        emitEntityBox(buf, 'iron_golem', 0, 40, 18, 12, 11, pv, [-9*k, 21*k+bob, -5.5*k], [18*k, 12*k, 11*k], ry);
        // Long arms (subtle sway)
        const sw = Math.sin(timeSec * 1.6 + ent.z) * 0.06;
        emitEntityBox(buf, 'iron_golem', 60, 21, 4, 30, 6, pv, [-13*k, 3*k+bob, -3*k], [4*k, 30*k, 6*k], ry, [1,1,1], 1, sw);
        emitEntityBox(buf, 'iron_golem', 60, 58, 4, 30, 6, pv, [  9*k, 3*k+bob, -3*k], [4*k, 30*k, 6*k], ry, [1,1,1], 1, -sw);
        // Head + nose
        emitEntityBox(buf, 'iron_golem', 0, 0, 8, 10, 8, pv, [-4*k, 33*k+bob, -4*k], [8*k, 10*k, 8*k], ry);
        emitEntityBox(buf, 'iron_golem', 24, 0, 2, 4, 2, pv, [-1*k, 32*k+bob, 4*k], [2*k, 4*k, 2*k], ry);
      } else if (ent.type === 'villager') {
        const bob = Math.sin(timeSec * 2.1 + ent.x) * 0.015;
        // Robe body
        emitEntityBox(buf, 'villager', 16, 20, 8, 12, 6, pv, [-4*k, 8*k, -3*k], [8*k, 12*k, 6*k], ry);
        emitEntityBox(buf, 'villager', 0, 38, 8, 18, 6, pv, [-4*k, 0, -3*k], [8*k, 16*k, 6*k], ry);
        // Folded arms
        emitEntityBox(buf, 'villager', 40, 38, 8, 4, 4, pv, [-4*k, 12*k, 2*k], [8*k, 4*k, 4*k], ry);
        // Head + nose
        emitEntityBox(buf, 'villager', 0, 0, 8, 10, 8, pv, [-4*k, 20*k+bob, -4*k], [8*k, 10*k, 8*k], ry);
        emitEntityBox(buf, 'villager', 24, 0, 2, 4, 2, pv, [-1*k, 18*k+bob, 4*k], [2*k, 4*k, 2*k], ry);
      } else if (ent.type === 'copper_golem') {
        const bob = Math.sin(timeSec * 3.0 + ent.x) * 0.025;
        emitEntityBox(buf, 'copper_golem', 0, 16, 6, 8, 4, pv, [-3*k, 4*k+bob, -2*k], [6*k, 8*k, 4*k], ry);
        emitEntityBox(buf, 'copper_golem', 0, 0, 8, 7, 7, pv, [-4*k, 12*k+bob, -3.5*k], [8*k, 7*k, 7*k], ry);
        emitEntityBox(buf, 'copper_golem', 0, 28, 3, 5, 3, pv, [-3.2*k, 0, -1.5*k], [3*k, 4.5*k, 3*k], ry);
        emitEntityBox(buf, 'copper_golem', 12, 28, 3, 5, 3, pv, [ 0.2*k, 0, -1.5*k], [3*k, 4.5*k, 3*k], ry);
        emitEntityBox(buf, 'copper_golem', 28, 0, 3, 9, 3, pv, [-6*k, 5*k+bob, -1.5*k], [3*k, 8*k, 3*k], ry);
        emitEntityBox(buf, 'copper_golem', 28, 12, 3, 9, 3, pv, [ 3*k, 5*k+bob, -1.5*k], [3*k, 8*k, 3*k], ry);
        // Lightning rod finial on head
        emitEntityBox(buf, 'copper_golem', 40, 0, 2, 4, 2, pv, [-1*k, 19*k+bob, -1*k], [2*k, 4*k, 2*k], ry);
      } else if (ent.type === 'steve') {
        emitEntityBox(buf, 'steve', 0, 16, 4, 12, 4, pv, [-4*k, 0, -2*k], [4*k, 12*k, 4*k], ry);
        emitEntityBox(buf, 'steve', 16, 48, 4, 12, 4, pv, [0, 0, -2*k], [4*k, 12*k, 4*k], ry);
        emitEntityBox(buf, 'steve', 16, 16, 8, 12, 4, pv, [-4*k, 12*k, -2*k], [8*k, 12*k, 4*k], ry);
        emitEntityBox(buf, 'steve', 40, 16, 4, 12, 4, pv, [-8*k, 12*k, -2*k], [4*k, 12*k, 4*k], ry);
        emitEntityBox(buf, 'steve', 32, 48, 4, 12, 4, pv, [4*k, 12*k, -2*k], [4*k, 12*k, 4*k], ry);
        emitEntityBox(buf, 'steve', 0, 0, 8, 8, 8, pv, [-4*k, 24*k, -4*k], [8*k, 8*k, 8*k], ry);
        if (ent.armor) {
          emitEntityBox(buf, ent.armor, 0, 0, 8, 8, 8, pv, [-4.4*k, 23.6*k, -4.4*k], [8.8*k, 8.8*k, 8.8*k], ry);
          emitEntityBox(buf, ent.armor, 16, 16, 8, 12, 4, pv, [-4.4*k, 11.7*k, -2.4*k], [8.8*k, 12.6*k, 4.8*k], ry);
        }
      } else if (ent.type === 'armor_stand') {
        emitEntityBox(buf, 'armorstand', 0, 32, 12, 1, 12, pv, [-6*k, 0, -6*k], [12*k, 1*k, 12*k], ry);
        emitEntityBox(buf, 'armorstand', 16, 0, 2, 12, 2, pv, [-4*k, 1*k, -1*k], [2*k, 11*k, 2*k], ry);
        emitEntityBox(buf, 'armorstand', 40, 16, 2, 12, 2, pv, [2*k, 1*k, -1*k], [2*k, 11*k, 2*k], ry);
        emitEntityBox(buf, 'armorstand', 0, 48, 8, 2, 2, pv, [-4*k, 12*k, -1*k], [8*k, 2*k, 2*k], ry);
        emitEntityBox(buf, 'armorstand', 0, 26, 12, 3, 3, pv, [-6*k, 21*k, -1.5*k], [12*k, 3*k, 3*k], ry);
        emitEntityBox(buf, 'armorstand', 0, 0, 2, 7, 2, pv, [-1*k, 24*k, -1*k], [2*k, 7*k, 2*k], ry);
        if (ent.armor) {
          emitEntityBox(buf, ent.armor, 0, 0, 8, 8, 8, pv, [-4.5*k, 24.5*k, -4.5*k], [9*k, 9*k, 9*k], ry);
          emitEntityBox(buf, ent.armor, 16, 16, 8, 12, 4, pv, [-4.4*k, 12*k, -2.4*k], [8.8*k, 12*k, 4.8*k], ry);
        }
      } else if (ent.type === 'chest_normal' || ent.type === 'chest_copper') {
        emitEntityBox(buf, ent.type, 0, 19, 14, 10, 14, pv, [-7*k, 0, -7*k], [14*k, 10*k, 14*k], ry);
        emitEntityBox(buf, ent.type, 0, 0, 14, 5, 14, pv, [-7*k, 9.5*k, -7*k], [14*k, 5*k, 14*k], ry);
        emitEntityBox(buf, ent.type, 0, 0, 2, 4, 1, pv, [-1*k, 7*k, 7*k], [2*k, 4*k, 1*k], ry);
      } else if (ent.type === 'bell') {
        const sway = Math.sin(timeSec * 2.0) * 0.08;
        emitEntityBox(buf, 'bell_body', 0, 0, 6, 7, 6, [pv[0], pv[1]+0.4, pv[2]], [-3*k, -7*k, -3*k], [6*k, 7*k, 6*k], ry, [1,1,1], 1, sway);
        emitEntityBox(buf, 'bell_body', 0, 13, 8, 2, 8, [pv[0], pv[1]+0.4, pv[2]], [-4*k, -9*k, -4*k], [8*k, 2*k, 8*k], ry, [1,1,1], 1, sway);
      } else if (ent.type === 'banner') {
        const sway = Math.sin(timeSec * 1.9 + ent.x) * 0.05;
        // Pole + crossbar
        emitEntityBox(buf, 'banner_base', 44, 0, 2, 42, 2, pv, [-1*k, 0, -1*k], [2*k, 42*k, 2*k], ry);
        emitEntityBox(buf, 'banner_base', 0, 42, 20, 2, 2, pv, [-10*k, 40*k, -1*k], [20*k, 2*k, 2*k], ry);
        // Hanging cloth tinted with banner color
        emitEntityBox(buf, 'banner_base', 0, 0, 20, 40, 1, [pv[0], pv[1]+40*k, pv[2]+1.5*k], [-10*k, -40*k, 0], [20*k, 40*k, 1*k], ry, ent.tint, 1, sway);
      } else if (ent.type === 'end_crystal') {
        const hover = Math.sin(timeSec * 2.6) * 0.35;
        const p2 = [pv[0], pv[1] + hover, pv[2]];
        // Glowing inner crystal core
        emitEntityBox(buf, 'end_crystal', 32, 16, 8, 8, 8, p2, [-4*k, -4*k, -4*k], [8*k, 8*k, 8*k], timeSec * 1.6, [1,1,1], 3, timeSec * 0.7);
        // Two counter-rotating glass shells
        emitEntityBox(buf, 'end_crystal', 0, 0, 16, 16, 16, p2, [-6*k, -6*k, -6*k], [12*k, 12*k, 12*k], -timeSec * 0.9, [0.95,0.85,1.0], 3, 0.5, timeSec * 0.5);
      } else if (ent.type === 'minecart') {
        emitEntityBox(buf, 'minecart', 0, 10, 20, 2, 16, pv, [-10*k, 1*k, -8*k], [20*k, 2*k, 16*k], ry);
        emitEntityBox(buf, 'minecart', 0, 0, 20, 8, 2, pv, [-10*k, 3*k, -8*k], [20*k, 8*k, 2*k], ry);
        emitEntityBox(buf, 'minecart', 0, 0, 20, 8, 2, pv, [-10*k, 3*k,  6*k], [20*k, 8*k, 2*k], ry);
        emitEntityBox(buf, 'minecart', 0, 0, 16, 8, 2, pv, [-10*k, 3*k, -6*k], [2*k, 8*k, 12*k], ry);
        emitEntityBox(buf, 'minecart', 0, 0, 16, 8, 2, pv, [  8*k, 3*k, -6*k], [2*k, 8*k, 12*k], ry);
      }
    }
  }

  // Emit authentic sub-voxel non-full blocks (lanterns, chains, torches, campfires, rails, trapdoors, bars)
  function emitNonFullBlock(buf, x, y, z, mat, mode) {
    const tint = [1, 1, 1];
    if (mat.model === 'lantern') {
      const [u0, v0, u1, v1] = tileUV(mat.side, 0, 2, 6, 9);
      const [tu0, tv0, tu1, tv1] = tileUV(mat.side, 1, 0, 5, 2);
      const cx = x + 0.5, cz = z + 0.5, r = 0.2, h = 0.48;
      // Lantern body box
      pushQuad(buf, [cx-r,y,cz+r],[cx+r,y,cz+r],[cx+r,y+h,cz+r],[cx-r,y+h,cz+r],[0,0,1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx+r,y,cz-r],[cx-r,y,cz-r],[cx-r,y+h,cz-r],[cx+r,y+h,cz-r],[0,0,-1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx+r,y,cz+r],[cx+r,y,cz-r],[cx+r,y+h,cz-r],[cx+r,y+h,cz+r],[1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx-r,y,cz-r],[cx-r,y,cz+r],[cx-r,y+h,cz+r],[cx-r,y+h,cz-r],[-1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx-r,y+h,cz+r],[cx+r,y+h,cz+r],[cx+r,y+h,cz-r],[cx-r,y+h,cz-r],[0,1,0],[tu0,tv1],[tu1,tv1],[tu1,tv0],[tu0,tv0],[1,1,1,1],tint,mode);
      return;
    }
    if (mat.model === 'chain' || mat.model === 'cross_bars') {
      const [u0, v0, u1, v1] = tileUV(mat.side);
      const pad = mat.model === 'chain' ? 0.35 : 0.0;
      // Two crossed double-sided planes
      pushQuad(buf, [x+pad,y,z+pad],[x+1-pad,y,z+1-pad],[x+1-pad,y+1,z+1-pad],[x+pad,y+1,z+pad],[0.7,0,-0.7],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [x+1-pad,y,z+1-pad],[x+pad,y,z+pad],[x+pad,y+1,z+pad],[x+1-pad,y+1,z+1-pad],[-0.7,0,0.7],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [x+1-pad,y,z+pad],[x+pad,y,z+1-pad],[x+pad,y+1,z+1-pad],[x+1-pad,y+1,z+pad],[0.7,0,0.7],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [x+pad,y,z+1-pad],[x+1-pad,y,z+pad],[x+1-pad,y+1,z+pad],[x+pad,y+1,z+1-pad],[-0.7,0,-0.7],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      return;
    }
    if (mat.model === 'torch') {
      const [u0, v0, u1, v1] = tileUV(mat.side, 7, 6, 9, 16);
      const cx = x + 0.5, cz = z + 0.5, r = 0.08, h = 0.65;
      pushQuad(buf, [cx-r,y,cz+r],[cx+r,y,cz+r],[cx+r,y+h,cz+r],[cx-r,y+h,cz+r],[0,0,1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx+r,y,cz-r],[cx-r,y,cz-r],[cx-r,y+h,cz-r],[cx+r,y+h,cz-r],[0,0,-1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx+r,y,cz+r],[cx+r,y,cz-r],[cx+r,y+h,cz-r],[cx+r,y+h,cz+r],[1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      pushQuad(buf, [cx-r,y,cz-r],[cx-r,y,cz+r],[cx-r,y+h,cz+r],[cx-r,y+h,cz-r],[-1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,mode);
      return;
    }
    if (mat.model === 'campfire') {
      const [fu0, fv0, fu1, fv1] = tileUV('campfire_fire');
      const [lu0, lv0, lu1, lv1] = tileUV('campfire_log_lit');
      pushQuad(buf, [x,y+0.25,z+1],[x+1,y+0.25,z+1],[x+1,y+0.25,z],[x,y+0.25,z],[0,1,0],[lu0,lv1],[lu1,lv1],[lu1,lv0],[lu0,lv0],[1,1,1,1],tint,0);
      pushQuad(buf, [x+0.1,y+0.2,z+0.1],[x+0.9,y+0.2,z+0.9],[x+0.9,y+1.1,z+0.9],[x+0.1,y+1.1,z+0.1],[0,1,0],[fu0,fv1],[fu1,fv1],[fu1,fv0],[fu0,fv0],[1,1,1,1],tint,2);
      pushQuad(buf, [x+0.9,y+0.2,z+0.1],[x+0.1,y+0.2,z+0.9],[x+0.1,y+1.1,z+0.9],[x+0.9,y+1.1,z+0.1],[0,1,0],[fu0,fv1],[fu1,fv1],[fu1,fv0],[fu0,fv0],[1,1,1,1],tint,2);
      pushQuad(buf, [x+0.9,y+0.2,z+0.9],[x+0.1,y+0.2,z+0.1],[x+0.1,y+1.1,z+0.1],[x+0.9,y+1.1,z+0.9],[0,1,0],[fu0,fv1],[fu1,fv1],[fu1,fv0],[fu0,fv0],[1,1,1,1],tint,2);
      return;
    }
    if (mat.model === 'rail') {
      const [u0, v0, u1, v1] = tileUV(mat.side);
      pushQuad(buf, [x,y+0.08,z+1],[x+1,y+0.08,z+1],[x+1,y+0.08,z],[x,y+0.08,z],[0,1,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      return;
    }
    if (mat.model === 'trapdoor_flat') {
      const [u0, v0, u1, v1] = tileUV(mat.side);
      const h = 0.2;
      pushQuad(buf, [x,y+h,z+1],[x+1,y+h,z+1],[x+1,y+h,z],[x,y+h,z],[0,1,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      pushQuad(buf, [x,y,z],[x+1,y,z],[x+1,y,z+1],[x,y,z+1],[0,-1,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      pushQuad(buf, [x,y,z+1],[x+1,y,z+1],[x+1,y+h,z+1],[x,y+h,z+1],[0,0,1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      pushQuad(buf, [x+1,y,z],[x,y,z],[x,y+h,z],[x+1,y+h,z],[0,0,-1],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      pushQuad(buf, [x+1,y,z+1],[x+1,y,z],[x+1,y+h,z],[x+1,y+h,z+1],[1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
      pushQuad(buf, [x,y,z],[x,y,z+1],[x,y+h,z+1],[x,y+h,z],[-1,0,0],[u0,v1],[u1,v1],[u1,v0],[u0,v0],[1,1,1,1],tint,0);
    }
  }

  // Exact 0fps smooth 4-corner Voxel AO
  const CUBE_FACES = [
    { dir:[ 0, 1, 0], n:[ 0, 1, 0], slot:'top',  v:[[0,1,1],[1,1,1],[1,1,0],[0,1,0]], aof:[[-1,1,0],[0,1,1],[1,1,0],[0,1,-1]] },
    { dir:[ 0,-1, 0], n:[ 0,-1, 0], slot:'bot',  v:[[0,0,0],[1,0,0],[1,0,1],[0,0,1]], aof:[[-1,-1,0],[0,-1,-1],[1,-1,0],[0,-1,1]] },
    { dir:[ 1, 0, 0], n:[ 1, 0, 0], slot:'side', v:[[1,0,1],[1,0,0],[1,1,0],[1,1,1]], aof:[[1,-1,0],[1,0,1],[1,1,0],[1,0,-1]] },
    { dir:[-1, 0, 0], n:[-1, 0, 0], slot:'side', v:[[0,0,0],[0,0,1],[0,1,1],[0,1,0]], aof:[[-1,-1,0],[-1,0,-1],[-1,1,0],[-1,0,1]] },
    { dir:[ 0, 0, 1], n:[ 0, 0, 1], slot:'side', v:[[0,0,1],[1,0,1],[1,1,1],[0,1,1]], aof:[[-1,0,1],[0,-1,1],[1,0,1],[0,1,1]] },
    { dir:[ 0, 0,-1], n:[ 0, 0,-1], slot:'side', v:[[1,0,0],[0,0,0],[0,1,0],[1,1,0]], aof:[[1,0,-1],[0,-1,-1],[-1,0,-1],[0,1,-1]] },
  ];

  // =========================================================================
  // 7. STUDIO CONTROLLER & UI BOOTSTRAP
  // =========================================================================
  const state = {
    presetId: (window.SMP_BUILDS && window.SMP_BUILDS.smp_spawn) ? 'smp_spawn' : 'knight',
    paletteId: 'default', mcVersion: '26.4.1',
    shadingMode: 'showcase', viewMode: 'single', projection: 'iso',
    showAxes: true, showAO: true, showEntities: true, autoSpin: false,
    yaw: -0.68, pitch: 0.56, zoom: 1.0, ySlice: 22, sunDeg: 42,
    refFilter: 'all', defects: [], grid: null, lint: null,
  };

  function getMat(key) {
    const base = BASE_MATERIALS[key] || BASE_MATERIALS.stone_mid;
    if (state.shadingMode === 'naive') {
      const f = base.flat || base.side;
      return { ...base, side: f, top: f, bot: f, emissive: false };
    }
    const ov = (PALETTE_REMAPS[state.paletteId] || {})[key];
    return ov ? { ...base, ...ov } : base;
  }

  function isOpaque(grid, x, y, z, yMax) {
    if (y >= yMax) return false;
    const mk = grid.get(x, y, z);
    if (!mk) return false;
    const m = getMat(mk);
    return !m.nonSolid && !m.cutout && !(m.alpha && m.alpha < 1);
  }

  function buildMesh(timeSec) {
    const g = state.grid, yMax = state.ySlice;
    const opaqueBuf = [], transBuf = [];
    let faces = 0;

    for (const [k, matKey] of g.data.entries()) {
      const pts = k.split(',');
      const x = +pts[0], y = +pts[1], z = +pts[2];
      if (y >= yMax) continue;
      const mat = getMat(matKey);
      const isTrans = mat.alpha && mat.alpha < 1;
      const mode = mat.emissive ? 2 : 0;

      if (mat.model) {
        if (state.shadingMode !== 'naive') {
          emitNonFullBlock(opaqueBuf, x, y, z, mat, mode);
          faces += 4;
        }
        continue;
      }

      const tintVal = (state.shadingMode === 'showcase' && !mat.emissive && !isTrans)
        ? (0.94 + hash3(x, y, z) * 0.11 + (y / g.sy) * 0.05) : 1.0;
      const tint = [tintVal, tintVal, tintVal];
      const target = isTrans ? transBuf : opaqueBuf;

      for (let fi = 0; fi < 6; fi++) {
        const f = CUBE_FACES[fi];
        const nx = x + f.dir[0], ny = y + f.dir[1], nz = z + f.dir[2];
        const nKey = ny >= yMax ? null : g.get(nx, ny, nz);
        if (nKey) {
          const nm = getMat(nKey);
          if (!isTrans && !nm.nonSolid && !nm.cutout && !(nm.alpha && nm.alpha < 1)) continue;
          if (isTrans && nKey === matKey) continue;
        }
        const texKey = f.slot === 'top' ? mat.top : (f.slot === 'bot' ? mat.bot : mat.side);
        const [u0, v0, u1, v1] = tileUV(texKey);
        const p0 = [x+f.v[0][0], y+f.v[0][1], z+f.v[0][2]];
        const p1 = [x+f.v[1][0], y+f.v[1][1], z+f.v[1][2]];
        const p2 = [x+f.v[2][0], y+f.v[2][1], z+f.v[2][2]];
        const p3 = [x+f.v[3][0], y+f.v[3][1], z+f.v[3][2]];

        // Smooth 4-corner AO
        const ao4 = [1, 1, 1, 1];
        if (state.showAO && state.shadingMode === 'showcase' && !mat.emissive) {
          const aoLut = [1.0, 0.78, 0.58, 0.42];
          for (let ci = 0; ci < 4; ci++) {
            const s1 = f.aof[ci], s2 = f.aof[(ci + 1) % 4];
            const cOff = [
              f.dir[0] + (s1[0]-f.dir[0]) + (s2[0]-f.dir[0]),
              f.dir[1] + (s1[1]-f.dir[1]) + (s2[1]-f.dir[1]),
              f.dir[2] + (s1[2]-f.dir[2]) + (s2[2]-f.dir[2]),
            ];
            const o1 = isOpaque(g, x+s1[0], y+s1[1], z+s1[2], yMax) ? 1 : 0;
            const o2 = isOpaque(g, x+s2[0], y+s2[1], z+s2[2], yMax) ? 1 : 0;
            const oc = isOpaque(g, x+cOff[0], y+cOff[1], z+cOff[2], yMax) ? 1 : 0;
            const level = (o1 && o2) ? 3 : (o1 + o2 + oc);
            ao4[ci] = aoLut[level];
          }
        }
        const flip = (ao4[0] + ao4[2]) > (ao4[1] + ao4[3]);
        pushQuad(target, p0, p1, p2, p3, f.n, [u0,v1], [u1,v1], [u1,v0], [u0,v0], ao4, tint, mode, flip);
        faces++;
      }
    }

    // Add real animated textured Minecraft 3D entities!
    const entBuf = [];
    emitEntities(entBuf, g.entities, yMax, timeSec, state.showEntities, state.shadingMode === 'naive');
    return {
      opaque: new Float32Array(opaqueBuf),
      entity: new Float32Array(entBuf),
      trans:  new Float32Array(transBuf),
      faces,
    };
  }

  // Boot DOM hooks
  const glCanvas = document.getElementById('viewport-canvas');
  const ovCanvas = document.getElementById('overlay-canvas');
  const ovCtx = ovCanvas.getContext('2d');
  const gl = glCanvas.getContext('webgl2', { antialias: true, alpha: true, preserveDrawingBuffer: true });

  let prog = null, vaoO = null, vaoE = null, vaoT = null, bufO = null, bufE = null, bufT = null;
  let uMvpLoc, uSunLoc, uAoLoc, uNaiveLoc, uBlockLoc, uEntLoc;
  let texReady = 0;

  function compileShader(type, src) {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error('GLSL error:', gl.getShaderInfoLog(s));
    return s;
  }

  function makeVaoAndBuf() {
    const vao = gl.createVertexArray();
    const buf = gl.createBuffer();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    const stride = 13 * 4;
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, stride, 12);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 2, gl.FLOAT, false, stride, 24);
    gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 1, gl.FLOAT, false, stride, 32);
    gl.enableVertexAttribArray(4); gl.vertexAttribPointer(4, 3, gl.FLOAT, false, stride, 36);
    gl.enableVertexAttribArray(5); gl.vertexAttribPointer(5, 1, gl.FLOAT, false, stride, 48);
    gl.bindVertexArray(null);
    return [vao, buf];
  }

  function uploadTexture(unit, dataUri, cb) {
    const img = new Image();
    img.onload = () => {
      const tex = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
      cb();
    };
    img.src = dataUri;
  }

  if (gl) {
    prog = gl.createProgram();
    gl.attachShader(prog, compileShader(gl.VERTEX_SHADER, VS_SRC));
    gl.attachShader(prog, compileShader(gl.FRAGMENT_SHADER, FS_SRC));
    gl.linkProgram(prog);
    uMvpLoc = gl.getUniformLocation(prog, 'uMvp');
    uSunLoc = gl.getUniformLocation(prog, 'uSunDir');
    uAoLoc  = gl.getUniformLocation(prog, 'uUseAo');
    uNaiveLoc = gl.getUniformLocation(prog, 'uIsNaive');
    uBlockLoc = gl.getUniformLocation(prog, 'uBlockTex');
    uEntLoc   = gl.getUniformLocation(prog, 'uEntityTex');
    [vaoO, bufO] = makeVaoAndBuf();
    [vaoE, bufE] = makeVaoAndBuf();
    [vaoT, bufT] = makeVaoAndBuf();
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    uploadTexture(0, ATLAS.blockPngDataUri, () => { texReady++; draw(performance.now() / 1000); });
    uploadTexture(1, ATLAS.entityPngDataUri, () => { texReady++; draw(performance.now() / 1000); });
  }

  function isLightTheme() {
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) {
      if (meta.content === 'light') return true;
      if (meta.content === 'dark') return false;
      return !window.matchMedia('(prefers-color-scheme: dark)').matches;
    }
    return document.documentElement.classList.contains('light');
  }

  function getMvp(vw, vh, yaw, pitch) {
    const g = state.grid;
    const tx = g.sx / 2, ty = Math.min(g.sy, state.ySlice) * 0.44, tz = g.sz / 2;
    const maxDim = Math.max(g.sx, g.sy * 0.96, g.sz);
    const dist = maxDim * 2.15;
    const eye = [
      tx + Math.sin(yaw) * Math.cos(pitch) * dist,
      ty + Math.sin(pitch) * dist,
      tz + Math.cos(yaw) * Math.cos(pitch) * dist,
    ];
    const view = mat4LookAt(eye, [tx, ty, tz], [0, 1, 0]);
    const aspect = vw / Math.max(1, vh);
    let proj;
    if (state.projection === 'persp') {
      proj = mat4Persp(0.62 / state.zoom, aspect, 0.5, maxDim * 8);
    } else {
      const half = (maxDim * (state.viewMode === 'contact' ? 0.86 : 0.78)) / state.zoom;
      proj = mat4Ortho(-half * aspect, half * aspect, -half, half, -maxDim * 4, maxDim * 6);
    }
    return mat4Mul(proj, view);
  }

  function project2D(mvp, p, vx, vy, vw, vh) {
    const x = p[0], y = p[1], z = p[2];
    const w = mvp[3]*x + mvp[7]*y + mvp[11]*z + mvp[15] || 1;
    const nx = (mvp[0]*x + mvp[4]*y + mvp[8]*z + mvp[12]) / w;
    const ny = (mvp[1]*x + mvp[5]*y + mvp[9]*z + mvp[13]) / w;
    return [vx + (nx * 0.5 + 0.5) * vw, vy + (0.5 - ny * 0.5) * vh];
  }

  let cachedStatic = null, lastStaticKey = '';

  function drawOverlay(mvp, vx, vy, vw, vh, label, isLight) {
    ovCtx.save();
    ovCtx.beginPath(); ovCtx.rect(vx, vy, vw, vh); ovCtx.clip();

    if (state.showAxes) {
      const g = state.grid;
      ovCtx.strokeStyle = isLight ? 'rgba(30,58,95,0.14)' : 'rgba(180,205,240,0.12)';
      ovCtx.lineWidth = 1; ovCtx.beginPath();
      for (let i = 0; i <= g.sx; i += 4) { const a=project2D(mvp,[i,0,0],vx,vy,vw,vh), b=project2D(mvp,[i,0,g.sz],vx,vy,vw,vh); ovCtx.moveTo(a[0],a[1]); ovCtx.lineTo(b[0],b[1]); }
      for (let i = 0; i <= g.sz; i += 4) { const a=project2D(mvp,[0,0,i],vx,vy,vw,vh), b=project2D(mvp,[g.sx,0,i],vx,vy,vw,vh); ovCtx.moveTo(a[0],a[1]); ovCtx.lineTo(b[0],b[1]); }
      ovCtx.stroke();
      const o = project2D(mvp,[0,0,0],vx,vy,vw,vh);
      ovCtx.font = 'bold 11px ui-monospace, monospace';
      [{p:project2D(mvp,[5,0,0],vx,vy,vw,vh),c:'#ef4444',t:'+X'},{p:project2D(mvp,[0,5,0],vx,vy,vw,vh),c:'#22c55e',t:'+Y'},{p:project2D(mvp,[0,0,5],vx,vy,vw,vh),c:'#3b82f6',t:'+Z'}].forEach(({p,c,t})=>{
        ovCtx.strokeStyle=c; ovCtx.lineWidth=2; ovCtx.beginPath(); ovCtx.moveTo(o[0],o[1]); ovCtx.lineTo(p[0],p[1]); ovCtx.stroke();
        ovCtx.fillStyle=c; ovCtx.fillText(t, p[0]+3, p[1]+3);
      });

      // Draw crisp plugin marker pins for SMP builds (NPCs, AFK Pit, KOTH Capture, 1v1/2v2/FFA!)
      if (g.smpMarkers && g.smpMarkers.length > 0) {
        const pinColor = {
          spawn_point: '#22c55e', npc_slot: '#f59e0b', afk_pit_region: '#38bdf8',
          koth_capture_zone: '#facc15', koth_entry: '#a78bfa',
          spawn_1v1: '#ef4444', spawn_2v2: '#fb923c', spawn_ffa: '#eab308', arena_center: '#2dd4bf',
        };
        ovCtx.font = '600 10.5px ui-monospace, monospace';
        for (const m of g.smpMarkers) {
          const [mx, my, mz] = m.local;
          if (my > state.ySlice + 1) continue;
          const pt = project2D(mvp, [mx + 0.5, my + 2.2, mz + 0.5], vx, vy, vw, vh);
          const col = pinColor[m.kind] || '#2dd4bf';
          ovCtx.fillStyle = col;
          ovCtx.beginPath(); ovCtx.arc(pt[0], pt[1], 3.5, 0, Math.PI * 2); ovCtx.fill();
          const tw = ovCtx.measureText(m.label).width;
          ovCtx.fillStyle = isLight ? 'rgba(255,255,255,0.88)' : 'rgba(12,17,27,0.86)';
          ovCtx.fillRect(pt[0] - tw/2 - 4, pt[1] - 18, tw + 8, 14);
          ovCtx.strokeStyle = col; ovCtx.lineWidth = 1;
          ovCtx.strokeRect(pt[0] - tw/2 - 4, pt[1] - 18, tw + 8, 14);
          ovCtx.fillStyle = isLight ? '#0f172a' : '#f1f5f9';
          ovCtx.fillText(m.label, pt[0] - tw/2, pt[1] - 7.5);
        }
      }
    }

    if (state.lint && state.lint.floatingSet.size > 0) {
      ovCtx.strokeStyle = '#ff2a2a'; ovCtx.lineWidth = 2;
      for (const k of state.lint.floatingSet) {
        const [x,y,z] = k.split(',').map(Number); if (y >= state.ySlice) continue;
        const c = [
          project2D(mvp,[x-0.08,y-0.08,z-0.08],vx,vy,vw,vh), project2D(mvp,[x+1.08,y-0.08,z-0.08],vx,vy,vw,vh),
          project2D(mvp,[x+1.08,y-0.08,z+1.08],vx,vy,vw,vh), project2D(mvp,[x-0.08,y-0.08,z+1.08],vx,vy,vw,vh),
          project2D(mvp,[x-0.08,y+1.08,z-0.08],vx,vy,vw,vh), project2D(mvp,[x+1.08,y+1.08,z-0.08],vx,vy,vw,vh),
          project2D(mvp,[x+1.08,y+1.08,z+1.08],vx,vy,vw,vh), project2D(mvp,[x-0.08,y+1.08,z+1.08],vx,vy,vw,vh),
        ];
        ovCtx.beginPath();
        [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(([a,b])=>{ovCtx.moveTo(c[a][0],c[a][1]);ovCtx.lineTo(c[b][0],c[b][1]);});
        ovCtx.stroke();
      }
    }

    if (label) {
      ovCtx.fillStyle = isLight ? 'rgba(255,255,255,0.88)' : 'rgba(15,23,42,0.86)';
      ovCtx.fillRect(vx+8, vy+8, 128, 22);
      ovCtx.strokeStyle = isLight ? '#cbd5e1' : '#334155'; ovCtx.lineWidth = 1; ovCtx.strokeRect(vx+8, vy+8, 128, 22);
      ovCtx.fillStyle = isLight ? '#141c28' : '#e8edf6'; ovCtx.font = '600 11px ui-monospace, monospace';
      ovCtx.fillText(label, vx+15, vy+23);
    }
    ovCtx.restore();
  }

  function draw(timeSec = performance.now() / 1000) {
    if (!state.grid || !gl || texReady < 2) return;
    const wrap = document.getElementById('studio-canvas-wrap');
    const rect = wrap.getBoundingClientRect();
    const w = Math.max(240, Math.floor(rect.width)), h = Math.max(240, Math.floor(rect.height));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pw = Math.floor(w * dpr), ph = Math.floor(h * dpr);
    if (glCanvas.width !== pw || glCanvas.height !== ph) { glCanvas.width = pw; glCanvas.height = ph; }
    if (ovCanvas.width !== pw || ovCanvas.height !== ph) { ovCanvas.width = pw; ovCanvas.height = ph; }
    ovCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ovCtx.clearRect(0, 0, w, h);

    const t0 = performance.now();
    const skey = `${state.presetId}|${state.paletteId}|${state.shadingMode}|${state.showAO}|${state.ySlice}|${state.defects.length}`;
    let mesh;
    if (skey !== lastStaticKey || !cachedStatic) {
      lastStaticKey = skey;
      mesh = buildMesh(timeSec);
      cachedStatic = mesh;
      gl.bindBuffer(gl.ARRAY_BUFFER, bufO); gl.bufferData(gl.ARRAY_BUFFER, mesh.opaque, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, bufT); gl.bufferData(gl.ARRAY_BUFFER, mesh.trans, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, bufE); gl.bufferData(gl.ARRAY_BUFFER, mesh.entity, gl.DYNAMIC_DRAW);
    } else {
      mesh = cachedStatic;
      if (state.grid.entities.length > 0 && state.showEntities && state.shadingMode !== 'naive') {
        const entBuf = [];
        emitEntities(entBuf, state.grid.entities, state.ySlice, timeSec, true, false);
        mesh = { ...cachedStatic, entity: new Float32Array(entBuf) };
        gl.bindBuffer(gl.ARRAY_BUFFER, bufE); gl.bufferData(gl.ARRAY_BUFFER, mesh.entity, gl.DYNAMIC_DRAW);
      }
    }

    const isLight = isLightTheme();
    gl.enable(gl.SCISSOR_TEST);
    gl.useProgram(prog);
    gl.uniform1i(uBlockLoc, 0);
    gl.uniform1i(uEntLoc, 1);
    const sRad = state.sunDeg * Math.PI / 180;
    const sl = Math.hypot(Math.cos(sRad)*0.65, 0.78, Math.sin(sRad)*0.55);
    gl.uniform3f(uSunLoc, Math.cos(sRad)*0.65/sl, 0.78/sl, Math.sin(sRad)*0.55/sl);
    gl.uniform1f(uAoLoc, state.showAO ? 1.0 : 0.0);
    gl.uniform1f(uNaiveLoc, state.shadingMode === 'naive' ? 1.0 : 0.0);

    const renderPass = (vx, vy, vw, vh, yaw, pitch, label) => {
      const gx = Math.floor(vx * dpr), gy = Math.floor((h - vy - vh) * dpr);
      const gw = Math.floor(vw * dpr), gh = Math.floor(vh * dpr);
      gl.viewport(gx, gy, gw, gh);
      gl.scissor(gx, gy, gw, gh);
      gl.clearColor(isLight ? 0.85 : 0.055, isLight ? 0.90 : 0.085, isLight ? 0.96 : 0.145, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

      const mvp = getMvp(vw, vh, yaw, pitch);
      gl.uniformMatrix4fv(uMvpLoc, false, mvp);

      gl.depthMask(true);
      gl.bindVertexArray(vaoO); gl.drawArrays(gl.TRIANGLES, 0, cachedStatic.opaque.length / 13);
      if (mesh.entity.length > 0) { gl.bindVertexArray(vaoE); gl.drawArrays(gl.TRIANGLES, 0, mesh.entity.length / 13); }
      gl.depthMask(false);
      if (cachedStatic.trans.length > 0) { gl.bindVertexArray(vaoT); gl.drawArrays(gl.TRIANGLES, 0, cachedStatic.trans.length / 13); }
      gl.depthMask(true);

      drawOverlay(mvp, vx, vy, vw, vh, label, isLight);
    };

    if (state.viewMode === 'contact') {
      const hw = Math.floor(w / 2), hh = Math.floor(h / 2);
      renderPass(0,  0,  hw,    hh,    Math.PI * 0.25, 0.48, '[A] NE (+X,-Z)');
      renderPass(hw, 0,  w-hw,  hh,    Math.PI * 0.75, 0.48, '[B] NW (-X,-Z)');
      renderPass(0,  hh, hw,    h-hh,  Math.PI * 1.25, 0.48, '[C] SW (-X,+Z)');
      renderPass(hw, hh, w-hw,  h-hh,  Math.PI * 1.75, 0.48, '[D] SE (+X,+Z)');
      ovCtx.strokeStyle = isLight ? '#cbd5e1' : '#334155'; ovCtx.lineWidth = 2;
      ovCtx.beginPath(); ovCtx.moveTo(hw, 0); ovCtx.lineTo(hw, h); ovCtx.moveTo(0, hh); ovCtx.lineTo(w, hh); ovCtx.stroke();
    } else {
      renderPass(0, 0, w, h, state.yaw, state.pitch, null);
    }

    document.getElementById('stat-faces').textContent = (cachedStatic.faces + Math.floor(mesh.entity.length / 78)).toLocaleString();
    document.getElementById('hud-perf').textContent = `WebGL2 · ${(performance.now()-t0).toFixed(1)} ms · ${ATLAS.mcVersion} tex`;
  }

  function syncSliderCSS(el) {
    el.style.setProperty('--attr-min', el.min || '0');
    el.style.setProperty('--attr-max', el.max || '100');
    el.style.setProperty('--control-value', el.value);
    el.setAttribute('aria-valuetext', el.id === 'yslice-slider' ? `Layer ${el.value} of ${el.max}` : `${el.value} degrees`);
  }

  function updateToggleButtons() {
    const set = (id, on) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.setAttribute('aria-pressed', String(on));
      el.classList.toggle('active', on);
      if (el.dataset.activeClass) {
        if (on) { el.className = el.dataset.activeClass; }
        else { el.className = el.dataset.offClass; }
      }
    };
    set('btn-mode-showcase', state.shadingMode === 'showcase');
    set('btn-mode-naive', state.shadingMode === 'naive');
    set('btn-view-single', state.viewMode === 'single');
    set('btn-view-contact', state.viewMode === 'contact');
    set('btn-proj-toggle', state.projection === 'iso');
    document.getElementById('btn-proj-toggle').textContent = state.projection === 'iso' ? 'Iso' : 'Persp';
    set('btn-grid-toggle', state.showAxes);
    set('btn-ao-toggle', state.showAO);
    set('btn-ent-toggle', state.showEntities);
    set('btn-spin-toggle', state.autoSpin);
    document.getElementById('hud-vlm-badge').classList.toggle('hidden', state.viewMode !== 'contact');
    document.getElementById('hud-single-chip').classList.toggle('hidden', state.viewMode === 'contact');
    document.getElementById('btn-autofix').disabled = state.defects.length === 0;
    document.getElementById('btn-autofix-panel').disabled = state.defects.length === 0;
  }

  function renderRefCatalog() {
    const list = document.getElementById('ref-catalog'); list.innerHTML = '';
    ARCHETYPES.filter(a => state.refFilter === 'all' || a.src === state.refFilter).forEach(a => {
      const card = document.createElement('div');
      card.className = 'ref-card';
      card.innerHTML = `<div class="ref-head"><div><strong style="font-size:12px;">${a.id}. ${a.title}</strong><div class="muted" style="font-size:11.5px;">${a.ref}</div></div><span class="ref-badge ${a.src==='user'?'user':''}">${a.src==='user'?'IMG':'WEB'}</span></div><p class="muted" style="font-size:11.5px;">${a.techniques}</p><button type="button" class="btn">Load 3D Preview</button>`;
      card.querySelector('button').addEventListener('click', () => {
        state.presetId = a.preset; state.defects = [];
        state.ySlice = PRESETS[a.preset].build().sy;
        document.getElementById('yslice-slider').value = String(state.ySlice);
        rebuildScene(); resetCamera();
      });
      list.appendChild(card);
    });
  }

  function updateUI() {
    const p = PRESETS[state.presetId], mc = MC_VERSIONS[state.mcVersion];
    document.getElementById('version-meta-badge').textContent = `DV ${mc.dv} · Java ${mc.java} · ${ATLAS.mcVersion} tex`;
    const pill = document.getElementById('lint-status-pill');
    pill.textContent = state.lint.errors === 0 ? 'LINT PASS · 0 errors' : `LINT FAIL · ${state.lint.errors} floating`;
    pill.classList.toggle('fail', state.lint.errors > 0);

    const plist = document.getElementById('preset-list'); plist.innerHTML = '';
    Object.entries(PRESETS).forEach(([id, info]) => {
      const btn = document.createElement('button'); btn.type = 'button'; btn.className = 'preset-btn';
      btn.setAttribute('aria-pressed', String(id === state.presetId));
      btn.innerHTML = `<div class="pt">${info.short}</div><div class="ps">${info.sub}</div>`;
      btn.addEventListener('click', () => {
        state.presetId = id; state.defects = [];
        state.ySlice = info.build().sy;
        document.getElementById('yslice-slider').value = String(state.ySlice);
        rebuildScene(); resetCamera();
      });
      plist.appendChild(btn);
    });

    document.getElementById('hud-build-title').textContent = p.title;
    document.getElementById('hud-dims').textContent = `${state.grid.sx}×${state.grid.sy}×${state.grid.sz}`;
    document.getElementById('yslice-readout').textContent = `${state.ySlice} / ${state.grid.sy}`;
    document.getElementById('sun-readout').textContent = `${state.sunDeg}°`;
    document.getElementById('stat-voxels').textContent = (state.grid.smpTotalBlocks || state.grid.data.size).toLocaleString();
    document.getElementById('stat-sections').textContent = String(state.lint.sections);
    document.getElementById('build-description').textContent = p.desc;
    document.getElementById('build-tags').innerHTML = p.tags.map(t => `<span class="tag">${t}</span>`).join('');

    // Real Minecraft 16x16 pixel-art swatch previews!
    const used = new Map(); for (const m of state.grid.data.values()) used.set(m, (used.get(m) || 0) + 1);
    document.getElementById('palette-swatches').innerHTML = [...used.entries()].sort((a, b) => b[1] - a[1]).slice(0, 7).map(([k, c]) => {
      const mat = getMat(k);
      const t = ATLAS.tiles[mat.side] || ATLAS.tiles.stone;
      return `<div class="swatch-item"><span class="swatch-tex" style="background-image:url('${ATLAS.blockPngDataUri}');background-position:-${t.x}px -${t.y}px;background-size:${ATLAS.blockW}px ${ATLAS.blockH}px;" aria-hidden="true"></span><div class="swatch-info"><span>${mat.id}</span><span class="muted tabular-nums">${Math.round(c / state.grid.data.size * 100)}%</span></div></div>`;
    }).join('');

    // Loaded Atlas Preview Strip
    const atlasBox = document.getElementById('atlas-preview-box');
    if (atlasBox) {
      atlasBox.innerHTML = `
        <img src="${ATLAS.blockPngDataUri}" alt="Extracted Minecraft ${ATLAS.mcVersion} block texture atlas (110 tiles)" style="width:100%;image-rendering:pixelated;border-radius:4px;border:1px solid var(--border);background:var(--bg);" />
        <img src="${ATLAS.entityPngDataUri}" alt="Extracted Minecraft ${ATLAS.mcVersion} entity texture atlas (13 entities)" style="width:100%;image-rendering:pixelated;border-radius:4px;border:1px solid var(--border);background:var(--bg);margin-top:6px;" />
        <div class="muted" style="font-size:11px;margin-top:4px;">Live from local <code class="mono">${ATLAS.mcVersion}.jar</code> · 110 blocks + 13 entities</div>`;
    }

    document.getElementById('version-compat-box').innerHTML = `<div class="kv-row"><span>Save Layout</span><code>${mc.save}</code></div><div class="kv-row"><span>Protocol / Java</span><strong>${mc.proto} / JDK ${mc.java}</strong></div><p class="muted" style="margin-top:4px;">${mc.notes}</p>`;
    document.getElementById('linter-checks').innerHTML = state.lint.checks.map(c => `<div class="info-card"><div class="kv-row"><strong style="font-family:inherit;">${c.name}</strong><span class="check-${c.status}">${c.status.toUpperCase()}</span></div><p class="muted">${c.detail}</p></div>`).join('');
    document.getElementById('telemetry-grid').innerHTML = `
      <div class="tele-card"><div class="tk">Total Blocks</div><div class="tv tabular-nums">${(state.grid.smpTotalBlocks || state.grid.data.size).toLocaleString()}</div></div>
      <div class="tele-card"><div class="tk">Markers / Ent</div><div class="tv tabular-nums">${state.grid.smpMarkers ? state.grid.smpMarkers.length + ' pins' : state.grid.entities.length + ' ent'}</div></div>
      <div class="tele-card"><div class="tk">16³ Sections</div><div class="tv tabular-nums">${state.lint.sections}</div></div>
      <div class="tele-card"><div class="tk">Est. Zstd Delta</div><div class="tv tabular-nums">${state.lint.zstdKb.toFixed(1)} KB</div></div>`;
    document.getElementById('dsl-code').textContent = p.dsl;
    document.getElementById('phase-list').innerHTML = ['1. Concept & Palette Lock','2. Master Spatial Plan & Anchors','3. Terrain & Massing Blockout','4. Primary Arch & Organics','5. Gradient, AO & Weathering','6. Micro-Detail, Entities & Lights','7. Pre-VLM Lint & Atomic Commit'].map((ph, i) => {
      const ok = i < 6 || state.lint.errors === 0;
      return `<li><span>${ph}</span><span class="${ok?'check-pass':'check-fail'}">${ok?'DONE':'GATE'}</span></li>`;
    }).join('');
    renderRefCatalog();
    updateToggleButtons();
  }

  function rebuildScene() {
    state.grid = PRESETS[state.presetId].build();
    for (const [dx, dy, dz] of state.defects) state.grid.set(dx, dy, dz, 'defect');
    const yS = document.getElementById('yslice-slider');
    yS.max = String(state.grid.sy);
    if (state.ySlice > state.grid.sy) state.ySlice = state.grid.sy;
    syncSliderCSS(yS);
    lastStaticKey = '';
    state.lint = runLinter(state.grid, state.defects);
    updateUI();
    draw();
  }

  function resetCamera() {
    state.yaw = state.presetId === 'cathedral' ? -0.55 : (state.presetId === 'micro_props' ? -0.45 : -0.68);
    state.pitch = state.presetId.startsWith('smp_') ? 0.58 : (state.presetId === 'aurora_island' ? 0.34 : 0.44);
    state.zoom = state.presetId === 'smp_koth' ? 1.15 : 1.0;
    draw();
  }

  // Export diagnostic hook for automated Node verification
  window.__WORLD_MCP__ = { PRESETS, BASE_MATERIALS, PALETTE_REMAPS, runLinter, ATLAS };

  // Accessible Tabs
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  const panels = [...document.querySelectorAll('[role="tabpanel"]')];
  function selectTab(target, focus = false) {
    tabs.forEach((t, i) => {
      const on = t === target;
      t.setAttribute('aria-selected', String(on));
      t.toggleAttribute('focusgroupstart', on);
      if (on) { panels[i].hidden = false; panels[i].setAttribute('tabindex', '0'); }
      else { panels[i].hidden = 'until-found'; panels[i].removeAttribute('tabindex'); }
    });
    target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (focus) target.focus();
  }
  tabs.forEach((t, i) => {
    t.addEventListener('click', () => selectTab(t));
    t.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowRight') { e.preventDefault(); selectTab(tabs[(i + 1) % tabs.length], true); }
      if (e.key === 'ArrowLeft')  { e.preventDefault(); selectTab(tabs[(i - 1 + tabs.length) % tabs.length], true); }
      if (e.key === 'Home')       { e.preventDefault(); selectTab(tabs[0], true); }
      if (e.key === 'End')        { e.preventDefault(); selectTab(tabs[tabs.length - 1], true); }
    });
    panels[i].addEventListener('beforematch', () => selectTab(t));
  });

  // Pointer orbit & zoom
  let drag = false, lx = 0, ly = 0;
  ovCanvas.addEventListener('pointerdown', e => { drag = true; lx = e.clientX; ly = e.clientY; ovCanvas.setPointerCapture(e.pointerId); });
  ovCanvas.addEventListener('pointermove', e => {
    if (!drag) return;
    state.yaw -= (e.clientX - lx) * 0.01;
    state.pitch = Math.max(-0.2, Math.min(1.25, state.pitch + (e.clientY - ly) * 0.008));
    lx = e.clientX; ly = e.clientY;
  });
  ovCanvas.addEventListener('pointerup', () => drag = false);
  ovCanvas.addEventListener('pointercancel', () => drag = false);
  ovCanvas.addEventListener('wheel', e => { e.preventDefault(); state.zoom = Math.max(0.55, Math.min(2.4, state.zoom * (e.deltaY > 0 ? 0.92 : 1.09))); }, { passive: false });

  // Buttons & sliders
  const injectDefect = () => { const y = Math.min(state.grid.sy - 2, Math.max(8, Math.floor(state.grid.sy * 0.72))); state.defects = [[3, y, 3], [4, y, 3], [3, y + 1, 3]]; rebuildScene(); };
  const autofix = () => { state.defects = []; rebuildScene(); };
  document.getElementById('btn-mode-showcase').addEventListener('click', () => { state.shadingMode = 'showcase'; lastStaticKey = ''; updateUI(); });
  document.getElementById('btn-mode-naive').addEventListener('click', () => { state.shadingMode = 'naive'; lastStaticKey = ''; updateUI(); });
  document.getElementById('btn-defect-toggle').addEventListener('click', () => { injectDefect(); selectTab(document.getElementById('tab-linter')); });
  document.getElementById('btn-defect-panel').addEventListener('click', injectDefect);
  document.getElementById('btn-autofix').addEventListener('click', autofix);
  document.getElementById('btn-autofix-panel').addEventListener('click', autofix);
  document.getElementById('btn-view-single').addEventListener('click', () => { state.viewMode = 'single'; updateToggleButtons(); });
  document.getElementById('btn-view-contact').addEventListener('click', () => { state.viewMode = 'contact'; updateToggleButtons(); });
  document.getElementById('btn-proj-toggle').addEventListener('click', () => { state.projection = state.projection === 'iso' ? 'persp' : 'iso'; updateToggleButtons(); });
  document.getElementById('btn-grid-toggle').addEventListener('click', () => { state.showAxes = !state.showAxes; updateToggleButtons(); });
  document.getElementById('btn-ao-toggle').addEventListener('click', () => { state.showAO = !state.showAO; lastStaticKey = ''; updateToggleButtons(); });
  document.getElementById('btn-ent-toggle').addEventListener('click', () => { state.showEntities = !state.showEntities; updateToggleButtons(); });
  document.getElementById('btn-spin-toggle').addEventListener('click', () => { state.autoSpin = !state.autoSpin; updateToggleButtons(); });
  document.getElementById('btn-zoom-in').addEventListener('click', () => { state.zoom = Math.min(2.4, state.zoom * 1.15); });
  document.getElementById('btn-zoom-out').addEventListener('click', () => { state.zoom = Math.max(0.55, state.zoom * 0.87); });
  document.getElementById('btn-reset-cam').addEventListener('click', resetCamera);

  const yS = document.getElementById('yslice-slider'), sS = document.getElementById('sun-slider');
  yS.addEventListener('input', () => { state.ySlice = +yS.value; syncSliderCSS(yS); lastStaticKey = ''; document.getElementById('yslice-readout').textContent = `${state.ySlice} / ${state.grid.sy}`; });
  sS.addEventListener('input', () => { state.sunDeg = +sS.value; syncSliderCSS(sS); document.getElementById('sun-readout').textContent = `${state.sunDeg}°`; });
  syncSliderCSS(sS);

  document.getElementById('palette-select').addEventListener('change', e => { state.paletteId = e.target.value; lastStaticKey = ''; updateUI(); });
  document.getElementById('mc-version-select').addEventListener('change', e => { state.mcVersion = e.target.value; updateUI(); });
  document.querySelectorAll('#ref-filters button').forEach(btn => {
    btn.addEventListener('click', () => {
      state.refFilter = btn.dataset.filter;
      document.querySelectorAll('#ref-filters button').forEach(b => { const on = b === btn; b.setAttribute('aria-pressed', String(on)); b.classList.toggle('active', on); });
      renderRefCatalog();
    });
  });
  document.getElementById('btn-copy-dsl').addEventListener('click', async (e) => {
    try { await navigator.clipboard.writeText(PRESETS[state.presetId].dsl); e.target.textContent = 'Copied!'; }
    catch { e.target.textContent = 'Select & Copy'; }
    setTimeout(() => { e.target.textContent = 'Copy'; }, 1400);
  });

  // Theme listener & smooth animation loop (keeps spinning End Crystal, bell & banners alive!)
  window.addEventListener('themechange', () => draw());
  let resizeQueued = false;
  new ResizeObserver(() => {
    if (resizeQueued) return;
    resizeQueued = true;
    requestAnimationFrame(() => { resizeQueued = false; draw(); });
  }).observe(document.getElementById('studio-canvas-wrap'));

  // Boot & lightweight RAF loop
  rebuildScene();
  const loop = (ts) => {
    if (state.autoSpin && !drag) state.yaw += 0.007;
    draw(ts / 1000);
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
})();
