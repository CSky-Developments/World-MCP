"""Shared strict coordinate contract for the Complete Private SMP World (448x128x192).

Contains all 3 required builds cleanly separated in ONE organized world:
  1. Main SMP Spawn (West sector, X=32..156, Z=32..160, center=(96, 64, 96))
     - 37x37 platform, compact fountain centerpiece, 19x11 NPC colonnade (5 bays),
       17x17 sunken escape-proof AFK Pit.
  2. King of the Hill (KOTH) Arena (Center sector, 116x116, X=174..290, Z=38..154, center=(232, 64, 96))
     - 31x31 central hill (Y=64..70), 13x13 flat capture platform at Y=70,
       4 balanced 5-wide entry routes, fortified escape-proof boundary wall.
  3. Multipurpose PvP Arena (East sector, 72x72, X=332..404, Z=60..132, center=(368, 64, 96))
     - ONE shared arena supporting 1v1, 2v2, and FFA with 54x54 flat fighting floor,
       distinct marked spawn pads, colosseum colonnade & escape-proof boundary.

Vanilla block compatibility rule (BOTH MC 1.21.11 and 26.3):
  - Always use minecraft:sandstone_wall (NOT smooth_sandstone_wall)
  - Always use minecraft:iron_chain[axis=y] (NOT chain)
"""
from __future__ import annotations

from typing import Dict, Tuple

# ---------------------------------------------------------------------------
# World Dimensions & Flat Meadow Outside Borders
# ---------------------------------------------------------------------------
WORLD_NAME = "private_smp_complete"
WORLD_SIZE_X = 448   # 28 chunks (fits inside r.0.0.mca!)
WORLD_HEIGHT = 128
WORLD_SIZE_Z = 192   # 12 chunks (336 chunks total)
BASE_GROUND_Y = 64

FLAT_MEADOW_LAYERS = [
    ("minecraft:bedrock", 1),
    ("minecraft:stone", 124),
    ("minecraft:dirt", 3),
    ("minecraft:grass_block", 1),
]

# ---------------------------------------------------------------------------
# 1. MAIN SMP SPAWN (West sector: X=32..156, Z=32..160)
# ---------------------------------------------------------------------------
SPAWN_SECTOR_BBOX: Tuple[int, int, int, int, int, int] = (32, 54, 32, 156, 96, 160)

SPAWN_CX = 96
SPAWN_CZ = 96
SPAWN_FLOOR_Y = 65
SPAWN_RADIUS = 18          # ~37x37 platform (X=78..114, Z=78..114)
FOUNTAIN_RADIUS = 3.8

MAIN_SPAWN_POS: Tuple[int, int, int] = (96, 66, 108)
MAIN_SPAWN_YAW = 180.0     # Facing North straight past fountain into NPC colonnade

# NPC Area (~19x11: X=87..105, Z=65..75, terrace Y=66)
NPC_TERRACE_Y = 66
NPC_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (85, 58, 63, 107, 82, 78)
NPC_SLOTS: Tuple[Tuple[str, int, int, int, float, str], ...] = (
    # (name, x, standing_air_y, z, yaw facing south, role_prop)
    ("NPC_1", 88, 67, 68, 0.0, "anvil"),
    ("NPC_2", 92, 67, 68, 0.0, "lectern"),
    ("NPC_3", 96, 67, 68, 0.0, "barrel"),
    ("NPC_4", 100, 67, 68, 0.0, "crafting_table"),
    ("NPC_5", 104, 67, 68, 0.0, "cauldron"),
)

# AFK Pit (17x17 inner: X=54..70, Z=88..104; 19x19 outer rim: X=53..71, Z=87..105)
AFK_CX = 62
AFK_CZ = 96
AFK_INNER_HALF = 8         # 17x17 interior
AFK_OUTER_HALF = 9         # 19x19 outer rim
AFK_FLOOR_Y = 61
AFK_RIM_Y = 65
AFK_MARKER_POS: Tuple[int, int, int] = (66, 62, 96)
AFK_MARKER_YAW = 90.0      # Facing West toward glowing spring pool
AFK_ENTRANCE_POS: Tuple[int, int, int] = (77, 66, 96)
AFK_BOUNDS: Tuple[int, int, int, int, int, int] = (54, 62, 88, 70, 65, 104)
AFK_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (51, 56, 85, 79, 76, 107)

# ---------------------------------------------------------------------------
# 2. KING OF THE HILL (KOTH) ARENA (Center sector: 116x116, X=174..290, Z=38..154)
# ---------------------------------------------------------------------------
KOTH_CX = 232
KOTH_CZ = 96
KOTH_ARENA_RADIUS = 56.0
KOTH_HILL_RADIUS = 15.5    # 31x31 central hill base
KOTH_FLOOR_Y = 64
KOTH_HILL_TOP_Y = 70
KOTH_CAPTURE_HALF = 6      # 13x13 chamfered flat capture platform (X=226..238, Z=90..102)
KOTH_CAPTURE_CENTER: Tuple[int, int, int] = (232, 71, 96)
KOTH_CAPTURE_BOUNDS: Tuple[int, int, int, int, int, int] = (226, 71, 90, 238, 75, 102)
KOTH_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (174, 56, 38, 290, 86, 154)

KOTH_SPAWNS: Dict[str, Tuple[int, int, int, float]] = {
    "KOTH_Spawn_N": (232, 65, 46, 0.0),    # facing South toward hill
    "KOTH_Spawn_S": (232, 65, 146, 180.0), # facing North toward hill
    "KOTH_Spawn_E": (282, 65, 96, 90.0),   # facing West toward hill
    "KOTH_Spawn_W": (182, 65, 96, -90.0),  # facing East toward hill
}

# ---------------------------------------------------------------------------
# 3. MULTIPURPOSE PvP ARENA — 1v1 + 2v2 + FFA (East sector: 72x72, X=332..404, Z=60..132)
# ---------------------------------------------------------------------------
PVP_CX = 368
PVP_CZ = 96
PVP_ARENA_RADIUS = 36.0    # 72x72 full outer colosseum footprint
PVP_FIGHT_RADIUS = 27.0    # 54x54 flat open fighting platform
PVP_FLOOR_Y = 64
PVP_CENTER: Tuple[int, int, int] = (368, 65, 96)
PVP_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (330, 56, 58, 406, 84, 134)

PVP_1V1_SPAWNS: Dict[str, Tuple[int, int, int, float]] = {
    "PvP_1v1_A": (348, 65, 96, -90.0),  # West crimson pad facing East
    "PvP_1v1_B": (388, 65, 96, 90.0),   # East cobalt pad facing West
}

PVP_2V2_SPAWNS: Dict[str, Tuple[int, int, int, float]] = {
    "PvP_2v2_Red_1": (347, 65, 93, -90.0),
    "PvP_2v2_Red_2": (347, 65, 99, -90.0),
    "PvP_2v2_Blue_1": (389, 65, 93, 90.0),
    "PvP_2v2_Blue_2": (389, 65, 99, 90.0),
}

# 8 balanced FFA spawn pads rotated 22.5° off the E/W 1v1-2v2 axis (R~21, >=5.3 blocks clear of all 1v1/2v2 pads!)
PVP_FFA_SPAWNS: Dict[str, Tuple[int, int, int, float]] = {
    "PvP_FFA_1": (376, 65, 77, 22.5),     # NNE
    "PvP_FFA_2": (387, 65, 88, 67.5),     # ENE
    "PvP_FFA_3": (387, 65, 104, 112.5),   # ESE
    "PvP_FFA_4": (376, 65, 115, 157.5),   # SSE
    "PvP_FFA_5": (360, 65, 115, -157.5),  # SSW
    "PvP_FFA_6": (349, 65, 104, -112.5),  # WSW
    "PvP_FFA_7": (349, 65, 88, -67.5),    # WNW
    "PvP_FFA_8": (360, 65, 77, -22.5),    # NNW
}
