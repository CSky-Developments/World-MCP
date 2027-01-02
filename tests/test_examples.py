"""Subprocess smoke tests verifying all runnable scripts under examples/."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from typing import Tuple

ROOT = Path(__file__).resolve().parent.parent


class TestRunnableExamples(unittest.TestCase):
    def _run_example(self, rel_script: str, expected_outputs: Tuple[str, ...]) -> None:
        script_path = ROOT / rel_script
        self.assertTrue(script_path.exists(), f"Missing example script: {script_path}")
        proc = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(ROOT),
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, f"{rel_script} failed (rc={proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
        for rel_out in expected_outputs:
            out_p = ROOT / rel_out
            self.assertTrue(out_p.exists(), f"Expected export not found: {out_p}")
            self.assertGreater(out_p.stat().st_size, 0, f"Export file is empty: {out_p}")

    def test_medieval_hamlet(self) -> None:
        self._run_example("examples/medieval_hamlet.py", ("exports/examples/medieval_hamlet_v2.schem",))

    def test_floating_sanctuary(self) -> None:
        self._run_example(
            "examples/floating_sanctuary.py",
            (
                "exports/examples/sky_sanctuary_v2.schem",
                "exports/examples/sky_sanctuary_v3.schem",
            ),
        )

    def test_mcp_client_workflow(self) -> None:
        self._run_example("examples/mcp_client_workflow.py", ("exports/examples/mcp_workflow_v2.schem",))


if __name__ == "__main__":
    unittest.main()
