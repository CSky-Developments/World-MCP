"""Strict multi-format Minecraft codecs (pure stdlib) + true SHA-256 voxel round-trip verifier.

Supported formats:
  - Sponge Schematic v3 (.schem) — Offset=[0,0,0], WorldOrigin in Metadata, VarInt Data, BlockEntities, Biomes
  - Litematica (.litematic) — Version 7, SubVersion 1, spanning bit-packed LongArray, TileEntities
  - Vanilla Structure (.nbt) — DataVersion, size, palette, blocks, entities
  - Anvil World (.mca) — 26.1+ (dimensions/minecraft/overworld/region/) & 1.21.x (region/),
    8 KB header, 4 KB-aligned zlib chunks, isLightOn=Byte(0), 37-long 9-bit Heightmaps, 3D biomes
"""
from __future__ import annotations

import gzip
import hashlib
import io
import math
import struct
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .registry import (
    VERSION_DATA_VERSIONS,
    canonicalize_blockstate,
    downgrade_blockstate_for_version,
    format_blockstate,
    parse_blockstate,
)
from .sparse_world import AIR, Section16, SparseWorld

# =====================================================================
# Pure-stdlib Big-Endian NBT Codec
# =====================================================================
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


class NbtTag:
    __slots__ = ("type_id", "value", "elem_type")

    def __init__(self, type_id: int, value: Any, elem_type: int = 0) -> None:
        self.type_id = type_id
        self.value = value
        self.elem_type = elem_type


def B(v: int) -> NbtTag:
    return NbtTag(TAG_BYTE, int(v))


def S(v: int) -> NbtTag:
    return NbtTag(TAG_SHORT, int(v))


def I(v: int) -> NbtTag:
    return NbtTag(TAG_INT, int(v))


def L(v: int) -> NbtTag:
    return NbtTag(TAG_LONG, int(v))


def F(v: float) -> NbtTag:
    return NbtTag(TAG_FLOAT, float(v))


def D(v: float) -> NbtTag:
    return NbtTag(TAG_DOUBLE, float(v))


def BA(v: bytes) -> NbtTag:
    return NbtTag(TAG_BYTE_ARRAY, bytes(v))


def STR(v: str) -> NbtTag:
    return NbtTag(TAG_STRING, str(v))


def LIST(elem_type: int, items: List[Any]) -> NbtTag:
    return NbtTag(TAG_LIST, list(items), elem_type)


def COMP(d: Dict[str, NbtTag]) -> NbtTag:
    return NbtTag(TAG_COMPOUND, dict(d))


def IA(vals: List[int]) -> NbtTag:
    return NbtTag(TAG_INT_ARRAY, [int(x) for x in vals])


def LA(vals: List[int]) -> NbtTag:
    return NbtTag(TAG_LONG_ARRAY, [int(x) for x in vals])


def _write_str(buf: io.BytesIO, s: str) -> None:
    enc = s.encode("utf-8")
    buf.write(struct.pack(">H", len(enc)))
    buf.write(enc)


def _write_payload(buf: io.BytesIO, tag: NbtTag) -> None:
    t = tag.type_id
    v = tag.value
    if t == TAG_BYTE:
        buf.write(struct.pack(">b", max(-128, min(127, int(v)))))
    elif t == TAG_SHORT:
        buf.write(struct.pack(">h", int(v)))
    elif t == TAG_INT:
        buf.write(struct.pack(">i", int(v)))
    elif t == TAG_LONG:
        buf.write(struct.pack(">q", int(v)))
    elif t == TAG_FLOAT:
        buf.write(struct.pack(">f", float(v)))
    elif t == TAG_DOUBLE:
        buf.write(struct.pack(">d", float(v)))
    elif t == TAG_BYTE_ARRAY:
        buf.write(struct.pack(">i", len(v)))
        buf.write(v)
    elif t == TAG_STRING:
        _write_str(buf, v)
    elif t == TAG_LIST:
        buf.write(struct.pack(">Bi", tag.elem_type, len(v)))
        for item in v:
            it = item if isinstance(item, NbtTag) else NbtTag(tag.elem_type, item)
            _write_payload(buf, it)
    elif t == TAG_COMPOUND:
        for k, sub in v.items():
            buf.write(struct.pack(">B", sub.type_id))
            _write_str(buf, k)
            _write_payload(buf, sub)
        buf.write(b"\x00")
    elif t == TAG_INT_ARRAY:
        buf.write(struct.pack(">i", len(v)))
        if v:
            buf.write(struct.pack(f">{len(v)}i", *v))
    elif t == TAG_LONG_ARRAY:
        buf.write(struct.pack(">i", len(v)))
        if v:
            buf.write(struct.pack(f">{len(v)}q", *v))


def nbt_dumps(root_name: str, root: NbtTag) -> bytes:
    buf = io.BytesIO()
    buf.write(struct.pack(">B", root.type_id))
    _write_str(buf, root_name)
    _write_payload(buf, root)
    return buf.getvalue()


def _read_str(buf: io.BytesIO) -> str:
    (ln,) = struct.unpack(">H", buf.read(2))
    return buf.read(ln).decode("utf-8")


def _read_payload(buf: io.BytesIO, t: int) -> Any:
    if t == TAG_BYTE:
        return struct.unpack(">b", buf.read(1))[0]
    if t == TAG_SHORT:
        return struct.unpack(">h", buf.read(2))[0]
    if t == TAG_INT:
        return struct.unpack(">i", buf.read(4))[0]
    if t == TAG_LONG:
        return struct.unpack(">q", buf.read(8))[0]
    if t == TAG_FLOAT:
        return struct.unpack(">f", buf.read(4))[0]
    if t == TAG_DOUBLE:
        return struct.unpack(">d", buf.read(8))[0]
    if t == TAG_BYTE_ARRAY:
        (ln,) = struct.unpack(">i", buf.read(4))
        return buf.read(ln)
    if t == TAG_STRING:
        return _read_str(buf)
    if t == TAG_LIST:
        elem_t, ln = struct.unpack(">Bi", buf.read(5))
        return [_read_payload(buf, elem_t) for _ in range(ln)]
    if t == TAG_COMPOUND:
        out: Dict[str, Any] = {}
        while True:
            b = buf.read(1)
            if not b or b[0] == 0:
                break
            st = b[0]
            name = _read_str(buf)
            out[name] = _read_payload(buf, st)
        return out
    if t == TAG_INT_ARRAY:
        (ln,) = struct.unpack(">i", buf.read(4))
        return list(struct.unpack(f">{ln}i", buf.read(4 * ln))) if ln > 0 else []
    if t == TAG_LONG_ARRAY:
        (ln,) = struct.unpack(">i", buf.read(4))
        return list(struct.unpack(f">{ln}q", buf.read(8 * ln))) if ln > 0 else []
    raise ValueError(f"Unknown NBT tag type {t}")


def nbt_loads(data: bytes) -> Tuple[str, Dict[str, Any]]:
    buf = io.BytesIO(data)
    t = struct.unpack(">B", buf.read(1))[0]
    name = _read_str(buf)
    return name, _read_payload(buf, t)


def _varint_encode(vals: List[int]) -> bytes:
    out = bytearray()
    for v in vals:
        u = int(v)
        while (u & ~0x7F) != 0:
            out.append((u & 0x7F) | 0x80)
            u >>= 7
        out.append(u & 0x7F)
    return bytes(out)


def _varint_decode(data: bytes, expected: int) -> List[int]:
    out = [0] * expected
    i = 0
    n = len(data)
    for idx in range(expected):
        val = 0
        shift = 0
        while i < n:
            b = data[i]
            i += 1
            val |= (b & 0x7F) << shift
            if (b & 0x80) == 0:
                break
            shift += 7
        out[idx] = val
    return out


def _u64_to_i64(u: int) -> int:
    u &= 0xFFFFFFFFFFFFFFFF
    return u - 0x10000000000000000 if u >= 0x8000000000000000 else u


def _pack_spanning_longs(indices: List[int], bits: int) -> List[int]:
    """Litematica bit-packed TAG_Long_Array (entries span 64-bit boundaries)."""
    total_bits = len(indices) * bits
    n_longs = (total_bits + 63) // 64
    longs = [0] * n_longs
    mask = (1 << bits) - 1
    for i, val in enumerate(indices):
        v = int(val) & mask
        bit_pos = i * bits
        li = bit_pos >> 6
        bo = bit_pos & 63
        longs[li] |= (v << bo) & 0xFFFFFFFFFFFFFFFF
        if bo + bits > 64:
            longs[li + 1] |= v >> (64 - bo)
    return [_u64_to_i64(x) for x in longs]


def _unpack_spanning_longs(longs: List[int], count: int, bits: int) -> List[int]:
    ulongs = [x & 0xFFFFFFFFFFFFFFFF for x in longs]
    mask = (1 << bits) - 1
    out = [0] * count
    for i in range(count):
        bit_pos = i * bits
        li = bit_pos >> 6
        bo = bit_pos & 63
        v = ulongs[li] >> bo
        if bo + bits > 64 and li + 1 < len(ulongs):
            v |= ulongs[li + 1] << (64 - bo)
        out[i] = v & mask
    return out


def _pack_non_spanning_longs_np(indices: np.ndarray, bits: int) -> List[int]:
    """Minecraft 1.16+ Anvil non-spanning bit-packed TAG_Long_Array (vectorized NumPy)."""
    per_long = 64 // bits
    n = indices.size
    n_longs = (n + per_long - 1) // per_long
    padded = np.zeros(n_longs * per_long, dtype=np.uint64)
    padded[:n] = indices.astype(np.uint64)
    mat = padded.reshape((n_longs, per_long))
    shifts = (np.arange(per_long, dtype=np.uint64) * np.uint64(bits))
    packed = np.bitwise_or.reduce(mat << shifts, axis=1)
    return packed.astype(np.int64).tolist()


def _unpack_non_spanning_longs(longs: List[int], count: int, bits: int) -> List[int]:
    per_long = 64 // bits
    mask = (1 << bits) - 1
    out = [0] * count
    for i in range(count):
        li = i // per_long
        bo = (i % per_long) * bits
        out[i] = ((longs[li] & 0xFFFFFFFFFFFFFFFF) >> bo) & mask
    return out


def _python_val_to_nbt(v: Any) -> NbtTag:
    if isinstance(v, NbtTag):
        return v
    if isinstance(v, bool):
        return B(1 if v else 0)
    if isinstance(v, int):
        return I(v)
    if isinstance(v, float):
        return D(v)
    if isinstance(v, str):
        return STR(v)
    if isinstance(v, dict):
        return COMP({k: _python_val_to_nbt(sv) for k, sv in v.items()})
    if isinstance(v, list):
        if not v:
            return LIST(TAG_COMPOUND, [])
        converted = [_python_val_to_nbt(x) for x in v]
        return LIST(converted[0].type_id, converted)
    return STR(str(v))


def _dense_yzx_from_world(
    world: SparseWorld,
    bbox: Tuple[int, int, int, int, int, int],
) -> Tuple[int, int, int, List[str], List[int]]:
    """Build compacted YZX block array + palette for a schematic bbox (zero dead entries)."""
    x0, y0, z0, x1, y1, z1 = bbox
    sx, sy, sz = x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1
    total = sx * sy * sz
    data = np.zeros(total, dtype=np.int32)
    palette: List[str] = [AIR]
    pal_map: Dict[str, int] = {AIR: 0}
    for wx, wy, wz, st in world.iter_region_voxels(bbox):
        pid = pal_map.get(st)
        if pid is None:
            pid = len(palette)
            palette.append(st)
            pal_map[st] = pid
        ry, rz, rx = wy - y0, wz - z0, wx - x0
        data[(ry * sz + rz) * sx + rx] = pid
    return sx, sy, sz, palette, data.tolist()


# =====================================================================
# Sponge Schematic v3 (.schem)
# =====================================================================
def export_sponge_v3(
    world: SparseWorld,
    out_path: str | Path,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
) -> Dict[str, Any]:
    world.compact_palettes()
    bb = bbox or world.active_bbox()
    if bb is None:
        raise ValueError("Cannot export empty world")
    x0, y0, z0, x1, y1, z1 = bb
    sx, sy, sz, palette, yzx = _dense_yzx_from_world(world, bb)
    dv = VERSION_DATA_VERSIONS.get(world.target_version, 5023)

    pal_tag = {st: I(i) for i, st in enumerate(palette)}
    be_list = []
    for (bx, by, bz), be in world.block_entities.items():
        if x0 <= bx <= x1 and y0 <= by <= y1 and z0 <= bz <= z1:
            d = {"Pos": IA([bx - x0, by - y0, bz - z0])}
            for k, v in be.items():
                if k not in ("x", "y", "z", "Pos"):
                    d[k] = _python_val_to_nbt(v)
            be_list.append(COMP(d))

    schem = COMP({
        "Version": I(3),
        "DataVersion": I(dv),
        "Metadata": COMP({
            "Name": STR(world.name),
            "Author": STR("World-MCP v2"),
            "Date": L(int(time.time() * 1000)),
            "WorldOrigin": IA([x0, y0, z0]),
        }),
        "Width": S(sx),
        "Height": S(sy),
        "Length": S(sz),
        # Proper relative paste offset = [0, 0, 0] (WorldOrigin lives in Metadata)
        "Offset": IA([0, 0, 0]),
        "Blocks": COMP({
            "Palette": COMP(pal_tag),
            "Data": BA(_varint_encode(yzx)),
            "BlockEntities": LIST(TAG_COMPOUND, be_list),
        }),
    })
    raw = nbt_dumps("Schematic", COMP({"Schematic": schem}))
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(raw))
    return {"path": str(p), "format": "sponge_v3", "size": [sx, sy, sz], "palette_size": len(palette), "bytes": p.stat().st_size}


def load_sponge_v3(path: str | Path) -> Tuple[Tuple[int, int, int], List[str], Dict[Tuple[int, int, int], str]]:
    _, root = nbt_loads(gzip.decompress(Path(path).read_bytes()))
    s = root.get("Schematic", root)
    sx, sy, sz = int(s["Width"]), int(s["Height"]), int(s["Length"])
    blocks = s["Blocks"]
    pal_dict: Dict[str, int] = blocks["Palette"]
    inv_pal: List[str] = [""] * len(pal_dict)
    for st, idx in pal_dict.items():
        inv_pal[int(idx)] = canonicalize_blockstate(st)
    vals = _varint_decode(blocks["Data"], sx * sy * sz)
    voxels: Dict[Tuple[int, int, int], str] = {}
    for ry in range(sy):
        for rz in range(sz):
            base = (ry * sz + rz) * sx
            for rx in range(sx):
                pid = vals[base + rx]
                st = inv_pal[pid]
                if st != AIR:
                    voxels[(rx, ry, rz)] = st
    return (sx, sy, sz), inv_pal, voxels


# =====================================================================
# Sponge Schematic v2 (.schem) — Universal FAWE / WorldEdit compatibility
# =====================================================================
def export_sponge_v2(
    world: SparseWorld,
    out_path: str | Path,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
    data_version: Optional[int] = None,
    block_renames: Optional[Dict[str, str]] = None,
    target_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a Sponge Schematic v2 (.schem) readable by all WorldEdit & FAWE builds."""
    world.compact_palettes()
    bb = bbox or world.active_bbox()
    if bb is None:
        raise ValueError("Cannot export empty world")
    x0, y0, z0, x1, y1, z1 = bb
    sx, sy, sz, palette, yzx = _dense_yzx_from_world(world, bb)
    if data_version is not None:
        dv = int(data_version)
    elif target_version is not None:
        dv = VERSION_DATA_VERSIONS.get(target_version, 4189)
    else:
        dv = VERSION_DATA_VERSIONS.get(world.target_version, 4671)

    if target_version is not None or block_renames:
        new_palette: List[str] = []
        new_pal_map: Dict[str, int] = {}
        old_to_new: List[int] = []
        for st in palette:
            cur = downgrade_blockstate_for_version(st, target_version) if target_version is not None else st
            if block_renames:
                nm, props = parse_blockstate(cur)
                full = f"minecraft:{nm}"
                new_full = block_renames.get(full, block_renames.get(nm, full))
                if props:
                    prop_s = ",".join(f"{k}={props[k]}" for k in sorted(props))
                    cur = f"{new_full}[{prop_s}]"
                else:
                    cur = new_full
            new_idx = new_pal_map.get(cur)
            if new_idx is None:
                new_idx = len(new_palette)
                new_palette.append(cur)
                new_pal_map[cur] = new_idx
            old_to_new.append(new_idx)
        if len(new_palette) != len(palette) or old_to_new != list(range(len(palette))):
            yzx = [old_to_new[pid] for pid in yzx]
        palette = new_palette

    pal_tag = {st: I(i) for i, st in enumerate(palette)}
    be_list = []
    for (bx, by, bz), be in world.block_entities.items():
        if x0 <= bx <= x1 and y0 <= by <= y1 and z0 <= bz <= z1:
            d: Dict[str, NbtTag] = {"Pos": IA([bx - x0, by - y0, bz - z0])}
            for k, v in be.items():
                if k == "id":
                    d["Id"] = _python_val_to_nbt(v)
                elif k not in ("x", "y", "z", "Pos"):
                    d[k] = _python_val_to_nbt(v)
            be_list.append(COMP(d))

    schem = COMP({
        "Version": I(2),
        "DataVersion": I(dv),
        "Metadata": COMP({
            "Name": STR(world.name),
            "Author": STR("World-MCP v2"),
            "Date": L(int(time.time() * 1000)),
            "WEOffsetX": I(0),
            "WEOffsetY": I(0),
            "WEOffsetZ": I(0),
        }),
        "Width": S(sx),
        "Height": S(sy),
        "Length": S(sz),
        "Offset": IA([0, 0, 0]),
        "PaletteMax": I(len(palette)),
        "Palette": COMP(pal_tag),
        "BlockData": BA(_varint_encode(yzx)),
        "BlockEntities": LIST(TAG_COMPOUND, be_list),
    })
    raw = nbt_dumps("Schematic", schem)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(raw))
    return {"path": str(p), "format": "sponge_v2", "size": [sx, sy, sz], "palette_size": len(palette), "bytes": p.stat().st_size}


def load_sponge_v2(path: str | Path) -> Tuple[Tuple[int, int, int], List[str], Dict[Tuple[int, int, int], str]]:
    _, root = nbt_loads(gzip.decompress(Path(path).read_bytes()))
    s = root.get("Schematic", root)
    sx, sy, sz = int(s["Width"]), int(s["Height"]), int(s["Length"])
    pal_dict: Dict[str, int] = s["Palette"]
    inv_pal: List[str] = [""] * len(pal_dict)
    for st, idx in pal_dict.items():
        inv_pal[int(idx)] = canonicalize_blockstate(st)
    vals = _varint_decode(s["BlockData"], sx * sy * sz)
    voxels: Dict[Tuple[int, int, int], str] = {}
    for ry in range(sy):
        for rz in range(sz):
            base = (ry * sz + rz) * sx
            for rx in range(sx):
                pid = vals[base + rx]
                st = inv_pal[pid]
                if st != AIR:
                    voxels[(rx, ry, rz)] = st
    return (sx, sy, sz), inv_pal, voxels


# =====================================================================
# Litematica (.litematic)
# =====================================================================
def export_litematic(
    world: SparseWorld,
    out_path: str | Path,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
) -> Dict[str, Any]:
    world.compact_palettes()
    bb = bbox or world.active_bbox()
    if bb is None:
        raise ValueError("Cannot export empty world")
    x0, y0, z0, x1, y1, z1 = bb
    sx, sy, sz, palette, yzx = _dense_yzx_from_world(world, bb)
    dv = VERSION_DATA_VERSIONS.get(world.target_version, 5023)
    bits = max(2, math.ceil(math.log2(max(2, len(palette)))))
    packed = _pack_spanning_longs(yzx, bits)

    pal_nbt = []
    for st in palette:
        nm, props = parse_blockstate(st)
        entry: Dict[str, NbtTag] = {"Name": STR(f"minecraft:{nm}")}
        if props:
            entry["Properties"] = COMP({k: STR(v) for k, v in props.items()})
        pal_nbt.append(COMP(entry))

    te_list = []
    for (bx, by, bz), be in world.block_entities.items():
        if x0 <= bx <= x1 and y0 <= by <= y1 and z0 <= bz <= z1:
            d: Dict[str, NbtTag] = {"x": I(bx - x0), "y": I(by - y0), "z": I(bz - z0)}
            for k, v in be.items():
                if k not in ("x", "y", "z"):
                    d[k] = _python_val_to_nbt(v)
            te_list.append(COMP(d))

    now_ms = int(time.time() * 1000)
    non_air = sum(1 for v in yzx if v != 0)
    root = COMP({
        "Version": I(7),
        "SubVersion": I(1),
        "MinecraftDataVersion": I(dv),
        "Metadata": COMP({
            "Name": STR(world.name),
            "Author": STR("World-MCP v2"),
            "Description": STR("Generated by World-MCP v2"),
            "RegionCount": I(1),
            "TimeCreated": L(now_ms),
            "TimeModified": L(now_ms),
            "TotalBlocks": I(non_air),
            "TotalVolume": I(sx * sy * sz),
            "EnclosingSize": COMP({"x": I(sx), "y": I(sy), "z": I(sz)}),
        }),
        "Regions": COMP({
            world.name: COMP({
                "Position": COMP({"x": I(0), "y": I(0), "z": I(0)}),
                "Size": COMP({"x": I(sx), "y": I(sy), "z": I(sz)}),
                "BlockStatePalette": LIST(TAG_COMPOUND, pal_nbt),
                "BlockStates": LA(packed),
                "TileEntities": LIST(TAG_COMPOUND, te_list),
                "PendingBlockTicks": LIST(TAG_COMPOUND, []),
                "PendingFluidTicks": LIST(TAG_COMPOUND, []),
                "Entities": LIST(TAG_COMPOUND, []),
            })
        }),
    })
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(nbt_dumps("", root)))
    return {"path": str(p), "format": "litematic", "size": [sx, sy, sz], "palette_size": len(palette), "bytes": p.stat().st_size}


def load_litematic(path: str | Path) -> Tuple[Tuple[int, int, int], List[str], Dict[Tuple[int, int, int], str]]:
    _, root = nbt_loads(gzip.decompress(Path(path).read_bytes()))
    regions = root["Regions"]
    reg = next(iter(regions.values()))
    sz_d = reg["Size"]
    sx, sy, sz = abs(int(sz_d["x"])), abs(int(sz_d["y"])), abs(int(sz_d["z"]))
    pal_raw = reg["BlockStatePalette"]
    pal = [format_blockstate(e["Name"], e.get("Properties"), namespace=True) for e in pal_raw]
    bits = max(2, math.ceil(math.log2(max(2, len(pal)))))
    vals = _unpack_spanning_longs(reg["BlockStates"], sx * sy * sz, bits)
    voxels: Dict[Tuple[int, int, int], str] = {}
    for ry in range(sy):
        for rz in range(sz):
            base = (ry * sz + rz) * sx
            for rx in range(sx):
                st = pal[vals[base + rx]]
                if st != AIR:
                    voxels[(rx, ry, rz)] = st
    return (sx, sy, sz), pal, voxels


# =====================================================================
# Vanilla Structure (.nbt)
# =====================================================================
def export_vanilla_nbt(
    world: SparseWorld,
    out_path: str | Path,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
) -> Dict[str, Any]:
    world.compact_palettes()
    bb = bbox or world.active_bbox()
    if bb is None:
        raise ValueError("Cannot export empty world")
    x0, y0, z0, x1, y1, z1 = bb
    sx, sy, sz = x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1
    dv = VERSION_DATA_VERSIONS.get(world.target_version, 5023)

    palette: List[str] = []
    pal_map: Dict[str, int] = {}
    blocks_list: List[NbtTag] = []
    for wx, wy, wz, st in world.iter_region_voxels(bb):
        pid = pal_map.get(st)
        if pid is None:
            pid = len(palette)
            palette.append(st)
            pal_map[st] = pid
        entry: Dict[str, NbtTag] = {"pos": LIST(TAG_INT, [wx - x0, wy - y0, wz - z0]), "state": I(pid)}
        be = world.block_entities.get((wx, wy, wz))
        if be is not None:
            entry["nbt"] = _python_val_to_nbt(be)
        blocks_list.append(COMP(entry))

    pal_nbt = []
    for st in palette:
        nm, props = parse_blockstate(st)
        d: Dict[str, NbtTag] = {"Name": STR(f"minecraft:{nm}")}
        if props:
            d["Properties"] = COMP({k: STR(v) for k, v in props.items()})
        pal_nbt.append(COMP(d))

    root = COMP({
        "DataVersion": I(dv),
        "size": LIST(TAG_INT, [sx, sy, sz]),
        "palette": LIST(TAG_COMPOUND, pal_nbt),
        "blocks": LIST(TAG_COMPOUND, blocks_list),
        "entities": LIST(TAG_COMPOUND, []),
    })
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(gzip.compress(nbt_dumps("", root)))
    return {"path": str(p), "format": "vanilla_nbt", "size": [sx, sy, sz], "palette_size": len(palette), "bytes": p.stat().st_size}


def load_vanilla_nbt(path: str | Path) -> Tuple[Tuple[int, int, int], List[str], Dict[Tuple[int, int, int], str]]:
    _, root = nbt_loads(gzip.decompress(Path(path).read_bytes()))
    sx, sy, sz = (int(x) for x in root["size"])
    pal = [format_blockstate(e["Name"], e.get("Properties"), namespace=True) for e in root["palette"]]
    voxels: Dict[Tuple[int, int, int], str] = {}
    for b in root["blocks"]:
        rx, ry, rz = (int(x) for x in b["pos"])
        st = pal[int(b["state"])]
        if st != AIR:
            voxels[(rx, ry, rz)] = st
    return (sx, sy, sz), pal, voxels


# =====================================================================
# Direct Streaming Anvil World Exporter (.mca) — 26.1+ & 1.21.x
# =====================================================================
def _compute_chunk_heightmaps(
    col: Dict[int, Section16],
    world: SparseWorld,
    world_min_y: int,
    world_height: int,
) -> Dict[str, List[int]]:
    """Compute exact 37-long 9-bit non-spanning Minecraft Heightmaps."""
    reg = world.registry
    bits = max(9, math.ceil(math.log2(max(2, world_height + 1))))
    motion = np.zeros(256, dtype=np.int32)
    surface = np.zeros(256, dtype=np.int32)
    ocean = np.zeros(256, dtype=np.int32)
    if not col:
        packed_zero = _pack_non_spanning_longs_np(motion, bits)
        return {"MOTION_BLOCKING": packed_zero, "WORLD_SURFACE": packed_zero, "OCEAN_FLOOR": packed_zero}

    for sy in sorted(col.keys(), reverse=True):
        sec = col[sy]
        if sec.non_air <= 0:
            continue
        # Fast lookup arrays per local palette ID
        is_surface = np.array([not reg.is_air(s) for s in sec.palette], dtype=bool)
        is_motion = np.array([(reg.is_solid(s) or reg.is_liquid(s)) for s in sec.palette], dtype=bool)
        is_ocean = np.array([reg.is_solid(s) for s in sec.palette], dtype=bool)

        view = sec.blocks.reshape((16, 16, 16))
        y_base = sy << 4
        for ly in range(15, -1, -1):
            # Flatten (z, x) -> 256
            sl = view[ly].ravel()
            h_val = (y_base + ly - world_min_y) + 1
            if h_val <= 0:
                continue
            m_surf = (surface == 0) & is_surface[sl]
            if np.any(m_surf):
                surface[m_surf] = h_val
            m_mot = (motion == 0) & is_motion[sl]
            if np.any(m_mot):
                motion[m_mot] = h_val
            m_oc = (ocean == 0) & is_ocean[sl]
            if np.any(m_oc):
                ocean[m_oc] = h_val
            if np.all(ocean > 0) and np.all(motion > 0) and np.all(surface > 0):
                break
        if np.all(ocean > 0) and np.all(motion > 0) and np.all(surface > 0):
            break

    return {
        "MOTION_BLOCKING": _pack_non_spanning_longs_np(motion, bits),
        "WORLD_SURFACE": _pack_non_spanning_longs_np(surface, bits),
        "OCEAN_FLOOR": _pack_non_spanning_longs_np(ocean, bits),
    }


def _pack_nibbles_4096(arr: np.ndarray) -> bytes:
    """Pack 4096 uint8 values [0..15] in YZX order into 2048 Minecraft nibble bytes."""
    flat = np.clip(arr.ravel(), 0, 15).astype(np.uint8)
    lo = flat[0::2]
    hi = flat[1::2]
    return (lo | (hi << 4)).tobytes()


def _compute_chunk_lighting(
    col: Dict[int, Section16],
    world: SparseWorld,
    active_sys: List[int],
) -> Tuple[Dict[int, bytes], Dict[int, bytes]]:
    """Vectorized top-down SkyLight + cross-section BlockLight & daylight scatter."""
    reg = world.registry
    sky_bytes: Dict[int, bytes] = {}
    blk_bytes: Dict[int, bytes] = {}
    if not active_sys:
        return sky_bytes, blk_bytes

    sys_desc = sorted(active_sys, reverse=True)
    opaque_by_sy: Dict[int, np.ndarray] = {}
    sky_by_sy: Dict[int, np.ndarray] = {}
    blk_by_sy: Dict[int, np.ndarray] = {}
    any_emit = False

    # 1. Top-down SkyLight column pass + initial emitter arrays
    col_sky = np.full((16, 16), 15, dtype=np.int16)
    for sy in sys_desc:
        sec = col.get(sy)
        if sec is None or sec.non_air <= 0:
            opaque_by_sy[sy] = np.zeros((16, 16, 16), dtype=bool)
            sky_by_sy[sy] = np.broadcast_to(col_sky[None, :, :], (16, 16, 16)).copy()
            blk_by_sy[sy] = np.zeros((16, 16, 16), dtype=np.int16)
            continue

        view = sec.blocks.reshape((16, 16, 16))
        pal_opaque = np.array([reg.is_full_opaque(s) for s in sec.palette], dtype=bool)
        pal_att = np.array(
            [
                15 if reg.is_full_opaque(s) else (0 if reg.is_air(s) else (2 if reg.is_liquid(s) or reg.shape_of(s) == "leaves" else 0))
                for s in sec.palette
            ],
            dtype=np.int16,
        )
        pal_emit = np.array([reg.light_level(s) for s in sec.palette], dtype=np.int16)

        op = pal_opaque[view]
        opaque_by_sy[sy] = op

        sky_arr = np.zeros((16, 16, 16), dtype=np.int16)
        for ly in range(15, -1, -1):
            sl = view[ly]
            col_sky = np.where(pal_opaque[sl], 0, np.maximum(0, col_sky - pal_att[sl]))
            sky_arr[ly] = col_sky
        sky_by_sy[sy] = sky_arr

        if np.any(pal_emit > 0):
            any_emit = True
            blk_by_sy[sy] = pal_emit[view].copy()
        else:
            blk_by_sy[sy] = np.zeros((16, 16, 16), dtype=np.int16)

    def _propagate_stack(arr_by_sy: Dict[int, np.ndarray], iters: int) -> None:
        """Propagate light through non-opaque voxels across section Y boundaries."""
        sy_set = set(sys_desc)
        for _ in range(iters):
            new_arrs: Dict[int, np.ndarray] = {}
            for sy in sys_desc:
                arr = arr_by_sy[sy]
                if not np.any(arr > 1):
                    new_arrs[sy] = arr
                    continue
                nb = np.zeros_like(arr)
                nb[1:, :, :] = np.maximum(nb[1:, :, :], arr[:-1, :, :])
                nb[:-1, :, :] = np.maximum(nb[:-1, :, :], arr[1:, :, :])
                nb[:, 1:, :] = np.maximum(nb[:, 1:, :], arr[:, :-1, :])
                nb[:, :-1, :] = np.maximum(nb[:, :-1, :], arr[:, 1:, :])
                nb[:, :, 1:] = np.maximum(nb[:, :, 1:], arr[:, :, :-1])
                nb[:, :, :-1] = np.maximum(nb[:, :, :-1], arr[:, :, 1:])
                if (sy - 1) in sy_set:
                    nb[0, :, :] = np.maximum(nb[0, :, :], arr_by_sy[sy - 1][15, :, :])
                if (sy + 1) in sy_set:
                    nb[15, :, :] = np.maximum(nb[15, :, :], arr_by_sy[sy + 1][0, :, :])
                trans = ~opaque_by_sy[sy]
                cand = np.maximum(0, nb - 1)
                new_arrs[sy] = np.where(trans, np.maximum(arr, cand), arr)
            arr_by_sy.update(new_arrs)

        # Final 1-step face-lighting pass onto solid faces (so BlueMap lights side/floor blocks cleanly)
        sy_set = set(sys_desc)
        face_arrs: Dict[int, np.ndarray] = {}
        for sy in sys_desc:
            arr = arr_by_sy[sy]
            nb = np.zeros_like(arr)
            nb[1:, :, :] = np.maximum(nb[1:, :, :], arr[:-1, :, :])
            nb[:-1, :, :] = np.maximum(nb[:-1, :, :], arr[1:, :, :])
            nb[:, 1:, :] = np.maximum(nb[:, 1:, :], arr[:, :-1, :])
            nb[:, :-1, :] = np.maximum(nb[:, :-1, :], arr[:, 1:, :])
            nb[:, :, 1:] = np.maximum(nb[:, :, 1:], arr[:, :, :-1])
            nb[:, :, :-1] = np.maximum(nb[:, :, :-1], arr[:, :, 1:])
            if (sy - 1) in sy_set:
                nb[0, :, :] = np.maximum(nb[0, :, :], arr_by_sy[sy - 1][15, :, :])
            if (sy + 1) in sy_set:
                nb[15, :, :] = np.maximum(nb[15, :, :], arr_by_sy[sy + 1][0, :, :])
            face_arrs[sy] = np.maximum(arr, np.maximum(0, nb - 1))
        arr_by_sy.update(face_arrs)

    # 2. Propagate SkyLight (4 steps through transparent space + face pass)
    _propagate_stack(sky_by_sy, iters=4)

    # 3. Propagate BlockLight (10 steps across sections + face pass)
    if any_emit:
        _propagate_stack(blk_by_sy, iters=10)

    for sy in sys_desc:
        sky_bytes[sy] = _pack_nibbles_4096(sky_by_sy[sy])
        blk_bytes[sy] = _pack_nibbles_4096(blk_by_sy[sy]) if any_emit else bytes(2048)

    return sky_bytes, blk_bytes


def _encode_anvil_chunk(
    cx: int,
    cz: int,
    col: Dict[int, Section16],
    biome_col: Optional[Dict[int, List[str]]],
    world: SparseWorld,
    dv: int,
    world_min_y: int,
    world_height: int,
    bake_lighting: bool = True,
) -> bytes:
    sections_nbt: List[NbtTag] = []
    min_sy = world_min_y >> 4
    max_sy = (world_min_y + world_height - 1) >> 4
    use_lowercase_id = dv >= 5000  # MC 26.3+ uses {"id", "properties"} in block_states.palette

    non_empty_sys = [sy for sy in range(min_sy, max_sy + 1) if col.get(sy) is not None and col[sy].non_air > 0]
    emit_sys = list(non_empty_sys)
    if bake_lighting and non_empty_sys:
        top_air_sy = max(non_empty_sys) + 1
        if top_air_sy <= max_sy:
            emit_sys.append(top_air_sy)

    sky_map: Dict[int, bytes] = {}
    blk_map: Dict[int, bytes] = {}
    if bake_lighting and emit_sys:
        sky_map, blk_map = _compute_chunk_lighting(col, world, emit_sys)

    name_key = "id" if use_lowercase_id else "Name"
    props_key = "properties" if use_lowercase_id else "Properties"

    for sy in emit_sys:
        sec = col.get(sy)
        if sec is None or sec.non_air <= 0:
            # All-air sky-cap section so BlueMap gives full 15 skylight to top surfaces
            bs_comp: Dict[str, NbtTag] = {"palette": LIST(TAG_COMPOUND, [COMP({name_key: STR(AIR)})])}
            b_comp: Dict[str, NbtTag] = {"palette": LIST(TAG_STRING, [STR(world.default_biome)])}
            sec_dict: Dict[str, NbtTag] = {
                "Y": B(sy),
                "block_states": COMP(bs_comp),
                "biomes": COMP(b_comp),
            }
            if bake_lighting:
                sec_dict["SkyLight"] = BA(sky_map.get(sy, bytes([0xFF] * 2048)))
                sec_dict["BlockLight"] = BA(blk_map.get(sy, bytes(2048)))
            sections_nbt.append(COMP(sec_dict))
            continue

        sec.compact()
        pal_entries = []
        for st in sec.palette:
            nm, props = parse_blockstate(st)
            d: Dict[str, NbtTag] = {name_key: STR(f"minecraft:{nm}")}
            if props:
                d[props_key] = COMP({k: STR(v) for k, v in props.items()})
            pal_entries.append(COMP(d))

        bs_comp = {"palette": LIST(TAG_COMPOUND, pal_entries)}
        if len(sec.palette) > 1:
            bits = max(4, math.ceil(math.log2(len(sec.palette))))
            bs_comp["data"] = LA(_pack_non_spanning_longs_np(sec.blocks, bits))

        # 3D 4×4×4 biomes
        b_list = biome_col.get(sy) if biome_col else None
        if b_list is None:
            b_pal = [world.default_biome]
            b_comp = {"palette": LIST(TAG_STRING, [STR(b_pal[0])])}
        else:
            b_pal = []
            b_map: Dict[str, int] = {}
            b_idx = np.zeros(64, dtype=np.int32)
            for i, bn in enumerate(b_list):
                bi = b_map.get(bn)
                if bi is None:
                    bi = len(b_pal)
                    b_pal.append(bn)
                    b_map[bn] = bi
                b_idx[i] = bi
            b_comp = {"palette": LIST(TAG_STRING, [STR(x) for x in b_pal])}
            if len(b_pal) > 1:
                bbits = max(1, math.ceil(math.log2(len(b_pal))))
                b_comp["data"] = LA(_pack_non_spanning_longs_np(b_idx, bbits))

        sec_dict = {
            "Y": B(sy),
            "block_states": COMP(bs_comp),
            "biomes": COMP(b_comp),
        }
        if bake_lighting:
            sec_dict["SkyLight"] = BA(sky_map[sy])
            sec_dict["BlockLight"] = BA(blk_map[sy])
        sections_nbt.append(COMP(sec_dict))

    hm = _compute_chunk_heightmaps(col, world, world_min_y, world_height)
    be_list = []
    bx0, bz0 = cx << 4, cz << 4
    for (x, y, z), be in world.block_entities.items():
        if bx0 <= x < bx0 + 16 and bz0 <= z < bz0 + 16:
            d = {"x": I(x), "y": I(y), "z": I(z)}
            for k, v in be.items():
                if k not in ("x", "y", "z"):
                    d[k] = _python_val_to_nbt(v)
            be_list.append(COMP(d))

    chunk_root = COMP({
        "DataVersion": I(dv),
        "xPos": I(cx),
        "yPos": I(min_sy),
        "zPos": I(cz),
        "Status": STR("minecraft:full"),
        "LastUpdate": L(0),
        "InhabitedTime": L(0),
        # Baked SkyLight/BlockLight for immediate external rendering (BlueMap), or 0 for MC relight
        "isLightOn": B(1 if bake_lighting else 0),
        "Heightmaps": COMP({k: LA(v) for k, v in hm.items()}),
        "sections": LIST(TAG_COMPOUND, sections_nbt),
        "block_entities": LIST(TAG_COMPOUND, be_list),
        "entities": LIST(TAG_COMPOUND, []),
        "block_ticks": LIST(TAG_COMPOUND, []),
        "fluid_ticks": LIST(TAG_COMPOUND, []),
    })
    raw = nbt_dumps("", chunk_root)
    return zlib.compress(raw, level=4)


def export_anvil_world(
    world: SparseWorld,
    world_dir: str | Path,
    spawn_pos: Optional[Tuple[int, int, int]] = None,
    min_y: int = -64,
    world_height: int = 384,
    bake_lighting: bool = True,
    spawn_yaw: float = 0.0,
    level_name: Optional[str] = None,
    flat_layers: Optional[List[Tuple[str, int]]] = None,
) -> Dict[str, Any]:
    """Stream SparseWorld directly into a playable Minecraft Java Anvil (.mca) save folder.

    Automatically uses 26.1+ layout (dimensions/minecraft/overworld/region/) when
    DataVersion >= 4786, or legacy region/ layout for 1.21.x.
    """
    world.compact_palettes()
    out = Path(world_dir)
    dv = VERSION_DATA_VERSIONS.get(world.target_version, 5023)
    modern_layout = dv >= 4786
    region_dir = (out / "dimensions" / "minecraft" / "overworld" / "region") if modern_layout else (out / "region")
    region_dir.mkdir(parents=True, exist_ok=True)

    # Group chunks by region (32×32 chunks per .mca)
    regions: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    for (cx, cz) in world.chunks.keys():
        rx, rz = cx >> 5, cz >> 5
        regions.setdefault((rx, rz), []).append((cx, cz))

    now_sec = int(time.time())
    region_files: List[str] = []
    chunks_written = 0

    for (rx, rz), coords in sorted(regions.items()):
        locations = bytearray(4096)
        timestamps = bytearray(4096)
        body = bytearray()
        sector_cursor = 2  # first 2 sectors (8192 bytes) are header

        for (cx, cz) in sorted(coords):
            payload = _encode_anvil_chunk(
                cx,
                cz,
                world.chunks[(cx, cz)],
                world.biome_sections.get((cx, cz)),
                world,
                dv,
                min_y,
                world_height,
                bake_lighting=bake_lighting,
            )
            chunk_bytes = struct.pack(">IB", len(payload) + 1, 2) + payload
            sectors = (len(chunk_bytes) + 4095) // 4096
            pad = sectors * 4096 - len(chunk_bytes)
            body.extend(chunk_bytes)
            if pad > 0:
                body.extend(b"\x00" * pad)

            idx = ((cx & 31) + (cz & 31) * 32) * 4
            locations[idx] = (sector_cursor >> 16) & 0xFF
            locations[idx + 1] = (sector_cursor >> 8) & 0xFF
            locations[idx + 2] = sector_cursor & 0xFF
            locations[idx + 3] = min(255, sectors)
            struct.pack_into(">I", timestamps, idx, now_sec)
            sector_cursor += sectors
            chunks_written += 1

        mca_path = region_dir / f"r.{rx}.{rz}.mca"
        with open(mca_path, "wb") as f:
            f.write(locations)
            f.write(timestamps)
            f.write(body)
        region_files.append(str(mca_path))

    # Write level.dat
    if spawn_pos is None:
        m = world.markers.get("Main_Spawn")
        if m:
            spawn_pos = m.pos
        else:
            cx_mid = (world.min_x + world.max_x) // 2
            cz_mid = (world.min_z + world.max_z) // 2
            gy = world.find_ground(cx_mid, cz_mid) or 80
            spawn_pos = (cx_mid, gy + 1, cz_mid)

    layers_nbt: List[NbtTag] = []
    if flat_layers:
        for blk, h in flat_layers:
            layers_nbt.append(COMP({"block": STR(blk), "height": I(int(h))}))

    dimensions_nbt = COMP({
        "minecraft:overworld": COMP({
            "type": STR("minecraft:overworld"),
            "generator": COMP({
                "type": STR("minecraft:flat"),
                "settings": COMP({
                    "biome": STR(world.default_biome),
                    "features": B(0),
                    "lakes": B(0),
                    "structure_overrides": LIST(TAG_STRING, []),
                    "layers": LIST(TAG_COMPOUND, layers_nbt),
                }),
            }),
        }),
        "minecraft:the_nether": COMP({
            "type": STR("minecraft:the_nether"),
            "generator": COMP({
                "type": STR("minecraft:noise"),
                "settings": STR("minecraft:nether"),
                "biome_source": COMP({
                    "type": STR("minecraft:multi_noise"),
                    "preset": STR("minecraft:nether"),
                }),
            }),
        }),
        "minecraft:the_end": COMP({
            "type": STR("minecraft:the_end"),
            "generator": COMP({
                "type": STR("minecraft:noise"),
                "settings": STR("minecraft:end"),
                "biome_source": COMP({
                    "type": STR("minecraft:the_end"),
                }),
            }),
        }),
    })

    # Convert spawn_yaw to MC [-180, 180] range cleanly
    norm_yaw = float(spawn_yaw)
    while norm_yaw > 180.0:
        norm_yaw -= 360.0
    while norm_yaw < -180.0:
        norm_yaw += 360.0

    level_data = COMP({
        "Data": COMP({
            "DataVersion": I(dv),
            "version": I(19133),
            "Version": COMP({
                "Id": I(dv),
                "Name": STR(world.target_version),
                "Series": STR("main"),
                "Snapshot": B(0),
            }),
            "LevelName": STR(level_name or world.name),
            "GameType": I(1),  # Creative
            "allowCommands": B(1),
            "difficulty_settings": COMP({
                "difficulty": STR("peaceful"),
                "hardcore": B(0),
                "locked": B(0),
            }),
            "DataPacks": COMP({
                "Enabled": LIST(TAG_STRING, [STR("vanilla")]),
                "Disabled": LIST(TAG_STRING, []),
            }),
            "enabled_features": LIST(TAG_STRING, [STR("minecraft:vanilla")]),
            "ServerBrands": LIST(TAG_STRING, [STR("vanilla")]),
            "WasModded": B(0),
            "spawn": COMP({
                "dimension": STR("minecraft:overworld"),
                "pos": IA([int(spawn_pos[0]), int(spawn_pos[1]), int(spawn_pos[2])]),
                "yaw": F(norm_yaw),
                "pitch": F(0.0),
            }),
            "SpawnX": I(int(spawn_pos[0])),
            "SpawnY": I(int(spawn_pos[1])),
            "SpawnZ": I(int(spawn_pos[2])),
            "SpawnAngle": F(norm_yaw),
            "Time": L(6000),
            "DayTime": L(6000),
            "LastPlayed": L(int(time.time() * 1000)),
            "raining": B(0),
            "thundering": B(0),
            "clearWeatherTime": I(999999),
            "initialized": B(1),
            "Difficulty": B(0),
            "DifficultyLocked": B(0),
            "GameRules": COMP({
                "doDaylightCycle": STR("false"),
                "doWeatherCycle": STR("false"),
                "doMobSpawning": STR("false"),
            }),
            "WorldGenSettings": COMP({
                "bonus_chest": B(0),
                "generate_features": B(0),
                "seed": L(42),
                "dimensions": dimensions_nbt,
            }),
        })
    })
    if not modern_layout:
        level_data.value["Data"].value["DragonFight"] = COMP({})
    (out / "level.dat").write_bytes(gzip.compress(nbt_dumps("", level_data)))

    # MC 26.1+ decoupled SavedData world_gen_settings file
    if modern_layout:
        wgs_dir = out / "data" / "minecraft"
        wgs_dir.mkdir(parents=True, exist_ok=True)
        wgs_nbt = COMP({
            "DataVersion": I(dv),
            "data": COMP({
                "seed": L(42),
                "generate_structures": B(0),
                "bonus_chest": B(0),
                "dimensions": dimensions_nbt,
            }),
        })
        (wgs_dir / "world_gen_settings.dat").write_bytes(gzip.compress(nbt_dumps("", wgs_nbt)))
    return {
        "world_dir": str(out),
        "layout": "26.1+" if modern_layout else "1.21.x",
        "data_version": dv,
        "region_files": region_files,
        "regions_count": len(region_files),
        "chunks_written": chunks_written,
        "spawn_pos": list(spawn_pos),
    }


def load_anvil_region_voxels(
    mca_path: str | Path,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
) -> Tuple[int, Dict[Tuple[int, int, int], str]]:
    """Read back chunks from an .mca region file into {(x,y,z): canonical_state}."""
    raw = Path(mca_path).read_bytes()
    voxels: Dict[Tuple[int, int, int], str] = {}
    chunks_read = 0
    for i in range(1024):
        off_idx = i * 4
        sector_offset = (raw[off_idx] << 16) | (raw[off_idx + 1] << 8) | raw[off_idx + 2]
        sectors = raw[off_idx + 3]
        if sector_offset == 0 or sectors == 0:
            continue
        pos = sector_offset * 4096
        length, comp = struct.unpack_from(">IB", raw, pos)
        payload = raw[pos + 5 : pos + 4 + length]
        if comp == 2:
            nbt_bytes = zlib.decompress(payload)
        elif comp == 1:
            nbt_bytes = gzip.decompress(payload)
        else:
            nbt_bytes = payload
        _, chunk = nbt_loads(nbt_bytes)
        cx, cz = int(chunk["xPos"]), int(chunk["zPos"])
        bx, bz = cx << 4, cz << 4
        if bbox is not None:
            x0, y0, z0, x1, y1, z1 = bbox
            if bx + 15 < x0 or bx > x1 or bz + 15 < z0 or bz > z1:
                continue
        for sec in chunk.get("sections", []):
            sy = int(sec["Y"])
            by = sy << 4
            if bbox is not None:
                if by + 15 < bbox[1] or by > bbox[4]:
                    continue
            bs = sec["block_states"]
            pal: List[str] = []
            for e in bs["palette"]:
                if isinstance(e, str):
                    pal.append(format_blockstate(e, None, namespace=True))
                elif "id" in e:
                    pal.append(format_blockstate(e["id"], e.get("properties"), namespace=True))
                else:
                    pal.append(format_blockstate(e["Name"], e.get("Properties"), namespace=True))
            if len(pal) == 1:
                if pal[0] == AIR:
                    continue
                vals = [0] * 4096
            else:
                bits = max(4, math.ceil(math.log2(len(pal))))
                vals = _unpack_non_spanning_longs(bs["data"], 4096, bits)
            for idx, pid in enumerate(vals):
                st = pal[pid]
                if st == AIR:
                    continue
                ly = idx >> 8
                lz = (idx >> 4) & 15
                lx = idx & 15
                wx, wy, wz = bx + lx, by + ly, bz + lz
                if bbox is None or (bbox[0] <= wx <= bbox[3] and bbox[1] <= wy <= bbox[4] and bbox[2] <= wz <= bbox[5]):
                    voxels[(wx, wy, wz)] = st
        chunks_read += 1
    return chunks_read, voxels


# =====================================================================
# True Voxel-for-Voxel SHA-256 Round-Trip Verifier
# =====================================================================
def _hash_voxel_dict(voxels: Dict[Tuple[int, int, int], str], origin: Tuple[int, int, int] = (0, 0, 0)) -> Tuple[str, int]:
    ox, oy, oz = origin
    items = [(y - oy, z - oz, x - ox, st) for (x, y, z), st in voxels.items() if st != AIR]
    items.sort()
    h = hashlib.sha256()
    for ry, rz, rx, st in items:
        h.update(f"{rx},{ry},{rz}:{st}\n".encode("utf-8"))
    return h.hexdigest(), len(items)


def verify_export_roundtrip(
    world: SparseWorld,
    path: str | Path,
    fmt: str,
    bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
) -> Dict[str, Any]:
    """Verify exact voxel-for-voxel SHA-256 parity and zero dead palette entries.

    Note: If `block_renames` or version downgrading altered block names during
    export, this compares directly against `world` (unrenamed states).
    """
    bb = bbox or world.active_bbox()
    if bb is None:
        return {"ok": True, "format": fmt, "reason": "empty_world"}
    expected_hash, expected_count = world.voxel_sha256(bb)
    dead_palette = 0

    if fmt == "sponge_v3":
        _, pal, voxels = load_sponge_v3(path)
        used = set(voxels.values()) | {AIR}
        dead_palette = sum(1 for st in pal if st not in used)
        actual_hash, actual_count = _hash_voxel_dict(voxels)
    elif fmt == "sponge_v2":
        _, pal, voxels = load_sponge_v2(path)
        used = set(voxels.values()) | {AIR}
        dead_palette = sum(1 for st in pal if st not in used)
        actual_hash, actual_count = _hash_voxel_dict(voxels)
    elif fmt == "litematic":
        _, pal, voxels = load_litematic(path)
        used = set(voxels.values()) | {AIR}
        dead_palette = sum(1 for st in pal if st not in used)
        actual_hash, actual_count = _hash_voxel_dict(voxels)
    elif fmt == "vanilla_nbt":
        _, pal, voxels = load_vanilla_nbt(path)
        used = set(voxels.values())
        dead_palette = sum(1 for st in pal if st not in used)
        actual_hash, actual_count = _hash_voxel_dict(voxels)
    elif fmt == "anvil_mca":
        # path is either world_dir or single .mca file
        p = Path(path)
        voxels = {}
        if p.is_dir():
            mcas = sorted(p.rglob("*.mca"))
            for mp in mcas:
                _, part = load_anvil_region_voxels(mp, bbox=bb)
                voxels.update(part)
        else:
            _, voxels = load_anvil_region_voxels(p, bbox=bb)
        actual_hash, actual_count = _hash_voxel_dict(voxels, origin=(bb[0], bb[1], bb[2]))
    else:
        raise ValueError(f"Unsupported format for round-trip verify: {fmt}")

    ok = (expected_hash == actual_hash) and (expected_count == actual_count) and (dead_palette == 0)
    return {
        "ok": ok,
        "format": fmt,
        "expected_sha256": expected_hash,
        "actual_sha256": actual_hash,
        "expected_non_air": expected_count,
        "actual_non_air": actual_count,
        "dead_palette_entries": dead_palette,
    }


def import_schematic(
    world: SparseWorld,
    path: str | Path,
    origin: Tuple[int, int, int] = (0, 0, 0),
    yaw_deg: float = 0.0,
    skip_air: bool = True,
) -> Dict[str, Any]:
    """Auto-detect and import a .schem (v2/v3), .litematic, or .nbt schematic into world."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".schem":
        _, root = nbt_loads(gzip.decompress(p.read_bytes()))
        schem = root.get("Schematic", root)
        ver = schem.get("Version")
        if ver is not None and int(ver) == 3:
            fmt = "sponge_v3"
            size, _, voxels = load_sponge_v3(p)
        else:
            fmt = "sponge_v2"
            size, _, voxels = load_sponge_v2(p)
    elif ext == ".litematic":
        fmt = "litematic"
        size, _, voxels = load_litematic(p)
    elif ext == ".nbt":
        fmt = "vanilla_nbt"
        size, _, voxels = load_vanilla_nbt(p)
    else:
        raise ValueError(f"Unsupported schematic format for {p.name!r}; expected .schem, .litematic, or .nbt")

    ox, oy, oz = int(origin[0]), int(origin[1]), int(origin[2])
    yaw = float(yaw_deg)
    if abs(yaw % 360.0) < 1e-3:
        count = 0
        for (rx, ry, rz), st in voxels.items():
            if skip_air and st == AIR:
                continue
            world.set(ox + rx, oy + ry, oz + rz, st)
            count += 1
    else:
        from .architecture import OrientedBuilder

        builder = OrientedBuilder(origin=(ox, oy, oz), yaw_deg=yaw)
        for (rx, ry, rz), st in voxels.items():
            if skip_air and st == AIR:
                continue
            builder.set(rx, ry, rz, st)
        count = builder.commit(world, add_foundation_skirt=False)

    return {
        "path": str(p),
        "detected_format": fmt,
        "size": list(size),
        "voxels_placed": count,
        "origin": [ox, oy, oz],
        "yaw_deg": yaw,
    }
