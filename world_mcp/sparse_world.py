"""Sparse 16x16x16 paletted world engine with transactional layers, undo/redo, and semantic scene graph."""
from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np

from .registry import BlockRegistry, canonicalize_blockstate, get_registry

AIR = "minecraft:air"


class Section16:
    """Sparse 16x16x16 paletted section storing local uint16 palette indices in YZX order.

    Index formula matches Minecraft Anvil: idx = (y * 16 + z) * 16 + x.
    """

    __slots__ = ("palette", "state_to_local", "blocks", "non_air")

    def __init__(self) -> None:
        self.palette: List[str] = [AIR]
        self.state_to_local: Dict[str, int] = {AIR: 0}
        self.blocks: np.ndarray = np.zeros(4096, dtype=np.uint16)
        self.non_air: int = 0

    def clone(self) -> "Section16":
        s = Section16.__new__(Section16)
        s.palette = self.palette.copy()
        s.state_to_local = self.state_to_local.copy()
        s.blocks = self.blocks.copy()
        s.non_air = self.non_air
        return s

    def local_id(self, state: str) -> int:
        lid = self.state_to_local.get(state)
        if lid is not None:
            return lid
        lid = len(self.palette)
        self.palette.append(state)
        self.state_to_local[state] = lid
        return lid

    def get(self, lx: int, ly: int, lz: int) -> str:
        return self.palette[int(self.blocks[(ly << 8) | (lz << 4) | lx])]

    def set(self, lx: int, ly: int, lz: int, state: str) -> bool:
        idx = (ly << 8) | (lz << 4) | lx
        old_lid = int(self.blocks[idx])
        if self.palette[old_lid] == state:
            return False
        new_lid = self.local_id(state)
        self.blocks[idx] = new_lid
        if old_lid == 0 and new_lid != 0:
            self.non_air += 1
        elif old_lid != 0 and new_lid == 0:
            self.non_air -= 1
        return True

    def fill_local(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, state: str) -> None:
        view = self.blocks.reshape((16, 16, 16))
        lid = self.local_id(state)
        sub = view[y0:y1, z0:z1, x0:x1]
        if lid == 0:
            self.non_air -= int(np.count_nonzero(sub))
        else:
            self.non_air += int(sub.size - np.count_nonzero(sub))
        sub[:] = lid

    def recalc_non_air(self) -> int:
        # id 0 is always AIR
        self.non_air = int(np.count_nonzero(self.blocks))
        return self.non_air

    def compact(self) -> int:
        """Remove dead palette entries and remap indices tightly, keeping AIR at 0."""
        used = np.unique(self.blocks)
        if len(used) == 1 and used[0] == 0:
            self.palette = [AIR]
            self.state_to_local = {AIR: 0}
            self.non_air = 0
            return 0
        # Ensure AIR (0) is always kept at index 0
        new_palette: List[str] = [AIR]
        new_map: Dict[str, int] = {AIR: 0}
        remap = np.zeros(len(self.palette), dtype=np.uint16)
        for old_id in used:
            oi = int(old_id)
            if oi == 0:
                continue
            st = self.palette[oi]
            ni = new_map.get(st)
            if ni is None:
                ni = len(new_palette)
                new_palette.append(st)
                new_map[st] = ni
            remap[oi] = ni
        self.blocks = remap[self.blocks]
        removed = len(self.palette) - len(new_palette)
        self.palette = new_palette
        self.state_to_local = new_map
        self.recalc_non_air()
        return max(0, removed)

    def as_yzx_array(self) -> np.ndarray:
        return self.blocks.reshape((16, 16, 16))


@dataclass
class Marker:
    name: str
    kind: str  # spawn, npc, afk, koth_capture, pvp_1v1, pvp_2v2, pvp_ffa, poi, portal, vista
    pos: Tuple[int, int, int]
    anchor_mode: str = "standing_air"  # "standing_air" | "solid_block" | "volume"
    bounds: Optional[Tuple[int, int, int, int, int, int]] = None  # inclusive x0,y0,z0,x1,y1,z1
    facing_yaw: float = 0.0
    min_clearance_radius: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["pos"] = list(self.pos)
        if self.bounds is not None:
            d["bounds"] = list(self.bounds)
        return d


@dataclass
class Zone:
    name: str
    kind: str
    bbox: Tuple[int, int, int, int, int, int]  # inclusive x0,y0,z0,x1,y1,z1
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "bbox": list(self.bbox), "metadata": self.metadata}


@dataclass
class _LayerTransaction:
    name: str
    # (cx, sy, cz) -> cloned original Section16 or None if section did not exist
    saved_sections: Dict[Tuple[int, int, int], Optional[Section16]] = field(default_factory=dict)
    saved_markers: Dict[str, Marker] = field(default_factory=dict)
    saved_zones: Dict[str, Zone] = field(default_factory=dict)
    saved_block_entities: Dict[Tuple[int, int, int], Optional[Dict[str, Any]]] = field(default_factory=dict)
    blocks_touched: int = 0


class SparseWorld:
    """Sparse 16³ chunked world supporting 1024×384×1024+ scale with transactional layers."""

    def __init__(
        self,
        name: str = "world",
        size_x: int = 1024,
        size_y: int = 256,
        size_z: int = 1024,
        min_x: int = 0,
        min_y: int = 0,
        min_z: int = 0,
        target_version: str = "26.3",
        default_biome: str = "minecraft:meadow",
        registry: Optional[BlockRegistry] = None,
    ) -> None:
        self.name = name
        self.min_x = int(min_x)
        self.min_y = int(min_y)
        self.min_z = int(min_z)
        self.max_x = self.min_x + int(size_x) - 1
        self.max_y = self.min_y + int(size_y) - 1
        self.max_z = self.min_z + int(size_z) - 1
        self.size_x = int(size_x)
        self.size_y = int(size_y)
        self.size_z = int(size_z)
        self.target_version = target_version
        self.default_biome = default_biome
        self.registry = registry or get_registry()

        # Sparse chunk map: (cx, cz) -> {sy: Section16}
        self.chunks: Dict[Tuple[int, int], Dict[int, Section16]] = {}
        # Biome map: (cx, cz) -> {sy: list[str] (64 entries in 4×4×4 YZX order)}
        self.biome_sections: Dict[Tuple[int, int], Dict[int, List[str]]] = {}
        # BlockEntities & Entities
        self.block_entities: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        self.entities: List[Dict[str, Any]] = []

        # Semantic scene graph
        self.zones: Dict[str, Zone] = {}
        self.reserved_footprints: List[Tuple[str, Tuple[int, int, int, int]]] = []  # (name, (x0,z0,x1,z1))
        self.markers: Dict[str, Marker] = {}
        self.metadata: Dict[str, Any] = {}
        self.critic_verdicts: List[Dict[str, Any]] = []

        # Transactional layers + undo/redo stack
        self._active_tx: Optional[_LayerTransaction] = None
        self._undo_stack: List[_LayerTransaction] = []
        self._redo_stack: List[_LayerTransaction] = []
        self.layer_history: List[str] = []

        # Optional cached heightmap from terrain generator for ultra-fast queries
        self.terrain_height: Optional[np.ndarray] = None  # shape (size_z, size_x) float32
        self.water_level: int = 62

    # ------------------------------------------------------------------
    # Bounds & coordinate helpers
    # ------------------------------------------------------------------
    def in_bounds(self, x: int, y: int, z: int) -> bool:
        return self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y and self.min_z <= z <= self.max_z

    def _snapshot_section(self, cx: int, sy: int, cz: int) -> None:
        if self._active_tx is None:
            return
        key = (cx, sy, cz)
        if key not in self._active_tx.saved_sections:
            sec = self.chunks.get((cx, cz), {}).get(sy)
            self._active_tx.saved_sections[key] = sec.clone() if sec is not None else None

    def _get_or_create_section(self, cx: int, sy: int, cz: int) -> Section16:
        self._snapshot_section(cx, sy, cz)
        col = self.chunks.setdefault((cx, cz), {})
        sec = col.get(sy)
        if sec is None:
            sec = Section16()
            col[sy] = sec
        return sec

    # ------------------------------------------------------------------
    # Transactional Layer Stack & Undo / Redo
    # ------------------------------------------------------------------
    def begin_layer(self, name: str) -> str:
        if self._active_tx is not None:
            self.commit_layer()
        self._active_tx = _LayerTransaction(
            name=name,
            saved_markers=self.markers.copy(),
            saved_zones=self.zones.copy(),
        )
        return name

    def commit_layer(self) -> Dict[str, Any]:
        if self._active_tx is None:
            return {"committed": False, "reason": "No active layer transaction"}
        tx = self._active_tx
        self._active_tx = None
        self._undo_stack.append(tx)
        self._redo_stack.clear()
        self.layer_history.append(tx.name)
        return {
            "committed": True,
            "layer": tx.name,
            "sections_modified": len(tx.saved_sections),
            "blocks_touched": tx.blocks_touched,
        }

    def rollback_layer(self) -> Dict[str, Any]:
        if self._active_tx is None:
            return {"rolled_back": False, "reason": "No active layer transaction"}
        tx = self._active_tx
        self._active_tx = None
        self._apply_tx_restore(tx)
        return {"rolled_back": True, "layer": tx.name, "sections_restored": len(tx.saved_sections)}

    def _apply_tx_restore(self, tx: _LayerTransaction) -> _LayerTransaction:
        reverse = _LayerTransaction(
            name=tx.name,
            saved_markers=self.markers.copy(),
            saved_zones=self.zones.copy(),
        )
        for (cx, sy, cz), old_sec in tx.saved_sections.items():
            cur = self.chunks.get((cx, cz), {}).get(sy)
            reverse.saved_sections[(cx, sy, cz)] = cur.clone() if cur is not None else None
            if old_sec is None:
                col = self.chunks.get((cx, cz))
                if col and sy in col:
                    del col[sy]
                    if not col:
                        del self.chunks[(cx, cz)]
            else:
                self.chunks.setdefault((cx, cz), {})[sy] = old_sec
        for pos, old_be in tx.saved_block_entities.items():
            reverse.saved_block_entities[pos] = self.block_entities.get(pos)
            if old_be is None:
                self.block_entities.pop(pos, None)
            else:
                self.block_entities[pos] = old_be
        self.markers = tx.saved_markers
        self.zones = tx.saved_zones
        return reverse

    def undo(self) -> Dict[str, Any]:
        if self._active_tx is not None:
            return self.rollback_layer()
        if not self._undo_stack:
            return {"undone": False, "reason": "Undo stack empty"}
        tx = self._undo_stack.pop()
        rev = self._apply_tx_restore(tx)
        self._redo_stack.append(rev)
        return {"undone": True, "layer": tx.name, "sections_restored": len(tx.saved_sections)}

    def redo(self) -> Dict[str, Any]:
        if not self._redo_stack:
            return {"redone": False, "reason": "Redo stack empty"}
        rev = self._redo_stack.pop()
        undo_tx = self._apply_tx_restore(rev)
        self._undo_stack.append(undo_tx)
        return {"redone": True, "layer": rev.name, "sections_restored": len(rev.saved_sections)}

    # ------------------------------------------------------------------
    # Single-voxel & vectorized bulk access
    # ------------------------------------------------------------------
    def _norm(self, state: str) -> str:
        if state == AIR or state == "air":
            return AIR
        return canonicalize_blockstate(state)

    def get(self, x: int, y: int, z: int) -> str:
        if not self.in_bounds(x, y, z):
            return AIR
        col = self.chunks.get((x >> 4, z >> 4))
        if col is None:
            return AIR
        sec = col.get(y >> 4)
        if sec is None:
            return AIR
        return sec.get(x & 15, y & 15, z & 15)

    def set(self, x: int, y: int, z: int, state: str, allow_oob: bool = False) -> bool:
        if not allow_oob and not self.in_bounds(x, y, z):
            return False
        st = self._norm(state)
        cx, sy, cz = x >> 4, y >> 4, z >> 4
        if st == AIR:
            col = self.chunks.get((cx, cz))
            if col is None or sy not in col:
                return False
            self._snapshot_section(cx, sy, cz)
            sec = col[sy]
            changed = sec.set(x & 15, y & 15, z & 15, AIR)
            if changed and sec.non_air <= 0:
                del col[sy]
                if not col:
                    del self.chunks[(cx, cz)]
            if changed and self._active_tx is not None:
                self._active_tx.blocks_touched += 1
            return changed
        sec = self._get_or_create_section(cx, sy, cz)
        changed = sec.set(x & 15, y & 15, z & 15, st)
        if changed and self._active_tx is not None:
            self._active_tx.blocks_touched += 1
        return changed

    def set_biome(self, x: int, y: int, z: int, biome: str) -> None:
        if not self.in_bounds(x, y, z):
            return
        cx, sy, cz = x >> 4, y >> 4, z >> 4
        bcol = self.biome_sections.setdefault((cx, cz), {})
        arr = bcol.get(sy)
        if arr is None:
            arr = [self.default_biome] * 64
            bcol[sy] = arr
        bx, by, bz = (x & 15) >> 2, (y & 15) >> 2, (z & 15) >> 2
        arr[(by << 4) | (bz << 2) | bx] = biome if ":" in biome else f"minecraft:{biome}"

    def set_biome_column(self, x: int, z: int, biome: str) -> None:
        b = biome if ":" in biome else f"minecraft:{biome}"
        cx, cz = x >> 4, z >> 4
        bx, bz = (x & 15) >> 2, (z & 15) >> 2
        bcol = self.biome_sections.setdefault((cx, cz), {})
        for sy in range(self.min_y >> 4, (self.max_y >> 4) + 1):
            arr = bcol.get(sy)
            if arr is None:
                arr = [self.default_biome] * 64
                bcol[sy] = arr
            for by in range(4):
                arr[(by << 4) | (bz << 2) | bx] = b

    def get_biome(self, x: int, y: int, z: int) -> str:
        col = self.biome_sections.get((x >> 4, z >> 4))
        if col is None:
            return self.default_biome
        arr = col.get(y >> 4)
        if arr is None:
            return self.default_biome
        bx, by, bz = (x & 15) >> 2, (y & 15) >> 2, (z & 15) >> 2
        return arr[(by << 4) | (bz << 2) | bx]

    def set_block_entity(self, x: int, y: int, z: int, data: Dict[str, Any]) -> None:
        pos = (int(x), int(y), int(z))
        if self._active_tx is not None and pos not in self._active_tx.saved_block_entities:
            self._active_tx.saved_block_entities[pos] = self.block_entities.get(pos)
        self.block_entities[pos] = dict(data)

    def fill_box(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, state: str) -> int:
        """Vectorized inclusive axis-aligned fill across sparse 16³ sections."""
        xa, xb = max(self.min_x, min(x0, x1)), min(self.max_x, max(x0, x1))
        ya, yb = max(self.min_y, min(y0, y1)), min(self.max_y, max(y0, y1))
        za, zb = max(self.min_z, min(z0, z1)), min(self.max_z, max(z0, z1))
        if xa > xb or ya > yb or za > zb:
            return 0
        st = self._norm(state)
        count = 0
        for cx in range(xa >> 4, (xb >> 4) + 1):
            lx0 = max(0, xa - (cx << 4))
            lx1 = min(16, xb - (cx << 4) + 1)
            for cz in range(za >> 4, (zb >> 4) + 1):
                lz0 = max(0, za - (cz << 4))
                lz1 = min(16, zb - (cz << 4) + 1)
                for sy in range(ya >> 4, (yb >> 4) + 1):
                    ly0 = max(0, ya - (sy << 4))
                    ly1 = min(16, yb - (sy << 4) + 1)
                    if st == AIR:
                        col = self.chunks.get((cx, cz))
                        if col is None or sy not in col:
                            continue
                        self._snapshot_section(cx, sy, cz)
                        sec = col[sy]
                        sec.fill_local(lx0, ly0, lz0, lx1, ly1, lz1, AIR)
                        if sec.non_air <= 0:
                            del col[sy]
                            if not col:
                                del self.chunks[(cx, cz)]
                    else:
                        sec = self._get_or_create_section(cx, sy, cz)
                        sec.fill_local(lx0, ly0, lz0, lx1, ly1, lz1, st)
                    count += (lx1 - lx0) * (ly1 - ly0) * (lz1 - lz0)
        if self._active_tx is not None:
            self._active_tx.blocks_touched += count
        return count

    def set_column(self, x: int, z: int, y0: int, y1: int, state: str) -> None:
        self.fill_box(x, y0, z, x, y1, z, state)

    def apply_heightfield_chunked(
        self,
        heights: np.ndarray,
        palette: List[str],
        top_idx: np.ndarray,
        sub_idx: np.ndarray,
        deep_idx: np.ndarray,
        bedrock_idx: int,
        water_idx: int,
        water_level: int,
        biome_map: Optional[np.ndarray] = None,
        biome_names: Optional[List[str]] = None,
        origin_x: Optional[int] = None,
        origin_z: Optional[int] = None,
        sub_depth: int = 3,
    ) -> int:
        """Ultra-fast fully vectorized 1024×1024+ terrain writer directly into 16³ sections.

        heights, top_idx, sub_idx, deep_idx all have shape (H, W) indexed [dz, dx].
        """
        ox = self.min_x if origin_x is None else origin_x
        oz = self.min_z if origin_z is None else origin_z
        h_size, w_size = heights.shape
        self.water_level = int(water_level)
        norm_pal = [self._norm(s) for s in palette]

        total_written = 0
        min_cy_x = ox >> 4
        max_cy_x = (ox + w_size - 1) >> 4
        min_cy_z = oz >> 4
        max_cy_z = (oz + h_size - 1) >> 4

        y_offsets = np.arange(16, dtype=np.int32)[:, None, None]  # (16, 1, 1)

        for cx in range(min_cy_x, max_cy_x + 1):
            wx0 = max(ox, cx << 4)
            wx1 = min(ox + w_size, (cx + 1) << 4)
            if wx0 >= wx1:
                continue
            ax0, ax1 = wx0 - ox, wx1 - ox
            lx0, lx1 = wx0 - (cx << 4), wx1 - (cx << 4)

            for cz in range(min_cy_z, max_cy_z + 1):
                wz0 = max(oz, cz << 4)
                wz1 = min(oz + h_size, (cz + 1) << 4)
                if wz0 >= wz1:
                    continue
                az0, az1 = wz0 - oz, wz1 - oz
                lz0, lz1 = wz0 - (cz << 4), wz1 - (cz << 4)

                ch_h = heights[az0:az1, ax0:ax1].astype(np.int32)
                ch_top = top_idx[az0:az1, ax0:ax1]
                ch_sub = sub_idx[az0:az1, ax0:ax1]
                ch_deep = deep_idx[az0:az1, ax0:ax1]

                max_col_y = max(int(ch_h.max()), int(water_level))
                max_col_y = min(max_col_y, self.max_y)
                min_sy = self.min_y >> 4
                max_sy = max_col_y >> 4

                # Write biome section once per column if provided
                if biome_map is not None and biome_names is not None:
                    b_sub = biome_map[az0:az1, ax0:ax1]
                    bcol = self.biome_sections.setdefault((cx, cz), {})
                    for sy in range(min_sy, (self.max_y >> 4) + 1):
                        arr = bcol.get(sy)
                        if arr is None:
                            arr = [self.default_biome] * 64
                            bcol[sy] = arr
                        for bz in range(4):
                            lz_s = bz * 4 + 2
                            if lz0 <= lz_s < lz1:
                                iz = min(b_sub.shape[0] - 1, lz_s - lz0)
                                for bx in range(4):
                                    lx_s = bx * 4 + 2
                                    if lx0 <= lx_s < lx1:
                                        ix = min(b_sub.shape[1] - 1, lx_s - lx0)
                                        bn = biome_names[int(b_sub[iz, ix])]
                                        for by in range(4):
                                            arr[(by << 4) | (bz << 2) | bx] = bn

                for sy in range(min_sy, max_sy + 1):
                    y_base = sy << 4
                    wy = y_base + y_offsets  # (16, 1, 1)
                    # Masks shape (16, dz, dx)
                    solid_mask = (wy >= self.min_y) & (wy <= ch_h[None, :, :])
                    water_mask = (wy > ch_h[None, :, :]) & (wy <= water_level) & (wy >= self.min_y)
                    if not (np.any(solid_mask) or np.any(water_mask)):
                        continue

                    sec = self._get_or_create_section(cx, sy, cz)
                    # Build chunk-local palette mapping for global terrain indices
                    sub_grid = np.zeros((16, lz1 - lz0, lx1 - lx0), dtype=np.uint16)

                    # Deep stone fill
                    deep_lid = None
                    unique_deep = np.unique(ch_deep[np.any(solid_mask, axis=0)]) if np.any(solid_mask) else []
                    for gi in unique_deep:
                        lid = sec.local_id(norm_pal[int(gi)])
                        m = solid_mask & (ch_deep[None, :, :] == gi)
                        sub_grid[m] = lid

                    # Sub-surface layer (depth 1..sub_depth below top)
                    sub_mask = solid_mask & (wy >= (ch_h[None, :, :] - sub_depth)) & (wy < ch_h[None, :, :])
                    if np.any(sub_mask):
                        for gi in np.unique(ch_sub[np.any(sub_mask, axis=0)]):
                            lid = sec.local_id(norm_pal[int(gi)])
                            sub_grid[sub_mask & (ch_sub[None, :, :] == gi)] = lid

                    # Top block
                    top_mask = solid_mask & (wy == ch_h[None, :, :])
                    if np.any(top_mask):
                        for gi in np.unique(ch_top[np.any(top_mask, axis=0)]):
                            lid = sec.local_id(norm_pal[int(gi)])
                            sub_grid[top_mask & (ch_top[None, :, :] == gi)] = lid

                    # Bedrock floor at min_y
                    if y_base <= self.min_y < y_base + 16:
                        br_y = self.min_y - y_base
                        sub_grid[br_y, :, :] = sec.local_id(norm_pal[bedrock_idx])

                    # Water fill
                    if np.any(water_mask):
                        wlid = sec.local_id(norm_pal[water_idx])
                        sub_grid[water_mask] = wlid

                    view = sec.blocks.reshape((16, 16, 16))
                    view[:, lz0:lz1, lx0:lx1] = sub_grid
                    sec.recalc_non_air()
                    total_written += int(np.count_nonzero(sub_grid))

        if self._active_tx is not None:
            self._active_tx.blocks_touched += total_written
        return total_written

    # ------------------------------------------------------------------
    # Semantic SceneGraph (Zones, Footprints, Markers)
    # ------------------------------------------------------------------
    def add_zone(self, name: str, kind: str, bbox: Tuple[int, int, int, int, int, int], metadata: Optional[Dict[str, Any]] = None) -> Zone:
        z = Zone(name=name, kind=kind, bbox=tuple(int(v) for v in bbox), metadata=metadata or {})  # type: ignore
        self.zones[name] = z
        return z

    def reserve_footprint(self, name: str, x0: int, z0: int, x1: int, z1: int, allow_overlap: bool = False) -> Dict[str, Any]:
        xa, xb = min(int(x0), int(x1)), max(int(x0), int(x1))
        za, zb = min(int(z0), int(z1)), max(int(z0), int(z1))
        conflicts = []
        for other_name, (ox0, oz0, ox1, oz1) in self.reserved_footprints:
            if not (xb < ox0 or xa > ox1 or zb < oz0 or za > oz1):
                conflicts.append(other_name)
        if conflicts and not allow_overlap:
            return {"reserved": False, "conflicts": conflicts}
        self.reserved_footprints.append((name, (xa, za, xb, zb)))
        return {"reserved": True, "name": name, "footprint": [xa, za, xb, zb], "conflicts": conflicts}

    def add_marker(self, marker: Marker, validate: bool = True) -> Dict[str, Any]:
        warnings: List[str] = []
        if validate:
            mx, my, mz = marker.pos
            if marker.anchor_mode == "standing_air":
                below = self.get(mx, my - 1, mz)
                at_feet = self.get(mx, my, mz)
                at_head = self.get(mx, my + 1, mz)
                if not self.registry.is_solid(below):
                    warnings.append(f"Marker '{marker.name}' at {marker.pos} has non-solid floor below: {below}")
                if self.registry.is_solid(at_feet):
                    warnings.append(f"Marker '{marker.name}' feet at {marker.pos} are inside solid block: {at_feet}")
                if self.registry.is_solid(at_head):
                    warnings.append(f"Marker '{marker.name}' head at {(mx, my+1, mz)} is inside solid block: {at_head}")
            if marker.min_clearance_radius > 0:
                for other in self.markers.values():
                    if other.name == marker.name:
                        continue
                    if other.kind.startswith("pvp_") and marker.kind.startswith("pvp_"):
                        dist = math.hypot(mx - other.pos[0], mz - other.pos[2])
                        min_req = max(marker.min_clearance_radius, other.min_clearance_radius)
                        if dist < min_req:
                            warnings.append(
                                f"PvP marker '{marker.name}' is only {dist:.1f} blocks from '{other.name}' (min {min_req:.1f})"
                            )
        self.markers[marker.name] = marker
        return {"added": True, "name": marker.name, "warnings": warnings}

    # ------------------------------------------------------------------
    # Spatial Queries for AI Agents
    # ------------------------------------------------------------------
    def find_ground(self, x: int, z: int, ignore_foliage: bool = True) -> Optional[int]:
        """Return highest solid surface Y at (x, z), or None if column is empty."""
        col = self.chunks.get((x >> 4, z >> 4))
        if not col:
            return None
        lx, lz = x & 15, z & 15
        for sy in sorted(col.keys(), reverse=True):
            sec = col[sy]
            view = sec.blocks.reshape((16, 16, 16))
            column = view[:, lz, lx]
            nz = np.nonzero(column)[0]
            for ly in nz[::-1]:
                st = sec.palette[int(column[ly])]
                if self.registry.is_liquid(st) or self.registry.is_air(st):
                    continue
                if ignore_foliage and self.registry.shape_of(st) in ("leaves", "foliage_cross", "vine"):
                    continue
                if self.registry.is_solid(st):
                    return (sy << 4) + int(ly)
        return None

    def find_surface(self, x: int, z: int) -> Tuple[Optional[int], str]:
        """Return highest non-air (y, state) at (x, z)."""
        col = self.chunks.get((x >> 4, z >> 4))
        if not col:
            return None, AIR
        lx, lz = x & 15, z & 15
        for sy in sorted(col.keys(), reverse=True):
            sec = col[sy]
            column = sec.blocks.reshape((16, 16, 16))[:, lz, lx]
            nz = np.nonzero(column)[0]
            if nz.size > 0:
                ly = int(nz[-1])
                return (sy << 4) + ly, sec.palette[int(column[ly])]
        return None, AIR

    def sample_terrain(self, x0: int, z0: int, x1: int, z1: int, step: int = 8) -> Dict[str, Any]:
        step = max(1, int(step))
        xs = list(range(int(x0), int(x1) + 1, step))
        zs = list(range(int(z0), int(z1) + 1, step))
        heights: List[List[Optional[int]]] = []
        materials: Dict[str, int] = {}
        min_h, max_h = 999999, -999999
        for z in zs:
            row = []
            for x in xs:
                y, st = self.find_surface(x, z)
                row.append(y)
                if y is not None:
                    min_h = min(min_h, y)
                    max_h = max(max_h, y)
                materials[st] = materials.get(st, 0) + 1
            heights.append(row)
        top_mats = sorted(materials.items(), key=lambda kv: -kv[1])[:8]
        return {
            "x_coords": xs,
            "z_coords": zs,
            "heights": heights,
            "min_y": None if min_h == 999999 else min_h,
            "max_y": None if max_h == -999999 else max_h,
            "top_materials": top_mats,
        }

    def raycast(
        self,
        origin: Tuple[float, float, float],
        direction: Tuple[float, float, float],
        max_dist: float = 128.0,
    ) -> Dict[str, Any]:
        ox, oy, oz = origin
        dx, dy, dz = direction
        ln = math.sqrt(dx * dx + dy * dy + dz * dz)
        if ln < 1e-9:
            return {"hit": False, "reason": "Zero direction vector"}
        dx, dy, dz = dx / ln, dy / ln, dz / ln
        steps = int(max_dist * 2.0)
        last = None
        for i in range(steps + 1):
            t = i * 0.5
            bx, by, bz = int(math.floor(ox + dx * t)), int(math.floor(oy + dy * t)), int(math.floor(oz + dz * t))
            if (bx, by, bz) == last:
                continue
            last = (bx, by, bz)
            st = self.get(bx, by, bz)
            if self.registry.is_solid(st):
                return {"hit": True, "pos": [bx, by, bz], "block": st, "distance": round(t, 2)}
        return {"hit": False, "distance": max_dist}

    def check_clearance(self, x: int, y: int, z: int, radius: int = 1, height: int = 2) -> Dict[str, Any]:
        obstructions = []
        for dx in range(-radius, radius + 1):
            for dz in range(-radius, radius + 1):
                for dy in range(0, height):
                    st = self.get(x + dx, y + dy, z + dz)
                    if self.registry.is_solid(st):
                        obstructions.append({"pos": [x + dx, y + dy, z + dz], "block": st})
        return {"clear": len(obstructions) == 0, "obstruction_count": len(obstructions), "sample": obstructions[:10]}

    def check_overlaps(self, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> Dict[str, Any]:
        xa, xb = min(x0, x1), max(x0, x1)
        ya, yb = min(y0, y1), max(y0, y1)
        za, zb = min(z0, z1), max(z0, z1)
        zone_hits = []
        for zn, z in self.zones.items():
            zx0, zy0, zz0, zx1, zy1, zz1 = z.bbox
            if not (xb < zx0 or xa > zx1 or yb < zy0 or ya > zy1 or zb < zz0 or za > zz1):
                zone_hits.append(zn)
        non_air = 0
        for cx in range(xa >> 4, (xb >> 4) + 1):
            for cz in range(za >> 4, (zb >> 4) + 1):
                col = self.chunks.get((cx, cz))
                if not col:
                    continue
                lx0, lx1 = max(0, xa - (cx << 4)), min(16, xb - (cx << 4) + 1)
                lz0, lz1 = max(0, za - (cz << 4)), min(16, zb - (cz << 4) + 1)
                for sy in range(ya >> 4, (yb >> 4) + 1):
                    sec = col.get(sy)
                    if not sec:
                        continue
                    ly0, ly1 = max(0, ya - (sy << 4)), min(16, yb - (sy << 4) + 1)
                    sub = sec.blocks.reshape((16, 16, 16))[ly0:ly1, lz0:lz1, lx0:lx1]
                    non_air += int(np.count_nonzero(sub))
        return {"zone_overlaps": zone_hits, "existing_non_air_blocks": non_air}

    # ------------------------------------------------------------------
    # Palette Compaction, Iteration & Verification Hashing
    # ------------------------------------------------------------------
    def compact_palettes(self) -> Dict[str, int]:
        sections_pruned = 0
        entries_removed = 0
        for key in list(self.chunks.keys()):
            col = self.chunks[key]
            for sy in list(col.keys()):
                sec = col[sy]
                entries_removed += sec.compact()
                if sec.non_air <= 0:
                    del col[sy]
                    sections_pruned += 1
            if not col:
                del self.chunks[key]
        return {"sections_pruned": sections_pruned, "dead_palette_entries_removed": entries_removed}

    def global_palette_and_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for col in self.chunks.values():
            for sec in col.values():
                ids, cnts = np.unique(sec.blocks, return_counts=True)
                for lid, c in zip(ids, cnts):
                    if lid == 0:
                        continue
                    st = sec.palette[int(lid)]
                    counts[st] = counts.get(st, 0) + int(c)
        return counts

    def active_bbox(self) -> Optional[Tuple[int, int, int, int, int, int]]:
        if not self.chunks:
            return None
        min_x = min_y = min_z = 10**9
        max_x = max_y = max_z = -10**9
        for (cx, cz), col in self.chunks.items():
            for sy, sec in col.items():
                if sec.non_air <= 0:
                    continue
                nz = np.nonzero(sec.blocks.reshape((16, 16, 16)))
                if nz[0].size == 0:
                    continue
                min_y = min(min_y, (sy << 4) + int(nz[0].min()))
                max_y = max(max_y, (sy << 4) + int(nz[0].max()))
                min_z = min(min_z, (cz << 4) + int(nz[1].min()))
                max_z = max(max_z, (cz << 4) + int(nz[1].max()))
                min_x = min(min_x, (cx << 4) + int(nz[2].min()))
                max_x = max(max_x, (cx << 4) + int(nz[2].max()))
        if min_x > max_x:
            return None
        return (min_x, min_y, min_z, max_x, max_y, max_z)

    def iter_region_voxels(self, bbox: Tuple[int, int, int, int, int, int]) -> Iterable[Tuple[int, int, int, str]]:
        x0, y0, z0, x1, y1, z1 = bbox
        for (cx, cz), col in sorted(self.chunks.items()):
            bx, bz = cx << 4, cz << 4
            if bx + 15 < x0 or bx > x1 or bz + 15 < z0 or bz > z1:
                continue
            lx0, lx1 = max(0, x0 - bx), min(16, x1 - bx + 1)
            lz0, lz1 = max(0, z0 - bz), min(16, z1 - bz + 1)
            for sy, sec in sorted(col.items()):
                by = sy << 4
                if by + 15 < y0 or by > y1 or sec.non_air <= 0:
                    continue
                ly0, ly1 = max(0, y0 - by), min(16, y1 - by + 1)
                sub = sec.blocks.reshape((16, 16, 16))[ly0:ly1, lz0:lz1, lx0:lx1]
                ny, nz, nx = np.nonzero(sub)
                pal = sec.palette
                for ry, rz, rx in zip(ny.tolist(), nz.tolist(), nx.tolist()):
                    yield (bx + lx0 + rx, by + ly0 + ry, bz + lz0 + rz, pal[int(sub[ry, rz, rx])])

    def extract_subworld(self, bbox: Tuple[int, int, int, int, int, int], name: Optional[str] = None, reorigin: bool = True) -> "SparseWorld":
        x0, y0, z0, x1, y1, z1 = bbox
        sx, sy_len, sz = x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1
        ox, oy, oz = (0, 0, 0) if reorigin else (x0, y0, z0)
        sub = SparseWorld(
            name=name or f"{self.name}_crop",
            size_x=sx,
            size_y=sy_len,
            size_z=sz,
            min_x=ox,
            min_y=oy,
            min_z=oz,
            target_version=self.target_version,
            default_biome=self.default_biome,
            registry=self.registry,
        )
        sub.metadata["world_origin"] = [x0, y0, z0]
        for wx, wy, wz, st in self.iter_region_voxels(bbox):
            sub.set(wx - x0 + ox, wy - y0 + oy, wz - z0 + oz, st)
        for pos, be in self.block_entities.items():
            px, py, pz = pos
            if x0 <= px <= x1 and y0 <= py <= y1 and z0 <= pz <= z1:
                sub.set_block_entity(px - x0 + ox, py - y0 + oy, pz - z0 + oz, be)
        for mn, m in self.markers.items():
            px, py, pz = m.pos
            if x0 <= px <= x1 and y0 <= py <= y1 and z0 <= pz <= z1:
                sub.markers[mn] = Marker(
                    name=m.name,
                    kind=m.kind,
                    pos=(px - x0 + ox, py - y0 + oy, pz - z0 + oz),
                    anchor_mode=m.anchor_mode,
                    facing_yaw=m.facing_yaw,
                    min_clearance_radius=m.min_clearance_radius,
                    metadata=dict(m.metadata),
                )
        sub.compact_palettes()
        return sub

    def voxel_sha256(self, bbox: Optional[Tuple[int, int, int, int, int, int]] = None) -> Tuple[str, int]:
        """Exact coordinate-ordered SHA-256 over every non-air voxel (catches transpositions & palette errors)."""
        bb = bbox or self.active_bbox()
        if bb is None:
            return hashlib.sha256(b"").hexdigest(), 0
        # Sort chunks & blocks strictly by (y, z, x)
        x0, y0, z0, x1, y1, z1 = bb
        h = hashlib.sha256()
        count = 0
        items: List[Tuple[int, int, int, str]] = []
        for vx, vy, vz, st in self.iter_region_voxels(bb):
            items.append((vy - y0, vz - z0, vx - x0, st))
        items.sort()
        for ry, rz, rx, st in items:
            h.update(f"{rx},{ry},{rz}:{st}\n".encode("utf-8"))
            count += 1
        return h.hexdigest(), count

    def summary(self) -> Dict[str, Any]:
        sections = sum(len(col) for col in self.chunks.values())
        non_air = sum(sec.non_air for col in self.chunks.values() for sec in col.values())
        bytes_est = sum(sec.blocks.nbytes + len(sec.palette) * 64 for col in self.chunks.values() for sec in col.values())
        return {
            "name": self.name,
            "target_version": self.target_version,
            "bounds": {
                "min": [self.min_x, self.min_y, self.min_z],
                "max": [self.max_x, self.max_y, self.max_z],
                "size": [self.size_x, self.size_y, self.size_z],
            },
            "active_bbox": list(self.active_bbox()) if self.active_bbox() else None,
            "chunk_columns": len(self.chunks),
            "sections_16": sections,
            "non_air_blocks": non_air,
            "estimated_voxel_ram_mb": round(bytes_est / (1024 * 1024), 2),
            "zones": len(self.zones),
            "markers": len(self.markers),
            "block_entities": len(self.block_entities),
            "entities": len(self.entities),
            "layers_committed": list(self.layer_history),
        }
