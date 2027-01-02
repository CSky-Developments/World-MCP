"""Shared strict coordinate contract for Suncrest Sanctuary Deluxe (v4, 192x192x144).

Showcase-grade sunlit private survival SMP spawn:
- Expanded 192x192 amphitheater valley with rocky waterfall cliffs & zero barren lawns.
- Circular sunlit sandstone/calcite/oak courtyard (R=19) with a tall sculpted Heritage
  Cherry-Blossom Sanctuary Tree (Y=67..86, clear slim trunk for unobstructed sightlines).
- Grand Twin-Eave Weathered/Oxidized Copper & Sandstone NPC Cloister (North crescent,
  5 raised unobstructed bays, central lantern cupola rising to Y=84).
- Circular sunken SW AFK Spring Grotto Amphitheater with visibly escape-proof 2-block
  smooth balustrade rim, 6 glowing wall niches, and mossy cliff waterfall lagoon.
- SE Scenic Cove Lake with East-ridge waterfall cliff, covered fishing gazebo pier,
  and floating oak rowboat.
- South Grand Arrival Avenue with Welcome Gateway Arch and rustic supply/flower wagon.
"""
from __future__ import annotations

from typing import Tuple

WORLD_NAME = "suncrest_sanctuary_deluxe"
WORLD_SIZE = 192
WORLD_HEIGHT = 144

# 1. Circular Sunlit Courtyard (R=22, 45x45, walkable floor top Y=66)
PLAZA_CX = 96
PLAZA_CZ = 96
PLAZA_Y = 66
PLAZA_RADIUS = 22
TREE_BASIN_RADIUS = 4.6
MAIN_SPAWN_POS: Tuple[int, int, int] = (96, 67, 113)
MAIN_SPAWN_YAW = 180.0  # Facing North straight past slim tree trunk into NPC Cloister cupola

# 2. Grand Twin-Eave Copper & Sandstone NPC Cloister (North crescent, walkway Y=67, dais Y=68)
NPC_WALKWAY_Y = 67
NPC_DAIS_Y = 68
NPC_FOUNDATION_Y = 60
NPC_SLOTS: Tuple[Tuple[str, int, int, int, float], ...] = (
    # (name, x, standing_air_y, z, facing_yaw toward courtyard center)
    ("NPC_1", 84, 69, 68, -28.0),
    ("NPC_2", 90, 69, 65, -14.0),
    ("NPC_3", 96, 69, 64, 0.0),
    ("NPC_4", 102, 69, 65, 14.0),
    ("NPC_5", 108, 69, 68, 28.0),
)
NPC_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (75, 58, 55, 117, 86, 79)

# 3. Circular Sunken SW AFK Spring Grotto Amphitheater (centered at (64, 102), inner R=8.0)
AFK_CX = 64
AFK_CZ = 102
AFK_INNER_RADIUS = 8.0
AFK_OUTER_RADIUS = 10.2
AFK_FLOOR_Y = 62
AFK_RIM_Y = 66
AFK_FOUNDATION_Y = 57
AFK_POND_RADIUS = 2.8
AFK_MARKER_POS: Tuple[int, int, int] = (69, 63, 100)
AFK_MARKER_YAW = 60.0  # Facing SW toward glowing lagoon & waterfall grotto
AFK_ENTRANCE_POS: Tuple[int, int, int] = (77, 67, 101)
AFK_BOUNDS: Tuple[int, int, int, int, int, int] = (57, 63, 95, 71, 67, 109)
AFK_ZONE_BBOX: Tuple[int, int, int, int, int, int] = (52, 57, 90, 80, 76, 115)

# 4. SE Scenic Cove Lake, East-Ridge Waterfall Cliff, Gazebo Pier & Rowboat
LAKE_CENTER: Tuple[float, float] = (140.0, 128.0)
LAKE_RX = 22.0
LAKE_RZ = 26.0
LAKE_WATER_Y = 62
WATERFALL_SRC: Tuple[int, int, int] = (161, 73, 115)  # East ridge tumbling into cove
PIER_X_START = 119
PIER_X_END = 133
PIER_Z_CENTER = 120
ROWBOAT_CENTER: Tuple[int, int, int] = (142, 62, 132)

# 5. South Grand Arrival Avenue, Gateway Arch & Supply/Flower Wagon
SOUTH_GATE_Z = 124
WAGON_BBOX: Tuple[int, int, int, int] = (103, 128, 109, 136)

# 6. Winding Grand Avenues (Catmull-Rom phantom endpoints)
SOUTH_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (96.0, 108.0),
    (96.0, 115.0),
    (96.0, 124.0),  # Straight level under Welcome Gateway Arch
    (96.0, 136.0),
    (94.5, 152.0),
    (97.0, 168.0),
    (96.0, 184.0),
    (96.0, 198.0),
)

EAST_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (108.0, 96.0),
    (115.0, 96.0),
    (124.0, 95.5),
    (138.0, 97.0),
    (154.0, 94.5),
    (170.0, 95.5),
    (184.0, 94.0),
    (198.0, 93.5),
)

# 7. Strict Exclusion Zones (outer trees/boulders skip these; foundation gardens hug outside!)
EXCL_PLAZA: Tuple[int, int, int, int] = (75, 75, 117, 117)
EXCL_NPC: Tuple[int, int, int, int] = (74, 54, 118, 80)
EXCL_AFK: Tuple[int, int, int, int] = (51, 89, 81, 116)
EXCL_LAKE: Tuple[int, int, int, int] = (115, 99, 168, 157)
EXCL_SOUTH_GATE: Tuple[int, int, int, int] = (88, 118, 104, 131)
EXCL_WAGON: Tuple[int, int, int, int] = (101, 126, 112, 138)
EXCL_SOUTH_SIGHTLINE: Tuple[int, int, int, int] = (90, 108, 102, 140)

STRICT_EXCLUSION_RECTS: Tuple[Tuple[int, int, int, int], ...] = (
    EXCL_PLAZA,
    EXCL_NPC,
    EXCL_AFK,
    EXCL_LAKE,
    EXCL_SOUTH_GATE,
    EXCL_WAGON,
    EXCL_SOUTH_SIGHTLINE,
)
