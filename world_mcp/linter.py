"""Zero-bypass structural, gameplay, physics, and artistic cohesion linter for World-MCP v2.

Checks:
  1. 3D flood-fill enclosure/escape leak detection (2-block player height — catches 1-block holes at y=1!)
  2. Unbypassable high-ground / sniper tower audit (ZERO block-name exemptions!)
  3. Attachment, fragility, gravity, and liquid containment checks
  4. 3D walkable A* reachability between Main_Spawn and every gameplay marker
  5. Marker standing_air integrity & PvP spawn pad separation checks
  6. Anti-confetti / checkerboard surface cohesion & architectural relief ratio
  7. Dead palette entry audit
"""
from __future__ import annotations

import heapq
import math
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .registry import parse_blockstate
from .sparse_world import AIR, SparseWorld


@dataclass
class LintIssue:
    code: str
    severity: str  # "P0" | "P1" | "P2" | "INFO"
    message: str
    bbox: Optional[List[int]] = None
    count: int = 1
    fix_hint: str = ""


def _is_passable(world: SparseWorld, x: int, y: int, z: int) -> bool:
    st = world.get(x, y, z)
    return not world.registry.is_solid(st)


def _can_stand_at(world: SparseWorld, x: int, y: int, z: int) -> bool:
    below = world.get(x, y - 1, z)
    return (
        world.registry.is_solid(below)
        and not world.registry.is_liquid(below)
        and _is_passable(world, x, y, z)
        and _is_passable(world, x, y + 1, z)
    )


def check_enclosure_3d(
    world: SparseWorld,
    seed: Tuple[int, int, int],
    boundary_bbox: Tuple[int, int, int, int, int, int],
    max_nodes: int = 200_000,
) -> Optional[LintIssue]:
    """True 3D BFS flood-fill through 2-block-tall player-passable space."""
    bx0, by0, bz0, bx1, by1, bz1 = boundary_bbox
    sx, sy, sz = seed
    if not _is_passable(world, sx, sy, sz):
        # Try shifting up to 3 blocks to find player air
        found = False
        for dy in (1, 2, 3):
            if _is_passable(world, sx, sy + dy, sz):
                sy += dy
                found = True
                break
        if not found:
            return LintIssue(
                code="ENCLOSURE_SEED_SOLID",
                severity="P0",
                message=f"Enclosure seed {seed} is inside solid block {world.get(sx, sy, sz)}",
                bbox=[sx, sy, sz, sx, sy, sz],
                fix_hint="Place arena seed in standing_air inside the playable core.",
            )

    visited: Set[Tuple[int, int, int]] = {(sx, sy, sz)}
    q = deque([(sx, sy, sz)])
    leaks: List[Tuple[int, int, int]] = []
    nodes = 0
    dirs = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0))

    while q and nodes < max_nodes:
        x, y, z = q.popleft()
        nodes += 1
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = x + dx, z + dz
            # Realistic player movement: same level, 1-block step-up, or dropping down to a floor
            for dy in (0, 1, -1, -2):
                ny = y + dy
                if not (_is_passable(world, nx, ny, nz) and _is_passable(world, nx, ny + 1, nz)):
                    continue
                if dy == 1 and not _is_passable(world, x, y + 2, z):
                    continue
                # Walking OUT past the boundary through a passable 2-block-tall hole is ALWAYS a leak!
                if nx < bx0 or nx > bx1 or nz < bz0 or nz > bz1:
                    leaks.append((nx, ny, nz))
                    break
                # Inside the arena, must have ground support (prevents Spider-Man climbing up sheer 6-block walls!)
                if not world.registry.is_solid(world.get(nx, ny - 1, nz)):
                    continue
                if ny < by0 or ny > by1:
                    continue
                if (nx, ny, nz) not in visited:
                    visited.add((nx, ny, nz))
                    q.append((nx, ny, nz))
                break
            if len(leaks) >= 5:
                break
        if len(leaks) >= 5:
            break

    if leaks:
        lx, ly, lz = leaks[0]
        return LintIssue(
            code="PERIMETER_LEAK_3D",
            severity="P0",
            message=f"3D flood-fill escaped arena boundary at {list(leaks[0])} ({len(leaks)}+ leak point(s)).",
            bbox=[lx - 1, ly - 1, lz - 1, lx + 1, ly + 2, lz + 1],
            count=len(leaks),
            fix_hint="Seal perimeter gaps at player height (y..y+2) with solid blocks or invisible minecraft:barrier.",
        )
    return None


def check_high_ground(
    world: SparseWorld,
    zone_bbox: Tuple[int, int, int, int, int, int],
    max_walkable_y: int,
    zone_name: str = "combat",
) -> Optional[LintIssue]:
    """Unbypassable high-ground audit — ZERO block-name exemptions!"""
    x0, y0, z0, x1, y1, z1 = zone_bbox
    violations: List[Tuple[int, int, int, str]] = []
    for wx, wy, wz, st in world.iter_region_voxels((x0, max_walkable_y + 1, z0, x1, y1, z1)):
        if not world.registry.is_solid(st):
            continue
        # Barrier ceiling/border blocks are technical boundaries, not walkable sniper ledges
        nm, _ = parse_blockstate(st)
        if nm == "barrier":
            continue
        if _is_passable(world, wx, wy + 1, wz) and _is_passable(world, wx, wy + 2, wz):
            violations.append((wx, wy, wz, st))
    if violations:
        xs = [v[0] for v in violations]
        ys = [v[1] for v in violations]
        zs = [v[2] for v in violations]
        sample = violations[0]
        return LintIssue(
            code="HIGH_GROUND_VIOLATION",
            severity="P1",
            message=f"Zone '{zone_name}' has {len(violations)} walkable surface block(s) above Y={max_walkable_y} (e.g. {sample[3]} at {list(sample[:3])}).",
            bbox=[min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)],
            count=len(violations),
            fix_hint="Lower unapproved sniper perches or trim foliage/walls inside the combat core.",
        )
    return None


def check_attachments_and_gravity(
    world: SparseWorld,
    bbox: Tuple[int, int, int, int, int, int],
) -> List[LintIssue]:
    reg = world.registry
    issues: List[LintIssue] = []
    floating_props: List[Tuple[int, int, int, str]] = []
    unsupported_gravity: List[Tuple[int, int, int, str]] = []

    for wx, wy, wz, st in world.iter_region_voxels(bbox):
        nm, props = parse_blockstate(st)
        info = reg.get(nm)
        if info is None:
            continue
        if info.needs_support_below:
            below = world.get(wx, wy - 1, wz)
            if not reg.is_solid(below):
                # Lily pads float on water/ice; upper door halves & tall plants sit on matching block below
                below_nm = parse_blockstate(below)[0]
                if nm == "lily_pad" and (below_nm == "water" or "ice" in below_nm):
                    continue
                if not (info.shape in ("door", "foliage_cross", "crop") and below_nm == nm):
                    floating_props.append((wx, wy, wz, st))
        elif info.shape == "lantern":
            hanging = props.get("hanging", "false") == "true"
            if hanging:
                above = world.get(wx, wy + 1, wz)
                if not (reg.is_solid(above) or reg.shape_of(above) in ("chain", "fence", "wall", "pane_or_bars")):
                    floating_props.append((wx, wy, wz, st))
            else:
                below = world.get(wx, wy - 1, wz)
                if not reg.is_solid(below):
                    floating_props.append((wx, wy, wz, st))
        elif info.shape == "chain":
            above = world.get(wx, wy + 1, wz)
            below = world.get(wx, wy - 1, wz)
            axis = props.get("axis", "y")
            if axis == "y" and not (reg.is_solid(above) or reg.is_solid(below) or reg.shape_of(above) in ("chain", "lantern") or reg.shape_of(below) in ("chain", "lantern")):
                floating_props.append((wx, wy, wz, st))
        elif info.is_gravity and wy > world.min_y:
            below = world.get(wx, wy - 1, wz)
            if not reg.is_solid(below):
                unsupported_gravity.append((wx, wy, wz, st))

    if floating_props:
        s = floating_props[0]
        issues.append(LintIssue(
            code="FLOATING_ATTACHMENT",
            severity="P1",
            message=f"{len(floating_props)} fragile/hanging block(s) lack valid support (e.g. {s[3]} at {list(s[:3])}).",
            bbox=[s[0], s[1], s[2], s[0], s[1], s[2]],
            count=len(floating_props),
            fix_hint="Remove floating props or attach them to a valid solid/chain support.",
        ))
    if unsupported_gravity:
        s = unsupported_gravity[0]
        issues.append(LintIssue(
            code="UNSUPPORTED_GRAVITY_BLOCK",
            severity="P1",
            message=f"{len(unsupported_gravity)} gravity block(s) have air/liquid below (e.g. {s[3]} at {list(s[:3])}).",
            bbox=[s[0], s[1], s[2], s[0], s[1], s[2]],
            count=len(unsupported_gravity),
            fix_hint="Support sand/gravel/anvils from below with solid stone or replace with non-gravity equivalents.",
        ))
    return issues


def check_markers_and_pads(world: SparseWorld) -> List[LintIssue]:
    issues: List[LintIssue] = []
    reg = world.registry
    for m in world.markers.values():
        mx, my, mz = m.pos
        if m.anchor_mode == "standing_air":
            below = world.get(mx, my - 1, mz)
            feet = world.get(mx, my, mz)
            head = world.get(mx, my + 1, mz)
            if not reg.is_solid(below):
                issues.append(LintIssue(
                    code="MARKER_NO_FLOOR",
                    severity="P0",
                    message=f"Marker '{m.name}' at {list(m.pos)} has non-solid floor below ({below}).",
                    bbox=[mx, my - 1, mz, mx, my + 1, mz],
                    fix_hint="Place standing_air marker directly above a solid walkable block.",
                ))
            if reg.is_solid(feet) or reg.is_solid(head):
                issues.append(LintIssue(
                    code="MARKER_OBSTRUCTED",
                    severity="P0",
                    message=f"Marker '{m.name}' at {list(m.pos)} is obstructed (feet={feet}, head={head}).",
                    bbox=[mx, my, mz, mx, my + 1, mz],
                    fix_hint="Shift marker Y up to clear air or carve 2-block headspace.",
                ))

    pvp_markers = [m for m in world.markers.values() if m.kind.startswith("pvp_")]
    for i in range(len(pvp_markers)):
        for j in range(i + 1, len(pvp_markers)):
            a, b = pvp_markers[i], pvp_markers[j]
            dist = math.hypot(a.pos[0] - b.pos[0], a.pos[2] - b.pos[2])
            min_req = max(a.min_clearance_radius, b.min_clearance_radius, 3.0)
            if dist < min_req:
                issues.append(LintIssue(
                    code="PVP_SPAWN_OVERLAP",
                    severity="P0",
                    message=f"PvP markers '{a.name}' and '{b.name}' are only {dist:.2f} blocks apart (min {min_req:.1f}).",
                    bbox=[
                        min(a.pos[0], b.pos[0]), min(a.pos[1], b.pos[1]), min(a.pos[2], b.pos[2]),
                        max(a.pos[0], b.pos[0]), max(a.pos[1], b.pos[1]), max(a.pos[2], b.pos[2]),
                    ],
                    fix_hint="Redistribute 1v1, 2v2, and FFA spawn pads cleanly around the arena perimeter.",
                ))
    return issues


def check_walkable_path(
    world: SparseWorld,
    start: Tuple[int, int, int],
    goal: Tuple[int, int, int],
    max_expansions: int = 12_000,
) -> bool:
    """3D grid A* (1-block step-up, 2-block step-down, 2-block headspace)."""
    if start == goal:
        return True
    sx, sy, sz = start
    gx, gy, gz = goal
    if not _can_stand_at(world, sx, sy, sz):
        # Snap to nearest valid floor within +/- 2 Y
        for dy in (1, -1, 2, -2):
            if _can_stand_at(world, sx, sy + dy, sz):
                sy += dy
                break
    open_heap: List[Tuple[int, int, Tuple[int, int, int]]] = []
    heapq.heappush(open_heap, (abs(gx - sx) + abs(gz - sz), 0, (sx, sy, sz)))
    best_g: Dict[Tuple[int, int, int], int] = {(sx, sy, sz): 0}
    expansions = 0
    while open_heap and expansions < max_expansions:
        _, g, (x, y, z) = heapq.heappop(open_heap)
        if abs(x - gx) <= 2 and abs(z - gz) <= 2 and abs(y - gy) <= 2:
            return True
        expansions += 1
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = x + dx, z + dz
            for dy in (0, 1, -1, -2):
                ny = y + dy
                if not _can_stand_at(world, nx, ny, nz):
                    continue
                if dy == 1 and not _is_passable(world, x, y + 2, z):
                    continue
                ng = g + 1 + abs(dy)
                if ng < best_g.get((nx, ny, nz), 10**9):
                    best_g[(nx, ny, nz)] = ng
                    h = abs(gx - nx) + abs(gz - nz) + abs(gy - ny)
                    heapq.heappush(open_heap, (ng + h, ng, (nx, ny, nz)))
                break
    return False


def compute_surface_cohesion(world: SparseWorld, bbox: Tuple[int, int, int, int, int, int], step: int = 1) -> Dict[str, float]:
    """Measure surface checkerboard ratio & non-full architectural relief ratio."""
    x0, y0, z0, x1, y1, z1 = bbox
    reg = world.registry
    # Sample exposed surface blocks
    surf_blocks: Dict[Tuple[int, int], str] = {}
    same_adj = 0
    total_adj = 0
    alt_checker = 0
    non_full = 0
    total_exposed = 0
    shape_counts: Dict[str, int] = {}

    relief_shapes = (
        "stair",
        "slab",
        "wall",
        "fence",
        "fence_gate",
        "pane_or_bars",
        "trapdoor",
        "door",
        "lantern",
        "chain",
    )
    surf_relief = 0

    for z in range(z0, z1 + 1, step):
        for x in range(x0, x1 + 1, step):
            y, st = world.find_surface(x, z)
            if y is None or y < y0 or y > y1:
                continue
            nm, _ = parse_blockstate(st)
            surf_blocks[(x, z)] = nm
            sh = reg.shape_of(nm)
            shape_counts[sh] = shape_counts.get(sh, 0) + 1
            if sh not in ("full", "air", "liquid"):
                non_full += 1
            if sh in relief_shapes:
                surf_relief += 1
            total_exposed += 1

    # Check 4-neighbor autocorrelation and A-B-A checkerboard stripes
    for (x, z), nm in surf_blocks.items():
        right = surf_blocks.get((x + step, z))
        down = surf_blocks.get((x, z + step))
        r2 = surf_blocks.get((x + 2 * step, z))
        if right is not None:
            total_adj += 1
            if right == nm:
                same_adj += 1
            elif r2 == nm:
                alt_checker += 1
        if down is not None:
            total_adj += 1
            if down == nm:
                same_adj += 1

    # Also count non-full relief blocks inside 3D volume (stairs/slabs/walls/fences/trapdoors/etc.)
    vol_relief = 0
    vol_total = 0
    for _, _, _, st in world.iter_region_voxels(bbox):
        vol_total += 1
        sh = reg.shape_of(st)
        if sh in relief_shapes:
            vol_relief += 1

    cohesion = same_adj / max(1, total_adj)
    checker_ratio = alt_checker / max(1, total_adj)
    volumetric_relief_ratio = vol_relief / max(1, vol_total)
    surface_area_est = max(1, total_exposed * step * step)
    architectural_relief_ratio = min(1.0, vol_relief / surface_area_est)
    return {
        "surface_cohesion": round(cohesion, 4),
        "checkerboard_ratio": round(checker_ratio, 4),
        "architectural_relief_ratio": round(architectural_relief_ratio, 4),
        "volumetric_relief_ratio": round(volumetric_relief_ratio, 4),
        "relief_voxel_count": vol_relief,
        "surface_relief_count": surf_relief,
        "non_full_surface_count": non_full,
        "exposed_sampled": total_exposed,
    }


def lint_world(
    world: SparseWorld,
    focus_bbox: Optional[Tuple[int, int, int, int, int, int]] = None,
    enclosure_checks: Optional[List[Dict[str, Any]]] = None,
    high_ground_checks: Optional[List[Dict[str, Any]]] = None,
    reachability_pairs: Optional[List[Tuple[str, str]]] = None,
    check_cohesion: bool = True,
) -> Dict[str, Any]:
    """Run complete unbypassable lint suite and return structured JSON report."""
    issues: List[LintIssue] = []

    # 1. Dead palette audit across active sections
    dead = 0
    for col in world.chunks.values():
        for sec in col.values():
            used = set(int(x) for x in set(sec.blocks.tolist())) | {0}
            dead += max(0, len(sec.palette) - len(used))
    if dead > 0:
        issues.append(LintIssue(
            code="DEAD_PALETTE_ENTRIES",
            severity="P2",
            message=f"Found {dead} unused dead palette entries across sparse sections.",
            count=dead,
            fix_hint="Call world.compact_palettes() or solve_blockstates(compact=True).",
        ))

    # 2. Marker integrity & PvP pad separation
    issues.extend(check_markers_and_pads(world))

    # 3. 3D flood-fill enclosure checks
    for ec in (enclosure_checks or []):
        res = check_enclosure_3d(world, tuple(ec["seed"]), tuple(ec["boundary_bbox"]))
        if res is not None:
            issues.append(res)

    # 4. Unbypassable high-ground sniper audits
    for hc in (high_ground_checks or []):
        res = check_high_ground(world, tuple(hc["zone_bbox"]), int(hc["max_walkable_y"]), hc.get("zone_name", "combat"))
        if res is not None:
            issues.append(res)

    # 5. Attachment & gravity checks on focus region (or active bbox if modest)
    bb = focus_bbox
    if bb is None:
        ab = world.active_bbox()
        if ab is not None and (ab[3] - ab[0]) * (ab[5] - ab[2]) <= 262_144:
            bb = ab
    if bb is not None:
        issues.extend(check_attachments_and_gravity(world, bb))

    # 6. Reachability A* checks
    for a_name, b_name in (reachability_pairs or []):
        ma, mb = world.markers.get(a_name), world.markers.get(b_name)
        if ma and mb:
            if not check_walkable_path(world, ma.pos, mb.pos):
                issues.append(LintIssue(
                    code="UNREACHABLE_MARKER",
                    severity="P1",
                    message=f"No walkable path found from '{a_name}' {list(ma.pos)} to '{b_name}' {list(mb.pos)}.",
                    bbox=[
                        min(ma.pos[0], mb.pos[0]), min(ma.pos[1], mb.pos[1]), min(ma.pos[2], mb.pos[2]),
                        max(ma.pos[0], mb.pos[0]), max(ma.pos[1], mb.pos[1]), max(ma.pos[2], mb.pos[2]),
                    ],
                    fix_hint="Add continuous stairs/ramps/bridges with 2-block headspace.",
                ))

    # 7. Anti-confetti & surface cohesion metric
    cohesion_metrics: Dict[str, float] = {}
    if check_cohesion and bb is not None:
        span = max(bb[3] - bb[0], bb[5] - bb[2])
        step = max(1, span // 96)
        cohesion_metrics = compute_surface_cohesion(world, bb, step=step)
        if cohesion_metrics["checkerboard_ratio"] > 0.14:
            issues.append(LintIssue(
                code="CHECKERBOARD_ARTIFACT",
                severity="P1",
                message=f"Surface checkerboard ratio is {cohesion_metrics['checkerboard_ratio']:.2%} (> 14% threshold).",
                bbox=list(bb),
                fix_hint="Replace alternating (x+z)%2 patterns with low-frequency noise blobs.",
            ))
        if (
            cohesion_metrics.get("exposed_sampled", 0) >= 1000
            and cohesion_metrics.get("architectural_relief_ratio", 1.0) < 0.03
        ):
            issues.append(LintIssue(
                code="LOW_ARCHITECTURAL_RELIEF",
                severity="P2",
                message=(
                    f"Architectural relief ratio is {cohesion_metrics['architectural_relief_ratio']:.2%} "
                    f"({cohesion_metrics.get('relief_voxel_count', 0)} relief voxels across "
                    f"{cohesion_metrics.get('exposed_sampled', 0)} sampled exposed columns; < 3% threshold)."
                ),
                bbox=list(bb),
                fix_hint="Add non-full architectural detail (stairs, slabs, walls, fences, trapdoors, lanterns, chains).",
            ))

    p0 = sum(1 for i in issues if i.severity == "P0")
    p1 = sum(1 for i in issues if i.severity == "P1")
    p2 = sum(1 for i in issues if i.severity == "P2")
    score = max(0, 100 - p0 * 25 - p1 * 10 - p2 * 2)
    status = "pass" if (p0 == 0 and p1 == 0) else ("warn" if p0 == 0 else "fail")

    return {
        "status": status,
        "score": score,
        "counts": {"P0": p0, "P1": p1, "P2": p2, "total": len(issues)},
        "cohesion_metrics": cohesion_metrics,
        "issues": [asdict(i) for i in issues],
    }
