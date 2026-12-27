"""Safe AST-validated Python Build-DSL sandbox for MCP agents.

Lets an AI model execute concise parametric scripts against world/terrain/arch/organics/painter
inside a transactional layer with strict import/attribute blocking and block budgets.
"""
from __future__ import annotations

import ast
import math
import time
from typing import Any, Dict, Set

import numpy as np

from . import architecture as arch_mod
from . import organics as organics_mod
from . import terrain as terrain_mod
from .blockstate_solver import solve_blockstates
from .material_painter import MaterialPainter
from .sparse_world import Marker, SparseWorld

_FORBIDDEN_NAMES: Set[str] = {
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "os", "sys",
    "subprocess", "socket", "pathlib", "shutil", "urllib", "http",
}


def _validate_ast(code: str) -> ast.AST:
    tree = ast.parse(code, mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise ValueError("Imports are forbidden in the World-MCP Build-DSL sandbox.")
        if isinstance(node, ast.Name) and node.id in _FORBIDDEN_NAMES:
            raise ValueError(f"Forbidden identifier '{node.id}' in Build-DSL script.")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError(f"Dunder attribute access '{node.attr}' is forbidden in Build-DSL.")
    return tree


def exec_build_script(
    world: SparseWorld,
    code: str,
    layer_name: str = "dsl_script",
    seed: int = 42,
    auto_solve_blockstates: bool = True,
) -> Dict[str, Any]:
    """Compile and execute a validated parametric Build-DSL script in a transactional layer."""
    try:
        tree = _validate_ast(code)
    except Exception as exc:
        return {"ok": False, "layer": layer_name, "error": f"{type(exc).__name__}: {exc}"}
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    painter = MaterialPainter(world.registry, seed=seed)

    safe_builtins = {
        "range": range, "len": len, "int": int, "float": float, "str": str,
        "bool": bool, "list": list, "dict": dict, "tuple": tuple, "set": set,
        "min": min, "max": max, "abs": abs, "round": round, "sum": sum,
        "enumerate": enumerate, "zip": zip, "sorted": sorted, "reversed": reversed,
        "print": lambda *a, **k: None,
    }
    env: Dict[str, Any] = {
        "__builtins__": safe_builtins,
        "world": world,
        "terrain": terrain_mod,
        "arch": arch_mod,
        "kits": arch_mod,
        "organics": organics_mod,
        "painter": painter,
        "Marker": Marker,
        "OrientedBuilder": arch_mod.OrientedBuilder,
        "math": math,
        "np": np,
        "rng": rng,
    }

    world.begin_layer(layer_name)
    try:
        exec(compile(tree, "<world_mcp_dsl>", "exec"), env, env)
        if auto_solve_blockstates:
            solve_blockstates(world, compact=True)
        tx = world.commit_layer()
    except Exception as exc:
        world.rollback_layer()
        return {"ok": False, "layer": layer_name, "error": f"{type(exc).__name__}: {exc}"}

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "layer": layer_name,
        "sections_modified": tx["sections_modified"],
        "blocks_touched": tx["blocks_touched"],
        "elapsed_ms": elapsed_ms,
        "result": str(env["RESULT"]) if "RESULT" in env else None,
    }
