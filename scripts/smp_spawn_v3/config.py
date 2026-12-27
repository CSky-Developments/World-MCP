"""Shared strict coordinate contract for Suncrest Grove — Private SMP Spawn v3 (160x160x128).

Completely redesigned ground-up asymmetric layout (ZERO shared geometry with v1/v2):
- Palette: sunlit smooth_sandstone, calcite, smooth_stone, stone_bricks, mossy_stone_bricks,
  oak_planks / birch_planks / stripped_oak_log, weathered_cut_copper & oxidized_cut_copper roofs.
- Circular sunlit courtyard (R=18) with living Heritage Sanctuary Tree centerpiece.
- Curved 5-bay copper & oak NPC Garden Cloister on the North crescent terrace (raised Y=68 podiums).
- Circular sunken SW AFK Spring Amphitheater nestled into the hillside with cascading spring waterfall.
- Tranquil SE meadow lake with oak timber fishing pier and lush rolling mossy hills.
"""
from __future__ import annotations

from typing import Tuple

WORLD_NAME = "suncrest_grove_smp_spawn_v3"
WORLD_SIZE = 160
WORLD_HEIGHT = 128

# 1. Circular Sunlit Courtyard (R=18, walkable floor top Y=66)
PLAZA_CX = 80
PLAZA_CZ = 80
PLAZA_Y = 66
PLAZA_RADIUS = 18
TREE_BASIN_RADIUS = 4.2
MAIN_SPAWN_POS: Tuple[int, int, int] = (80, 67, 94)
MAIN_SPAWN_YAW = 180.0  # Facing North toward Heritage Tree & curved NPC Cloister

# 2. Curved 5-Bay Copper & Oak NPC Garden Cloister (North crescent terrace, walkway Y=67, dais Y=68)
NPC_WALKWAY_Y = 67
NPC_DAIS_Y = 68
NPC_FOUNDATION_Y = 60
NPC_SLOTS: Tuple[Tuple[str, int, int, int, float], ...] = (
    # (name, x, standing_air_y, z, facing_yaw toward courtyard center)
    ("NPC_1", 68, 69, 54, -30.0),
    ("NPC_2", 74, 69, 51, -15.0),
    ("NPC_3", 80, 69, 50, 0.0),
    ("NPC_4", 86, 69, 51, 15.0),
    ("NPC_5", 92, 69, 54, 30.0),
)
NPC_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (62, 60, 44, 98, 79, 63)

# 3. Circular Sunken SW AFK Spring Amphitheater (centered at (50, 86), inner R=8.0, floor Y=62)
AFK_CX = 50
AFK_CZ = 86
AFK_INNER_RADIUS = 8.0
AFK_OUTER_RADIUS = 10.0
AFK_FLOOR_Y = 62
AFK_RIM_Y = 66
AFK_FOUNDATION_Y = 58
AFK_POND_RADIUS = 2.5
AFK_MARKER_POS: Tuple[int, int, int] = (55, 63, 84)
AFK_MARKER_YAW = 60.0  # Facing SW toward glowing spring pond
AFK_STAIR_BBOX: Tuple[int, int, int, int] = (57, 82, 65, 88)  # Sweeping SW stair corridor from plaza
AFK_BOUNDS: Tuple[int, int, int, int, int, int] = (43, 63, 79, 57, 67, 93)
AFK_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (39, 58, 75, 65, 74, 97)

# 4. SE Tranquil Meadow Lake & Oak Timber Fishing Pier
LAKE_CENTER: Tuple[float, float] = (122.0, 114.0)
LAKE_RX = 18.0
LAKE_RZ = 22.0
LAKE_WATER_Y = 62
PIER_Z = 106
PIER_X_START = 105
PIER_X_END = 117

# 5. Winding Contour Footpaths (Catmull-Rom phantom endpoints)
SOUTH_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (80.0, 92.0),
    (80.0, 98.0),
    (79.0, 108.0),
    (81.5, 122.0),
    (78.5, 136.0),
    (77.5, 148.0),
    (79.0, 159.0),
    (79.5, 165.0),
)

EAST_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (92.0, 80.0),
    (98.0, 80.0),
    (107.0, 79.5),
    (118.0, 81.5),
    (132.0, 79.5),
    (145.0, 80.5),
    (159.0, 79.0),
    (165.0, 78.5),
)

# 6. Strict Exclusion Zones (for outer trees/boulders — mid-ground shrubs hug outside walls separately!)
EXCL_PLAZA: Tuple[int, int, int, int] = (61, 61, 99, 99)
EXCL_NPC: Tuple[int, int, int, int] = (61, 43, 99, 64)
EXCL_AFK: Tuple[int, int, int, int] = (38, 74, 65, 98)
EXCL_LAKE: Tuple[int, int, int, int] = (102, 90, 142, 138)
EXCL_SOUTH_SIGHTLINE: Tuple[int, int, int, int] = (74, 92, 86, 114)

STRICT_EXCLUSION_RECTS: Tuple[Tuple[int, int, int, int], ...] = (
    EXCL_PLAZA,
    EXCL_NPC,
    EXCL_AFK,
    EXCL_LAKE,
    EXCL_SOUTH_SIGHTLINE,
)
