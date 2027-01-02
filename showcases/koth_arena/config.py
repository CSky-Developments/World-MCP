"""Shared strict coordinate contract for Highland Caldera Fortress KOTH Arena (192x192x144).

Standalone showcase-grade competitive KOTH world matching Suncrest Deluxe terrain & architectural quality:
  - 192x192 dramatic rocky Highland Caldera amphitheater (tapers smoothly to Y=64 flat meadow skirt)
  - 116x116 playable fortified arena (ARENA_INNER_R=55.0, fortified rampart R=55.5..59.5)
  - 31x31 commanding central citadel hill (R=15.5, Y=64..71)
  - 13x13 chamfered flat capture platform at Y=71 (X=90..102, Z=90..102)
  - 4 balanced 5-wide sprintable cardinal routes (N/S carved stone stairs, E/W highland battle ramps)
  - 4 matching grand cardinal spawn archways (KOTH_Spawn_N/S/E/W, primary spawn South facing North)
  - Twin mossy cliff waterfalls (NE & SW) feeding shallow 1-block-deep outer spring brooks
    crossed by 2 symmetrical 5-wide arched oak-and-stone bridges

Strict vanilla block compatibility (BOTH MC 1.21.11 and 26.3):
  - Always use minecraft:sandstone_wall / minecraft:stone_brick_wall (NOT smooth_sandstone_wall)
  - Always use minecraft:iron_chain[axis=y] (NOT chain)
"""
from __future__ import annotations

from typing import Dict, Tuple

WORLD_NAME = "highland_koth_arena"
WORLD_SIZE = 192
WORLD_HEIGHT = 144
BASE_GROUND_Y = 64

FLAT_MEADOW_LAYERS = [
    ("minecraft:bedrock", 1),
    ("minecraft:stone", 124),
    ("minecraft:dirt", 3),
    ("minecraft:grass_block", 1),
]

# Arena geometry
KOTH_CX = 96
KOTH_CZ = 96
ARENA_INNER_R = 55.0
WALL_INNER_R = 55.5
WALL_OUTER_R = 59.5
HILL_RADIUS = 15.5
KOTH_FLOOR_Y = 64
KOTH_HILL_TOP_Y = 71
KOTH_CAPTURE_HALF = 6  # 13x13 chamfered platform (X=90..102, Z=90..102)

KOTH_CAPTURE_CENTER: Tuple[int, int, int] = (96, 72, 96)
KOTH_CAPTURE_BOUNDS: Tuple[int, int, int, int, int, int] = (90, 72, 90, 102, 76, 102)
KOTH_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (34, 56, 34, 158, 92, 158)
CALDERA_BBOX: Tuple[int, int, int, int, int, int] = (0, 0, 0, 191, 143, 191)

# 4 Cardinal Event Spawn Gateways (R=51 inside arena, facing center)
KOTH_SPAWNS: Dict[str, Tuple[int, int, int, float]] = {
    "KOTH_Spawn_N": (96, 65, 45, 0.0),      # South-facing toward central hill
    "KOTH_Spawn_S": (96, 65, 147, 180.0),   # North-facing toward central hill (also primary world spawn!)
    "KOTH_Spawn_E": (147, 65, 96, 90.0),    # West-facing toward central hill
    "KOTH_Spawn_W": (45, 65, 96, -90.0),    # East-facing toward central hill
}

MAIN_SPAWN_POS: Tuple[int, int, int] = (96, 65, 147)
MAIN_SPAWN_YAW = 180.0

# Twin symmetric cliff waterfalls & outer spring brooks (NE & SW)
WATERFALL_NE_SRC: Tuple[int, int, int] = (146, 77, 48)
WATERFALL_SW_SRC: Tuple[int, int, int] = (46, 77, 144)
BROOK_WATER_Y = 64
BROOK_BED_Y = 63

# 4 Diagonal battlefield ruin centers (symmetric, open, zero roofs, max height 3)
RUIN_CENTERS: Tuple[Tuple[int, int], ...] = (
    (73, 73),    # NW quadrant (R~32.5)
    (119, 73),   # NE quadrant (R~32.5)
    (73, 119),   # SW quadrant (R~32.5)
    (119, 119),  # SE quadrant (R~32.5)
)
