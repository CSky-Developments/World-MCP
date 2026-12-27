"""
World-MCP Core Builder Engine & Bit-Exact Schematic Codecs
Supports:
  - numpy uint16 sparse-palette 3D voxel builder
  - Deterministic blockstate auto-solver (stairs shape, wall up/low/tall, fence NSEW)
  - Zero-dependency Java Big-Endian NBT encoder & decoder (GZip)
  - Sponge Schematic v3 (.schem — VarInt TAG_Byte_Array, YZX)
  - Litematica (.litematic — spanning bit-packed TAG_Long_Array, b >= 2, YZX)
  - Vanilla Structure (.nbt — sparse blocks, string Properties)
  - Round-trip export verifier (100% block count & palette integrity)
  - Multiplayer SMP & PvP balance linter
  - Surface-culled WebGL2 uint8 preview serializer
"""
from __future__ import annotations

import base64
import gzip
import io
import math
import os
import random
import struct
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

# =============================================================================
# 1. BLOCKSTATE PARSING & FORMATTING HELPERS
# =============================================================================
def parse_state(state: str) -> Tuple[str, Dict[str, str]]:
    if not state.startswith("minecraft:") and ":" not in state:
        state = "minecraft:" + state
    if "[" not in state:
        return state, {}
    name, rest = state.split("[", 1)
    props_str = rest.rstrip("]")
    props: Dict[str, str] = {}
    if props_str:
        for kv in props_str.split(","):
            k, v = kv.split("=", 1)
            props[k.strip()] = v.strip()
    return name, props


def format_state(name: str, props: Dict[str, str]) -> str:
    if not props:
        return name
    items = ",".join(f"{k}={props[k]}" for k in sorted(props.keys()))
    return f"{name}[{items}]"


def _ccw(d: str) -> str:
    return {"north": "west", "west": "south", "south": "east", "east": "north"}[d]


def _cw(d: str) -> str:
    return {"north": "east", "east": "south", "south": "west", "west": "north"}[d]


def _opp(d: str) -> str:
    return {"north": "south", "south": "north", "east": "west", "west": "east"}[d]


DIR_VEC = {
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
}

NON_FULL_FRAGMENTS = (
    "_stairs", "_slab", "_fence", "_wall", "_door", "_trapdoor",
    "_lantern", "_torch", "chain", "_bars", "glass_pane", "water",
    "lava", "poppy", "dandelion", "cornflower", "oxeye_daisy", "azure_bluet",
    "tall_grass", "short_grass", "fern", "sapling", "rail", "carpet",
    "button", "lever", "sign", "banner", "campfire", "air", "_leaves",
    "pink_petals", "wildflowers", "leaf_litter", "glass",
)

TRANSPARENT_FRAGMENTS = (
    "air", "water", "glass", "_leaves", "_fence", "_wall", "_bars",
    "_lantern", "_torch", "chain", "poppy", "dandelion", "cornflower",
    "oxeye_daisy", "azure_bluet", "short_grass", "rail", "carpet",
    "button", "lever", "sign", "trapdoor", "pink_petals", "campfire",
    "_stairs", "_slab",
)

LAG_ENTITIES_OR_REDSTONE = (
    "redstone_wire", "repeater", "comparator", "piston", "sticky_piston",
    "observer", "dispenser", "dropper", "hopper", "daylight_detector",
    "note_block", "jukebox", "tnt", "spawner", "command_block",
)

EMITTER_BLOCKS = {
    "minecraft:sea_lantern": 15,
    "minecraft:glowstone": 15,
    "minecraft:shroomlight": 15,
    "minecraft:lantern": 15,
    "minecraft:copper_lantern": 15,
    "minecraft:soul_lantern": 10,
    "minecraft:torch": 14,
    "minecraft:wall_torch": 14,
    "minecraft:copper_bulb": 15,
    "minecraft:end_rod": 14,
    "minecraft:lava": 15,
    "minecraft:campfire": 15,
    "minecraft:magma_block": 3,
    "minecraft:ochre_froglight": 15,
    "minecraft:pearlescent_froglight": 15,
    "minecraft:verdant_froglight": 15,
}


def is_full_solid_name(name: str) -> bool:
    if name == "minecraft:air":
        return False
    return not any(tok in name for tok in NON_FULL_FRAGMENTS)


def is_transparent_name(name: str) -> bool:
    return any(tok in name for tok in TRANSPARENT_FRAGMENTS)


# =============================================================================
# 2. WORLD BUILDER (numpy uint16 grid + string palette + primitives)
# =============================================================================
class WorldBuilder:
    def __init__(self, sx: int, sy: int, sz: int, name: str, world_origin: Tuple[int, int, int] = (0, 64, 0)):
        self.sx = int(sx)
        self.sy = int(sy)
        self.sz = int(sz)
        self.name = name
        self.world_origin = tuple(int(v) for v in world_origin)
        self.grid = np.zeros((self.sx, self.sy, self.sz), dtype=np.uint16)
        self.palette: List[str] = ["minecraft:air"]
        self._pal_map: Dict[str, int] = {"minecraft:air": 0}
        self.markers: List[Dict[str, Any]] = []
        self.metadata: Dict[str, Any] = {}

    def _pid(self, block: Optional[str]) -> int:
        if not block or block in ("air", "minecraft:air"):
            return 0
        if not block.startswith("minecraft:") and ":" not in block:
            block = "minecraft:" + block
        pid = self._pal_map.get(block)
        if pid is None:
            pid = len(self.palette)
            if pid >= 65535:
                raise ValueError("Palette overflow (>65535 blockstates)")
            self.palette.append(block)
            self._pal_map[block] = pid
        return pid

    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return 0 <= x < self.sx and 0 <= y < self.sy and 0 <= z < self.sz

    def set(self, x: int, y: int, z: int, block: Optional[str]) -> None:
        xi, yi, zi = int(x), int(y), int(z)
        if not self.in_bounds(xi, yi, zi):
            return
        self.grid[xi, yi, zi] = self._pid(block)

    def get(self, x: int, y: int, z: int) -> str:
        xi, yi, zi = int(x), int(y), int(z)
        if not self.in_bounds(xi, yi, zi):
            return "minecraft:air"
        return self.palette[int(self.grid[xi, yi, zi])]

    def fill(self, x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, block_or_fn: Any) -> None:
        ax, bx = max(0, min(int(x1), int(x2))), min(self.sx - 1, max(int(x1), int(x2)))
        ay, by = max(0, min(int(y1), int(y2))), min(self.sy - 1, max(int(y1), int(y2)))
        az, bz = max(0, min(int(z1), int(z2))), min(self.sz - 1, max(int(z1), int(z2)))
        if ax > bx or ay > by or az > bz:
            return
        if callable(block_or_fn):
            for x in range(ax, bx + 1):
                for y in range(ay, by + 1):
                    for z in range(az, bz + 1):
                        val = block_or_fn(x, y, z)
                        if val is not None:
                            self.grid[x, y, z] = self._pid(val)
        else:
            self.grid[ax:bx + 1, ay:by + 1, az:bz + 1] = self._pid(block_or_fn)

    def circle(self, cx: float, y: int, cz: float, r: float, block_or_fn: Any) -> None:
        r2 = r * r
        ax, bx = max(0, int(math.floor(cx - r))), min(self.sx - 1, int(math.ceil(cx + r)))
        az, bz = max(0, int(math.floor(cz - r))), min(self.sz - 1, int(math.ceil(cz + r)))
        yi = int(y)
        if not (0 <= yi < self.sy):
            return
        for x in range(ax, bx + 1):
            for z in range(az, bz + 1):
                if (x - cx) ** 2 + (z - cz) ** 2 <= r2:
                    val = block_or_fn(x, yi, z) if callable(block_or_fn) else block_or_fn
                    if val is not None:
                        self.grid[x, yi, z] = self._pid(val)

    def ring(self, cx: float, y: int, cz: float, r_in: float, r_out: float, block_or_fn: Any) -> None:
        ri2, ro2 = r_in * r_in, r_out * r_out
        ax, bx = max(0, int(math.floor(cx - r_out))), min(self.sx - 1, int(math.ceil(cx + r_out)))
        az, bz = max(0, int(math.floor(cz - r_out))), min(self.sz - 1, int(math.ceil(cz + r_out)))
        yi = int(y)
        if not (0 <= yi < self.sy):
            return
        for x in range(ax, bx + 1):
            for z in range(az, bz + 1):
                d2 = (x - cx) ** 2 + (z - cz) ** 2
                if ri2 <= d2 <= ro2:
                    val = block_or_fn(x, yi, z) if callable(block_or_fn) else block_or_fn
                    if val is not None:
                        self.grid[x, yi, z] = self._pid(val)

    def cylinder(self, cx: float, y1: int, y2: int, cz: float, r: float, block_or_fn: Any, hollow: bool = False) -> None:
        ay, by = max(0, min(int(y1), int(y2))), min(self.sy - 1, max(int(y1), int(y2)))
        for y in range(ay, by + 1):
            if hollow:
                self.ring(cx, y, cz, max(0.0, r - 1.15), r, block_or_fn)
            else:
                self.circle(cx, y, cz, r, block_or_fn)

    def ellipsoid(self, cx: float, cy: float, cz: float, rx: float, ry: float, rz: float, block_or_fn: Any) -> None:
        ax, bx = max(0, int(math.floor(cx - rx))), min(self.sx - 1, int(math.ceil(cx + rx)))
        ay, by = max(0, int(math.floor(cy - ry))), min(self.sy - 1, int(math.ceil(cy + ry)))
        az, bz = max(0, int(math.floor(cz - rz))), min(self.sz - 1, int(math.ceil(cz + rz)))
        for x in range(ax, bx + 1):
            for y in range(ay, by + 1):
                for z in range(az, bz + 1):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 + ((z - cz) / rz) ** 2 <= 1.0:
                        val = block_or_fn(x, y, z) if callable(block_or_fn) else block_or_fn
                        if val is not None:
                            self.grid[x, y, z] = self._pid(val)

    def stairs_run(
        self,
        x_start: int,
        y_start: int,
        z_start: int,
        dx: int,
        dz: int,
        steps: int,
        width: int,
        stair_block: str = "minecraft:stone_brick_stairs",
        fill_block: str = "minecraft:stone_bricks",
        base_y: int = 0,
    ) -> None:
        """Place ascending stairs facing the climb direction (dx, dz) with solid support underneath."""
        if dx == 1 and dz == 0:
            facing = "east"
        elif dx == -1 and dz == 0:
            facing = "west"
        elif dx == 0 and dz == 1:
            facing = "south"
        elif dx == 0 and dz == -1:
            facing = "north"
        else:
            raise ValueError("stairs_run requires cardinal (dx, dz)")
        px, pz = -dz, dx
        half_w = width // 2
        st = f"{stair_block}[facing={facing},half=bottom,shape=straight,waterlogged=false]"
        for s in range(steps):
            y = y_start + s
            cx = x_start + dx * s
            cz = z_start + dz * s
            for w in range(-half_w, half_w + (1 if width % 2 == 1 else 0)):
                bx, bz = cx + px * w, cz + pz * w
                self.set(bx, y, bz, st)
                for fy in range(base_y, y):
                    if self.get(bx, fy, bz) == "minecraft:air":
                        self.set(bx, fy, bz, fill_block)

    def place_lantern(self, x: int, y: int, z: int, hanging: bool = False, copper: bool = False) -> None:
        b = "minecraft:copper_lantern" if copper else "minecraft:lantern"
        self.set(x, y, z, f"{b}[hanging={'true' if hanging else 'false'},waterlogged=false]")

    def place_boulder(self, cx: float, y: int, cz: float, rx: float, ry: float, rz: float, seed: int = 0) -> None:
        rng = random.Random(seed)
        mats = ["minecraft:stone", "minecraft:andesite", "minecraft:cobblestone", "minecraft:tuff", "minecraft:mossy_cobblestone"]
        for x in range(max(0, int(cx - rx - 1)), min(self.sx, int(cx + rx + 2))):
            for z in range(max(0, int(cz - rz - 1)), min(self.sz, int(cz + rz + 2))):
                for by in range(max(0, y - 1), min(self.sy, int(y + ry + 1))):
                    d = ((x - cx) / rx) ** 2 + ((by - y) / ry) ** 2 + ((z - cz) / rz) ** 2
                    if d <= 1.0 - rng.uniform(0.0, 0.22):
                        if by == y and d < 0.7:
                            m = "minecraft:tuff"
                        else:
                            m = rng.choice(mats)
                        self.set(x, by, z, m)

    def place_tree(self, x: int, y: int, z: int, style: str = "oak", seed: int = 0, height: Optional[int] = None) -> None:
        """Clean, lag-free, 6-connected SMP tree using *_wood on curves & natural leaf clusters."""
        rng = random.Random(seed)
        if style == "spruce":
            h = height or rng.randint(7, 9)
            for ty in range(y, y + h):
                self.set(x, ty, z, "minecraft:spruce_log[axis=y]")
            for ly in range(y + 2, y + h + 1):
                rad = max(0, int(round((y + h - ly) * 0.42)))
                if ly == y + h:
                    self.set(x, ly, z, "minecraft:spruce_leaves[persistent=true]")
                    continue
                for dx in range(-rad, rad + 1):
                    for dz in range(-rad, rad + 1):
                        if abs(dx) + abs(dz) <= rad + (1 if rad >= 2 and (ly % 2 == 0) else 0):
                            if not (dx == 0 and dz == 0 and ly < y + h):
                                self.set(x + dx, ly, z + dz, "minecraft:spruce_leaves[persistent=true]")
            self.set(x, y + h, z, "minecraft:spruce_leaves[persistent=true]")
            return

        log = "minecraft:birch_log[axis=y]" if style == "birch" else "minecraft:oak_log[axis=y]"
        wood = "minecraft:birch_wood[axis=y]" if style == "birch" else "minecraft:oak_wood[axis=y]"
        leaf = "minecraft:birch_leaves[persistent=true]" if style == "birch" else "minecraft:oak_leaves[persistent=true]"
        h = height or rng.randint(5, 7)
        for ty in range(y, y + h):
            self.set(x, ty, z, log if ty < y + h - 1 else wood)
        cy = y + h - 1
        # Core canopy strictly 6-connected around trunk top
        for dy in (-1, 0, 1, 2):
            rx = 2.4 if dy <= 0 else (1.9 if dy == 1 else 1.2)
            for dx in range(-3, 4):
                for dz in range(-3, 4):
                    d = math.hypot(dx, dz)
                    if d <= rx:
                        if abs(dx) >= 2 and abs(dz) >= 2 and dy == 1:
                            continue
                        if dy == 2 and abs(dx) + abs(dz) > 1:
                            continue
                        if self.get(x + dx, cy + dy, z + dz) == "minecraft:air":
                            # Gentle organic trim only on outermost non-axial corners
                            if d > rx - 0.35 and (abs(dx) + abs(dz) >= 3) and rng.random() < 0.25:
                                continue
                            self.set(x + dx, cy + dy, z + dz, leaf)

    def add_marker(self, kind: str, label: str, local_pos: Tuple[int, int, int], extra: Optional[Dict[str, Any]] = None) -> None:
        ox, oy, oz = self.world_origin
        lx, ly, lz = int(local_pos[0]), int(local_pos[1]), int(local_pos[2])
        rec: Dict[str, Any] = {
            "kind": kind,
            "label": label,
            "local": [lx, ly, lz],
            "world": [ox + lx, oy + ly, oz + lz],
        }
        if extra:
            rec.update(extra)
            if "local_max" in extra:
                mx, my, mz = extra["local_max"]
                rec["world_max"] = [ox + mx, oy + my, oz + mz]
        self.markers.append(rec)

    def non_air_count(self) -> int:
        return int(np.count_nonzero(self.grid))

    # -------------------------------------------------------------------------
    # Deterministic Blockstate Auto-Solver (Vanilla Rules)
    # -------------------------------------------------------------------------
    def solve_blockstates(self) -> Dict[str, int]:
        stats = {"stairs_solved": 0, "walls_solved": 0, "fences_solved": 0}
        # Snapshot names/props for deterministic simultaneous evaluation
        updates: List[Tuple[int, int, int, str]] = []
        nz_coords = np.argwhere(self.grid > 0)
        for x, y, z in nz_coords:
            xi, yi, zi = int(x), int(y), int(z)
            s = self.palette[int(self.grid[xi, yi, zi])]
            name, props = parse_state(s)
            if name.endswith("_stairs") and "facing" in props:
                d = props["facing"]
                half = props.get("half", "bottom")
                shape = "straight"
                vx, _, vz = DIR_VEC[d]
                fn, fp = parse_state(self.get(xi + vx, yi, zi + vz))
                if fn.endswith("_stairs") and fp.get("half", "bottom") == half and fp.get("facing") not in (d, _opp(d)):
                    shape = "outer_left" if fp.get("facing") == _ccw(d) else "outer_right"
                else:
                    bx, _, bz = DIR_VEC[_opp(d)]
                    bn, bp = parse_state(self.get(xi + bx, yi, zi + bz))
                    if bn.endswith("_stairs") and bp.get("half", "bottom") == half and bp.get("facing") not in (d, _opp(d)):
                        shape = "inner_left" if bp.get("facing") == _ccw(d) else "inner_right"
                if props.get("shape") != shape:
                    props["shape"] = shape
                    updates.append((xi, yi, zi, format_state(name, props)))
                    stats["stairs_solved"] += 1
            elif name.endswith("_wall"):
                above_name, _ = parse_state(self.get(xi, yi + 1, zi))
                above_solid = is_full_solid_name(above_name) or above_name.endswith("_wall")
                conns: Dict[str, str] = {}
                for d, (dx, _, dz) in DIR_VEC.items():
                    nn, _ = parse_state(self.get(xi + dx, yi, zi + dz))
                    connects = is_full_solid_name(nn) or nn.endswith("_wall") or nn.endswith("_fence_gate") or nn.endswith("iron_bars")
                    conns[d] = ("tall" if above_solid else "low") if connects else "none"
                straight_ns = conns["north"] != "none" and conns["south"] != "none" and conns["east"] == "none" and conns["west"] == "none"
                straight_ew = conns["east"] != "none" and conns["west"] != "none" and conns["north"] == "none" and conns["south"] == "none"
                up = above_name != "minecraft:air" or not (straight_ns or straight_ew)
                props.update({"up": "true" if up else "false", **conns, "waterlogged": props.get("waterlogged", "false")})
                updates.append((xi, yi, zi, format_state(name, props)))
                stats["walls_solved"] += 1
            elif name.endswith("_fence"):
                is_nb = "nether_brick" in name
                conns_b: Dict[str, str] = {}
                for d, (dx, _, dz) in DIR_VEC.items():
                    nn, _ = parse_state(self.get(xi + dx, yi, zi + dz))
                    same_fence = nn.endswith("_fence") and (("nether_brick" in nn) == is_nb)
                    connects = is_full_solid_name(nn) or same_fence or nn.endswith("_fence_gate")
                    conns_b[d] = "true" if connects else "false"
                props.update({**conns_b, "waterlogged": props.get("waterlogged", "false")})
                updates.append((xi, yi, zi, format_state(name, props)))
                stats["fences_solved"] += 1

        for xi, yi, zi, new_s in updates:
            self.set(xi, yi, zi, new_s)
        return stats

    # -------------------------------------------------------------------------
    # Multiplayer SMP & PvP Balance Linter
    # -------------------------------------------------------------------------
    def lint_smp_build(
        self,
        require_sealed_perimeter: bool = False,
        min_wall_height: int = 8,
        perimeter_margin: int = 2,
        max_outer_y: Optional[int] = None,
        center_pos: Optional[Tuple[int, int]] = None,
        inner_radius: float = 16.0,
        symmetric_spawn_kinds: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        total = self.non_air_count()
        # 1. 6-Connected BFS floating-block check from lowest solid layer
        ys = np.argwhere(self.grid > 0)
        min_y = int(ys[:, 1].min()) if len(ys) else 0
        visited = np.zeros_like(self.grid, dtype=bool)
        q: deque[Tuple[int, int, int]] = deque()
        ground_pts = np.argwhere(self.grid[:, min_y, :] > 0)
        for x, z in ground_pts:
            visited[x, min_y, z] = True
            q.append((int(x), min_y, int(z)))
        sx, sy, sz = self.sx, self.sy, self.sz
        g = self.grid
        while q:
            cx, cy, cz = q.popleft()
            if cx > 0 and not visited[cx-1, cy, cz] and g[cx-1, cy, cz]: visited[cx-1, cy, cz] = True; q.append((cx-1, cy, cz))
            if cx+1 < sx and not visited[cx+1, cy, cz] and g[cx+1, cy, cz]: visited[cx+1, cy, cz] = True; q.append((cx+1, cy, cz))
            if cy > 0 and not visited[cx, cy-1, cz] and g[cx, cy-1, cz]: visited[cx, cy-1, cz] = True; q.append((cx, cy-1, cz))
            if cy+1 < sy and not visited[cx, cy+1, cz] and g[cx, cy+1, cz]: visited[cx, cy+1, cz] = True; q.append((cx, cy+1, cz))
            if cz > 0 and not visited[cx, cy, cz-1] and g[cx, cy, cz-1]: visited[cx, cy, cz-1] = True; q.append((cx, cy, cz-1))
            if cz+1 < sz and not visited[cx, cy, cz+1] and g[cx, cy, cz+1]: visited[cx, cy, cz+1] = True; q.append((cx, cy, cz+1))

        floating = int(np.count_nonzero((g > 0) & (~visited)))
        floating_sample = [[int(p[0]), int(p[1]), int(p[2])] for p in np.argwhere((g > 0) & (~visited))[:10]]

        # 2. Lag / Redstone / Entity check
        bad_blocks = []
        emitters = 0
        for pid, state in enumerate(self.palette):
            if pid == 0:
                continue
            name, _ = parse_state(state)
            if any(tok in name for tok in LAG_ENTITIES_OR_REDSTONE):
                cnt = int(np.count_nonzero(g == pid))
                if cnt > 0:
                    bad_blocks.append({"block": state, "count": cnt})
            if name in EMITTER_BLOCKS:
                emitters += int(np.count_nonzero(g == pid))

        # 3. Sealed perimeter check (for KOTH & PvP Arena)
        perimeter_gaps = 0
        if require_sealed_perimeter:
            # Check outer bounding ring [margin .. S-1-margin] using solid height >= min_wall_height
            for x in range(sx):
                for z in (perimeter_margin, sz - 1 - perimeter_margin):
                    if perimeter_margin <= x <= sx - 1 - perimeter_margin:
                        col = g[x, :, z]
                        top = int(np.max(np.where(col > 0)[0])) if np.any(col > 0) else -1
                        if top < min_wall_height:
                            perimeter_gaps += 1
            for z in range(sz):
                for x in (perimeter_margin, sx - 1 - perimeter_margin):
                    if perimeter_margin <= z <= sz - 1 - perimeter_margin:
                        col = g[x, :, z]
                        top = int(np.max(np.where(col > 0)[0])) if np.any(col > 0) else -1
                        if top < min_wall_height:
                            perimeter_gaps += 1

        # 4. KOTH Outer-terrain high-ground check
        high_ground_violations = 0
        if max_outer_y is not None and center_pos is not None:
            cx0, cz0 = center_pos
            r_in2 = inner_radius ** 2
            r_wall2 = (min(sx, sz) * 0.5 - 7.5) ** 2
            for x in range(sx):
                for z in range(sz):
                    d2 = (x - cx0) ** 2 + (z - cz0) ** 2
                    if r_in2 < d2 < r_wall2:
                        col = g[x, :, z]
                        ys_nz = np.where(col > 0)[0]
                        if len(ys_nz):
                            # Ignore tree leaves/logs above max_outer_y
                            for y_cand in reversed(ys_nz):
                                bn, _ = parse_state(self.palette[int(col[y_cand])])
                                if "leaves" in bn or "log" in bn or "wood" in bn or "lantern" in bn or "wall" in bn or "fence" in bn:
                                    continue
                                if int(y_cand) > max_outer_y:
                                    high_ground_violations += 1
                                break

        # 5. Spawn symmetry check
        symmetry_ok = True
        symmetry_details: Dict[str, Any] = {}
        if symmetric_spawn_kinds and center_pos is not None:
            cx0, cz0 = center_pos
            for kind in symmetric_spawn_kinds:
                dists = [round(math.hypot(m["local"][0] - cx0, m["local"][2] - cz0), 2) for m in self.markers if m["kind"] == kind]
                if dists:
                    spread = max(dists) - min(dists)
                    symmetry_details[kind] = {"count": len(dists), "distances": dists, "spread": round(spread, 2)}
                    if spread > 1.5:
                        symmetry_ok = False

        # Palette entropy
        vals, counts = np.unique(g[g > 0], return_counts=True)
        probs = counts / counts.sum() if total else np.array([1.0])
        entropy = float(-(probs * np.log2(probs)).sum())

        passed = (
            floating == 0
            and len(bad_blocks) == 0
            and perimeter_gaps == 0
            and high_ground_violations == 0
            and symmetry_ok
            and emitters > 0
        )
        return {
            "name": self.name,
            "dimensions": [sx, sy, sz],
            "non_air_blocks": total,
            "unique_blockstates": len(self.palette) - 1,
            "palette_entropy_bits": round(entropy, 2),
            "floating_blocks": floating,
            "floating_sample": floating_sample,
            "lag_or_redstone_blocks": bad_blocks,
            "light_emitters": emitters,
            "perimeter_gaps": perimeter_gaps,
            "high_ground_violations": high_ground_violations,
            "symmetry_ok": symmetry_ok,
            "symmetry_details": symmetry_details,
            "markers_count": len(self.markers),
            "passed": passed,
        }

    # -------------------------------------------------------------------------
    # Schematic Exporters (Sponge v3 .schem, Litematica .litematic, Vanilla .nbt)
    # -------------------------------------------------------------------------
    def _encode_varint_stream(self, indices: np.ndarray) -> bytes:
        out = bytearray()
        for val in indices.tolist():
            v = int(val)
            while True:
                b = v & 0x7F
                v >>= 7
                if v:
                    out.append(b | 0x80)
                else:
                    out.append(b)
                    break
        return bytes(out)

    def export_sponge_v3(self, path: str, data_version: int = 5023) -> str:
        """Sponge Schematic Specification v3 (.schem): VarInt TAG_Byte_Array in YZX order."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # YZX order: index = x + z*W + y*W*L  -> transpose (sx,sy,sz) to (sy,sz,sx) and ravel
        yzx = np.transpose(self.grid, (1, 2, 0)).ravel()
        block_data = self._encode_varint_stream(yzx)
        palette_compound = {state: (TAG_INT, idx) for idx, state in enumerate(self.palette)}
        root = {
            "Schematic": (TAG_COMPOUND, {
                "Version": (TAG_INT, 3),
                "DataVersion": (TAG_INT, data_version),
                "Metadata": (TAG_COMPOUND, {
                    "Name": (TAG_STRING, self.name),
                    "Author": (TAG_STRING, "World-MCP"),
                    "Date": (TAG_LONG, int(time.time() * 1000)),
                }),
                "Width": (TAG_SHORT, self.sx),
                "Height": (TAG_SHORT, self.sy),
                "Length": (TAG_SHORT, self.sz),
                "Offset": (TAG_INT_ARRAY, list(self.world_origin)),
                "Blocks": (TAG_COMPOUND, {
                    "Palette": (TAG_COMPOUND, palette_compound),
                    "Data": (TAG_BYTE_ARRAY, block_data),
                    "BlockEntities": (TAG_LIST, (TAG_COMPOUND, [])),
                }),
                "Entities": (TAG_LIST, (TAG_COMPOUND, [])),
            })
        }
        write_nbt_gzip(path, "", root)
        return path

    def export_litematic(self, path: str, data_version: int = 5023) -> str:
        """Litematica (.litematic): spanning bit-packed TAG_Long_Array (b = max(2, ceil(log2(|pal|)))), YZX."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pal_size = len(self.palette)
        bits = max(2, math.ceil(math.log2(max(2, pal_size))))
        yzx = np.transpose(self.grid, (1, 2, 0)).ravel()
        n = len(yzx)
        total_bits = n * bits
        num_longs = (total_bits + 63) // 64
        longs = [0] * num_longs
        mask_64 = (1 << 64) - 1
        for i, val in enumerate(yzx.tolist()):
            if val == 0:
                continue
            bit_off = i * bits
            li = bit_off >> 6
            lb = bit_off & 63
            longs[li] |= (val << lb) & mask_64
            if lb + bits > 64:
                longs[li + 1] |= val >> (64 - lb)
        # Convert unsigned 64-bit longs to signed int64 for Java NBT
        signed_longs = [v - (1 << 64) if v >= (1 << 63) else v for v in longs]

        pal_list = []
        for s in self.palette:
            nm, pr = parse_state(s)
            entry = {"Name": (TAG_STRING, nm)}
            if pr:
                entry["Properties"] = (TAG_COMPOUND, {k: (TAG_STRING, v) for k, v in pr.items()})
            pal_list.append(entry)

        now_ms = int(time.time() * 1000)
        root = {
            "MinecraftDataVersion": (TAG_INT, data_version),
            "Version": (TAG_INT, 6),
            "Metadata": (TAG_COMPOUND, {
                "Author": (TAG_STRING, "World-MCP"),
                "Description": (TAG_STRING, f"Generated by World-MCP ({self.name})"),
                "Name": (TAG_STRING, self.name),
                "RegionCount": (TAG_INT, 1),
                "TimeCreated": (TAG_LONG, now_ms),
                "TimeModified": (TAG_LONG, now_ms),
                "TotalBlocks": (TAG_INT, self.non_air_count()),
                "TotalVolume": (TAG_INT, self.sx * self.sy * self.sz),
                "EnclosingSize": (TAG_COMPOUND, {
                    "x": (TAG_INT, self.sx),
                    "y": (TAG_INT, self.sy),
                    "z": (TAG_INT, self.sz),
                }),
            }),
            "Regions": (TAG_COMPOUND, {
                self.name: (TAG_COMPOUND, {
                    "Position": (TAG_COMPOUND, {"x": (TAG_INT, 0), "y": (TAG_INT, 0), "z": (TAG_INT, 0)}),
                    "Size": (TAG_COMPOUND, {"x": (TAG_INT, self.sx), "y": (TAG_INT, self.sy), "z": (TAG_INT, self.sz)}),
                    "BlockStatePalette": (TAG_LIST, (TAG_COMPOUND, pal_list)),
                    "BlockStates": (TAG_LONG_ARRAY, signed_longs),
                    "Entities": (TAG_LIST, (TAG_COMPOUND, [])),
                    "TileEntities": (TAG_LIST, (TAG_COMPOUND, [])),
                    "PendingBlockTicks": (TAG_LIST, (TAG_COMPOUND, [])),
                    "PendingFluidTicks": (TAG_LIST, (TAG_COMPOUND, [])),
                })
            }),
        }
        write_nbt_gzip(path, "", root)
        return path

    def export_vanilla_nbt(self, path: str, data_version: int = 5023) -> str:
        """Vanilla Structure (.nbt): sparse blocks, string Properties."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pal_list = []
        for s in self.palette:
            nm, pr = parse_state(s)
            entry = {"Name": (TAG_STRING, nm)}
            if pr:
                entry["Properties"] = (TAG_COMPOUND, {k: (TAG_STRING, v) for k, v in pr.items()})
            pal_list.append(entry)
        blocks_list = []
        nz = np.argwhere(self.grid > 0)
        for x, y, z in nz:
            blocks_list.append({
                "pos": (TAG_LIST, (TAG_INT, [int(x), int(y), int(z)])),
                "state": (TAG_INT, int(self.grid[x, y, z])),
            })
        root = {
            "DataVersion": (TAG_INT, data_version),
            "size": (TAG_LIST, (TAG_INT, [self.sx, self.sy, self.sz])),
            "palette": (TAG_LIST, (TAG_COMPOUND, pal_list)),
            "blocks": (TAG_LIST, (TAG_COMPOUND, blocks_list)),
            "entities": (TAG_LIST, (TAG_COMPOUND, [])),
        }
        write_nbt_gzip(path, "", root)
        return path

    # -------------------------------------------------------------------------
    # WebGL2 Surface-Culled Compact Preview Serializer
    # -------------------------------------------------------------------------
    def _map_to_preview_mat(self, state: str) -> Optional[str]:
        nm, _ = parse_state(state)
        short = nm.replace("minecraft:", "")
        if short == "air":
            return None
        # Direct/family mapping to BASE_MATERIALS keys in studio-engine.js
        mapping = {
            "polished_deepslate": "stone_dark", "deepslate": "stone_dark", "deepslate_bricks": "stone_dark",
            "deepslate_brick_stairs": "stone_dark", "deepslate_brick_slab": "stone_dark", "deepslate_brick_wall": "stone_dark",
            "deepslate_tiles": "deepslate_t", "deepslate_tile_stairs": "deepslate_t", "deepslate_tile_slab": "deepslate_t",
            "cobbled_deepslate": "deepslate_t", "cobbled_deepslate_wall": "deepslate_t",
            "stone_bricks": "stone_mid", "stone_brick_stairs": "stone_mid", "stone_brick_slab": "stone_mid",
            "stone_brick_wall": "stone_mid", "andesite": "stone_mid", "polished_andesite": "stone_light",
            "polished_andesite_stairs": "stone_light", "polished_andesite_slab": "stone_light",
            "stone": "stone_mid", "cobblestone": "stone_mid", "cobblestone_wall": "stone_mid",
            "mossy_stone_bricks": "stone_mossy", "mossy_cobblestone": "stone_mossy", "cracked_stone_bricks": "stone_dark",
            "calcite": "stone_light", "diorite": "diorite", "polished_diorite": "diorite",
            "smooth_stone": "diorite", "smooth_stone_slab": "diorite",
            "tuff": "stone_dark", "tuff_bricks": "stone_mid", "polished_tuff": "stone_dark",
            "moss_block": "moss", "moss_carpet": "moss", "azalea_leaves": "moss",
            "grass_block": "grass", "dirt": "dirt", "coarse_dirt": "dirt", "podzol": "dirt",
            "oak_log": "oak_log", "oak_wood": "oak_log", "spruce_log": "wood_dark", "spruce_wood": "wood_dark",
            "birch_log": "stone_light", "birch_wood": "stone_light",
            "oak_planks": "wood_mid", "oak_stairs": "wood_mid", "oak_slab": "wood_mid", "oak_fence": "wood_mid", "oak_fence_gate": "wood_mid",
            "spruce_planks": "wood_dark", "spruce_stairs": "wood_dark", "spruce_slab": "wood_dark", "spruce_fence": "wood_dark", "spruce_trapdoor": "trapdoor_wood",
            "oak_leaves": "moss", "spruce_leaves": "roof_teal", "birch_leaves": "moss",
            "cherry_leaves": "sakura_dark", "cherry_log": "bark_cherry",
            "gold_block": "accent_gold", "iron_block": "steel_blade", "iron_bars": "iron_bars", "iron_trapdoor": "trapdoor_iron",
            "dark_prismarine": "roof_teal", "oxidized_copper": "roof_bright", "copper_block": "silo_shade",
            "red_wool": "accent_red", "red_concrete": "accent_red", "blue_wool": "rose_blue", "blue_concrete": "rose_blue",
            "white_wool": "sakura_top", "white_concrete": "stone_light", "cyan_concrete": "neon_cyan", "magenta_concrete": "neon_pink",
            "bone_block": "plaster", "blackstone": "blackstone", "polished_blackstone": "blackstone",
            "sea_lantern": "glow_cool", "glowstone": "glow_warm", "shroomlight": "glow_warm",
            "lantern": "lantern", "copper_lantern": "copper_lantern", "torch": "torch", "wall_torch": "torch",
            "iron_chain": "chain", "chain": "chain", "copper_chain": "copper_chain",
            "copper_bulb": "copper_bulb", "copper_grate": "grate", "oxidized_copper_grate": "grate_ox",
            "water": "water", "light_blue_stained_glass": "ice_clear", "cyan_stained_glass": "aurora_b",
            "barrel": "barrel", "snow_block": "snow", "packed_ice": "ice_solid", "blue_ice": "blue_ice",
            "poppy": "accent_red", "dandelion": "accent_gold", "cornflower": "rose_blue", "azure_bluet": "stone_light",
            "oxeye_daisy": "stone_light", "short_grass": "grass", "pink_petals": "sakura_mid",
            "orange_terracotta": "silo_orange", "yellow_terracotta": "accent_gold",
            "lime_concrete": "aurora_a", "lime_wool": "aurora_a",
        }
        if short in mapping:
            return mapping[short]
        if "deepslate" in short or "blackstone" in short:
            return "deepslate_t"
        if "stone_brick" in short or "andesite" in short or "tuff" in short:
            return "stone_mid"
        if "spruce" in short or "dark_oak" in short:
            return "wood_dark"
        if "oak" in short or "wood" in short or "plank" in short:
            return "wood_mid"
        if "leaves" in short:
            return "moss"
        if "copper" in short:
            return "roof_bright"
        if "gold" in short:
            return "accent_gold"
        if "red_" in short:
            return "accent_red"
        if "blue_" in short:
            return "rose_blue"
        if "green_" in short or "lime_" in short:
            return "moss"
        if "white_" in short or "calcite" in short or "quartz" in short or "diorite" in short:
            return "stone_light"
        return "stone_mid"

    def to_preview_payload(self) -> Dict[str, Any]:
        """Extract ONLY exposed surface voxels as compact base64 Uint8Array [x,y,z,matIdx]."""
        if max(self.sx, self.sy, self.sz) > 255:
            raise ValueError("Preview serializer supports dimensions <= 255")
        is_trans = np.array([is_transparent_name(parse_state(s)[0]) for s in self.palette], dtype=bool)
        is_solid = ~is_trans
        occ = is_solid[self.grid]  # True where full opaque solid block
        # Shift-based vectorized exposure test!
        exposed = np.zeros_like(occ, dtype=bool)
        exposed[0, :, :] = True; exposed[-1, :, :] = True
        exposed[:, 0, :] = True; exposed[:, -1, :] = True
        exposed[:, :, 0] = True; exposed[:, :, -1] = True
        exposed[1:, :, :] |= ~occ[:-1, :, :]
        exposed[:-1, :, :] |= ~occ[1:, :, :]
        exposed[:, 1:, :] |= ~occ[:, :-1, :]
        exposed[:, :-1, :] |= ~occ[:, 1:, :]
        exposed[:, :, 1:] |= ~occ[:, :, :-1]
        exposed[:, :, :-1] |= ~occ[:, :, 1:]

        # Keep every exposed opaque block + every non-air transparent/non-full block
        keep = (self.grid > 0) & (exposed | is_trans[self.grid])
        pts = np.argwhere(keep)

        mat_list: List[str] = []
        mat_idx: Dict[str, int] = {}
        # Precompute palette -> preview mat index
        pal_to_pidx = [255] * len(self.palette)
        for pid, s in enumerate(self.palette):
            if pid == 0:
                continue
            pm = self._map_to_preview_mat(s)
            if pm is None:
                continue
            idx = mat_idx.get(pm)
            if idx is None:
                idx = len(mat_list)
                mat_list.append(pm)
                mat_idx[pm] = idx
            pal_to_pidx[pid] = idx

        buf = bytearray()
        for x, y, z in pts:
            pidx = pal_to_pidx[int(self.grid[x, y, z])]
            if pidx == 255:
                continue
            buf.append(int(x))
            buf.append(int(y))
            buf.append(int(z))
            buf.append(pidx)

        return {
            "name": self.name,
            "size": [self.sx, self.sy, self.sz],
            "worldOrigin": list(self.world_origin),
            "totalBlocks": self.non_air_count(),
            "exposedVoxels": len(buf) // 4,
            "mats": mat_list,
            "dataB64": base64.b64encode(bytes(buf)).decode("ascii"),
            "markers": self.markers,
        }


# =============================================================================
# 3. ZERO-DEPENDENCY JAVA BIG-ENDIAN NBT WRITER & READER
# =============================================================================
TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


def _w_str(buf: io.BytesIO, s: str) -> None:
    b = s.encode("utf-8")
    buf.write(struct.pack(">H", len(b)))
    buf.write(b)


def _w_payload(buf: io.BytesIO, tag: int, val: Any) -> None:
    if tag == TAG_BYTE:
        buf.write(struct.pack(">b", int(val)))
    elif tag == TAG_SHORT:
        buf.write(struct.pack(">h", int(val)))
    elif tag == TAG_INT:
        buf.write(struct.pack(">i", int(val)))
    elif tag == TAG_LONG:
        buf.write(struct.pack(">q", int(val)))
    elif tag == TAG_FLOAT:
        buf.write(struct.pack(">f", float(val)))
    elif tag == TAG_DOUBLE:
        buf.write(struct.pack(">d", float(val)))
    elif tag == TAG_BYTE_ARRAY:
        buf.write(struct.pack(">i", len(val)))
        buf.write(val)
    elif tag == TAG_STRING:
        _w_str(buf, val)
    elif tag == TAG_LIST:
        elem_tag, items = val
        buf.write(struct.pack(">bi", elem_tag, len(items)))
        for item in items:
            _w_payload(buf, elem_tag, item)
    elif tag == TAG_COMPOUND:
        for k, (t, v) in val.items():
            buf.write(struct.pack(">b", t))
            _w_str(buf, k)
            _w_payload(buf, t, v)
        buf.write(b"\x00")
    elif tag == TAG_INT_ARRAY:
        buf.write(struct.pack(">i", len(val)))
        if val:
            buf.write(struct.pack(f">{len(val)}i", *val))
    elif tag == TAG_LONG_ARRAY:
        buf.write(struct.pack(">i", len(val)))
        if val:
            buf.write(struct.pack(f">{len(val)}q", *val))
    else:
        raise ValueError(f"Unsupported NBT tag {tag}")


def write_nbt_gzip(path: str, root_name: str, root_compound: Dict[str, Any]) -> None:
    buf = io.BytesIO()
    buf.write(struct.pack(">b", TAG_COMPOUND))
    _w_str(buf, root_name)
    _w_payload(buf, TAG_COMPOUND, root_compound)
    with gzip.open(path, "wb", compresslevel=6) as f:
        f.write(buf.getvalue())


def _r_str(buf: io.BytesIO) -> str:
    n = struct.unpack(">H", buf.read(2))[0]
    return buf.read(n).decode("utf-8")


def _r_payload(buf: io.BytesIO, tag: int) -> Any:
    if tag == TAG_BYTE: return struct.unpack(">b", buf.read(1))[0]
    if tag == TAG_SHORT: return struct.unpack(">h", buf.read(2))[0]
    if tag == TAG_INT: return struct.unpack(">i", buf.read(4))[0]
    if tag == TAG_LONG: return struct.unpack(">q", buf.read(8))[0]
    if tag == TAG_FLOAT: return struct.unpack(">f", buf.read(4))[0]
    if tag == TAG_DOUBLE: return struct.unpack(">d", buf.read(8))[0]
    if tag == TAG_BYTE_ARRAY:
        n = struct.unpack(">i", buf.read(4))[0]
        return buf.read(n)
    if tag == TAG_STRING: return _r_str(buf)
    if tag == TAG_LIST:
        et, n = struct.unpack(">bi", buf.read(5))
        return [_r_payload(buf, et) for _ in range(n)]
    if tag == TAG_COMPOUND:
        out = {}
        while True:
            t = struct.unpack(">b", buf.read(1))[0]
            if t == TAG_END:
                break
            k = _r_str(buf)
            out[k] = _r_payload(buf, t)
        return out
    if tag == TAG_INT_ARRAY:
        n = struct.unpack(">i", buf.read(4))[0]
        return list(struct.unpack(f">{n}i", buf.read(4 * n))) if n else []
    if tag == TAG_LONG_ARRAY:
        n = struct.unpack(">i", buf.read(4))[0]
        return list(struct.unpack(f">{n}q", buf.read(8 * n))) if n else []
    raise ValueError(f"Unsupported NBT tag {tag}")


def read_nbt_gzip(path: str) -> Dict[str, Any]:
    with gzip.open(path, "rb") as f:
        buf = io.BytesIO(f.read())
    t = struct.unpack(">b", buf.read(1))[0]
    if t != TAG_COMPOUND:
        raise ValueError("NBT root is not TAG_Compound")
    _r_str(buf)
    return _r_payload(buf, TAG_COMPOUND)


def _decode_varint_stream(data: bytes, expected: int) -> List[int]:
    out = []
    i, n = 0, len(data)
    while i < n:
        val, shift = 0, 0
        while True:
            b = data[i]; i += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        out.append(val)
    if len(out) != expected:
        raise AssertionError(f"VarInt count mismatch: {len(out)} != {expected}")
    return out


def verify_exports(wb: WorldBuilder, schem_path: str, lite_path: str, nbt_path: str) -> Dict[str, Any]:
    expected_non_air = wb.non_air_count()
    expected_pal = len(wb.palette)

    # 1. Verify Sponge v3 .schem
    sc = read_nbt_gzip(schem_path)["Schematic"]
    assert sc["Version"] == 3
    w, h, l = sc["Width"], sc["Height"], sc["Length"]
    assert (w, h, l) == (wb.sx, wb.sy, wb.sz)
    s_pal = sc["Blocks"]["Palette"]
    s_data = _decode_varint_stream(sc["Blocks"]["Data"], w * h * l)
    s_non_air = sum(1 for v in s_data if v != s_pal["minecraft:air"])
    assert len(s_pal) == expected_pal and s_non_air == expected_non_air, f".schem mismatch: {s_non_air} != {expected_non_air}"

    # 2. Verify Litematica .litematic
    lt = read_nbt_gzip(lite_path)
    reg = lt["Regions"][wb.name]
    l_pal = reg["BlockStatePalette"]
    bits = max(2, math.ceil(math.log2(max(2, len(l_pal)))))
    mask = (1 << bits) - 1
    mask64 = (1 << 64) - 1
    u_longs = [v & mask64 for v in reg["BlockStates"]]
    l_non_air = 0
    for i in range(wb.sx * wb.sy * wb.sz):
        off = i * bits
        li, lb = off >> 6, off & 63
        val = (u_longs[li] >> lb) & mask
        if lb + bits > 64:
            val |= (u_longs[li + 1] << (64 - lb)) & mask
        if val != 0:
            l_non_air += 1
    assert len(l_pal) == expected_pal and l_non_air == expected_non_air, f".litematic mismatch: {l_non_air} != {expected_non_air}"

    # 3. Verify Vanilla .nbt
    vn = read_nbt_gzip(nbt_path)
    assert tuple(vn["size"]) == (wb.sx, wb.sy, wb.sz)
    assert len(vn["palette"]) == expected_pal and len(vn["blocks"]) == expected_non_air, f".nbt mismatch: {len(vn['blocks'])} != {expected_non_air}"

    return {
        "schem_v3": {"ok": True, "bytes": os.path.getsize(schem_path), "non_air": s_non_air},
        "litematic": {"ok": True, "bytes": os.path.getsize(lite_path), "non_air": l_non_air, "bits_per_entry": bits},
        "vanilla_nbt": {"ok": True, "bytes": os.path.getsize(nbt_path), "non_air": len(vn["blocks"])},
    }
