"""Shared strict coordinate contract for Private SMP Spawn v2 (160x160x128).

All 3 parallel builder modules MUST import coordinates & exclusion rectangles from here
so there are zero overlaps, zero floating seams, and exact alignment on every axis.
"""
from __future__ import annotations

from typing import Tuple

WORLD_NAME = "meadowcrest_smp_spawn_v2"
WORLD_SIZE = 160
WORLD_HEIGHT = 128

# Central Octagonal Courtyard Plaza (~39x39: X=61..99, Z=61..99, walkable floor top Y=64)
PLAZA_CX = 80
PLAZA_CZ = 80
PLAZA_Y = 64
PLAZA_HALF = 19
PLAZA_OCT = 29
MAIN_SPAWN_POS: Tuple[int, int, int] = (80, 65, 95)
MAIN_SPAWN_YAW = 180.0  # Facing North directly toward 2-tier fountain & NPC Hall

# Open-front Timber & Stone NPC Hall (X=70..90, Z=48..60, floor top Y=65)
NPC_X0, NPC_X1 = 70, 90
NPC_Z0, NPC_Z1 = 48, 60
NPC_FLOOR_Y = 65
NPC_FOUNDATION_Y = 60
NPC_RIDGE_Z = 54
NPC_RIDGE_Y = 76
NPC_XS: Tuple[int, ...] = (72, 76, 80, 84, 88)  # 5 bays spaced 4 blocks apart
NPC_PILLAR_XS: Tuple[int, ...] = (70, 74, 78, 82, 86, 90)  # 6 pillars BETWEEN bays -> 0 blocked sightlines!
NPC_Z = 53

# Recessed 15x15 AFK Sanctuary Pit — centered dead-on West plaza axis (Z=80)!
AFK_CX = 50
AFK_CZ = 80
AFK_X0, AFK_X1 = 42, 58   # Interior incl. walls -> walkable 15x15 is 43..57 x 73..87
AFK_Z0, AFK_Z1 = 72, 88
AFK_WALL_X0, AFK_WALL_X1 = 41, 59
AFK_WALL_Z0, AFK_WALL_Z1 = 71, 89
AFK_Y = 60                # Floor top Y=60 (players stand at Y=61)
AFK_FOUNDATION_Y = 56
AFK_MARKER_POS: Tuple[int, int, int] = (54, 61, 80)  # East inner landing facing West toward pool
AFK_MARKER_YAW = 90.0

# Gentle Shallow Pebble Brook curving cleanly along outer East/SE meadow (safely >= 25 blocks from AFK/Plaza)
BROOK_WATER_Y = 61
BROOK_CTRL: Tuple[Tuple[float, float], ...] = (
    (124.0, 12.0),
    (122.0, 26.0),
    (118.0, 44.0),
    (122.0, 62.0),
    (118.0, 80.0),  # East trail arched footbridge crosses here!
    (115.0, 98.0),
    (122.0, 118.0),
    (126.0, 138.0),
    (128.0, 152.0),
)

# Winding contour trails (with phantom Catmull-Rom endpoints snapping cleanly to plaza openings)
SOUTH_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (80.0, 93.0),
    (80.0, 99.0),
    (79.4, 108.0),
    (81.6, 120.0),
    (79.2, 134.0),
    (77.8, 146.0),
    (79.5, 159.0),
    (80.0, 165.0),
)

EAST_TRAIL_CTRL: Tuple[Tuple[float, float], ...] = (
    (93.0, 80.0),
    (99.0, 80.0),
    (107.0, 80.0),
    (118.0, 80.0),  # Straight level crossing across arched brook bridge
    (129.0, 80.0),
    (138.0, 81.8),
    (149.0, 79.8),
    (159.0, 78.5),
    (165.0, 78.0),
)

# Strict exclusion rectangles (inclusive x0, z0, x1, z1) for trees/boulders/bushes
EXCL_PLAZA: Tuple[int, int, int, int] = (60, 60, 100, 100)
EXCL_NPC: Tuple[int, int, int, int] = (68, 46, 92, 62)
EXCL_AFK: Tuple[int, int, int, int] = (40, 70, 63, 90)
EXCL_BRIDGE: Tuple[int, int, int, int] = (111, 75, 126, 85)
EXCL_SOUTH_SIGHTLINE: Tuple[int, int, int, int] = (73, 91, 87, 114)

STRICT_EXCLUSION_RECTS: Tuple[Tuple[int, int, int, int], ...] = (
    EXCL_PLAZA,
    EXCL_NPC,
    EXCL_AFK,
    EXCL_BRIDGE,
    EXCL_SOUTH_SIGHTLINE,
)
