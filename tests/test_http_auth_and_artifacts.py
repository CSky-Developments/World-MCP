"""Unit tests for World-MCP HTTP hardening: /health, Bearer auth, artifacts, and LRU eviction."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient

from world_mcp import server
from world_mcp.registry import get_registry


class TestHttpAuthAndArtifacts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.exports_dir = Path(self._tmp.name) / "exports"
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.secret_file = Path(self._tmp.name) / "secret.txt"
        self.secret_file.write_text("top-secret", encoding="utf-8")

        with server._WORLDS_LOCK:
            server._WORLDS.clear()
            server._ACTIVE_WORLD = None

        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "WORLD_MCP_BEARER_TOKEN": "test-secret-token",
                "WORLD_MCP_EXPORTS_DIR": str(self.exports_dir),
                "WORLD_MCP_MAX_WORLDS": "3",
                "WORLD_MCP_PUBLIC_BASE_URL": "",
            },
            clear=False,
        )
        self._env_patch.start()
        self.app = server.build_http_app()
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._env_patch.stop()
        with server._WORLDS_LOCK:
            server._WORLDS.clear()
            server._ACTIVE_WORLD = None
        self._tmp.cleanup()

    def test_health_is_public_and_reports_world_count(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {"ok": True, "service": "world-mcp", "worlds": 0},
        )
        server.world_create(name="health_w1", size_x=32, size_y=32, size_z=32)
        resp2 = self.client.get("/health")
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["worlds"], 1)

    def test_bearer_auth_enforced_on_mcp_and_artifacts(self) -> None:
        # Missing token -> 401
        r_mcp = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(r_mcp.status_code, 401)
        self.assertIn("Bearer", r_mcp.headers.get("www-authenticate", ""))

        r_art = self.client.get("/artifacts/missing.schem")
        self.assertEqual(r_art.status_code, 401)

        # Wrong token -> 401
        bad_headers = {"Authorization": "Bearer wrong-token"}
        self.assertEqual(self.client.get("/artifacts/missing.schem", headers=bad_headers).status_code, 401)
        self.assertEqual(self.client.post("/mcp", headers=bad_headers, json={}).status_code, 401)

        # Non-Bearer scheme -> 401
        self.assertEqual(
            self.client.get("/artifacts/missing.schem", headers={"Authorization": "Basic abc"}).status_code,
            401,
        )

        # Valid token passes auth (missing artifact returns 404, not 401)
        good_headers = {"Authorization": "Bearer test-secret-token"}
        self.assertEqual(self.client.get("/artifacts/missing.schem", headers=good_headers).status_code, 404)

    def test_artifact_download_and_traversal_containment(self) -> None:
        sub = self.exports_dir / "demo"
        sub.mkdir(parents=True, exist_ok=True)
        artifact = sub / "map.schem"
        artifact.write_bytes(b"\x1f\x8btest-schematic")
        good_headers = {"Authorization": "Bearer test-secret-token"}

        # Valid download works
        r_ok = self.client.get("/artifacts/demo/map.schem", headers=good_headers)
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.content, b"\x1f\x8btest-schematic")

        # Encoded traversal blocked
        r_enc = self.client.get("/artifacts/..%2fsecret.txt", headers=good_headers)
        self.assertIn(r_enc.status_code, (403, 404))

        # Direct resolver check covers edge cases
        for bad in ("../secret.txt", "demo/../../secret.txt", "/etc/passwd", "C:\\Windows\\win.ini", "a\x00b"):
            path_obj, err = server._resolve_artifact_path(bad, self.exports_dir)
            self.assertIsNone(path_obj, f"Should reject traversal path: {bad}")
            self.assertEqual(err, "forbidden", f"Expected forbidden for {bad}")

        # Export & render inside exports_dir expose artifact_url metadata
        server.world_create(name="art_world", size_x=32, size_y=32, size_z=32)
        server.generate_terrain(seed=3, base_y=12, water_level=10, ridge_height=6.0, erosion_iters=1)
        exp_path = self.exports_dir / "art_world.schem"
        exp_res = server.export_world(str(exp_path), fmt="sponge_v3", bbox=[8, 8, 8, 24, 24, 24], verify=True)
        self.assertEqual(exp_res["artifact_path"], "art_world.schem")
        self.assertEqual(exp_res["artifact_url"], "/artifacts/art_world.schem")
        r_exp = self.client.get(exp_res["artifact_url"], headers=good_headers)
        self.assertEqual(r_exp.status_code, 200)
        self.assertEqual(r_exp.content, exp_path.read_bytes())

        ren_res = server.render_views(str(self.exports_dir / "renders"), focus_bbox=[8, 8, 8, 24, 24, 24])
        self.assertEqual(ren_res["artifact_urls"]["topdown"], "/artifacts/renders/topdown.png")
        r_png = self.client.get(ren_res["artifact_urls"]["topdown"], headers=good_headers)
        self.assertEqual(r_png.status_code, 200)
        self.assertEqual(r_png.headers.get("content-type"), "image/png")

    def test_lru_world_eviction(self) -> None:
        server.world_create(name="w1", size_x=16, size_y=16, size_z=16)
        server.world_create(name="w2", size_x=16, size_y=16, size_z=16)
        server.world_create(name="w3", size_x=16, size_y=16, size_z=16)
        self.assertEqual(server.get_world_ids(), ["w1", "w2", "w3"])

        # Access w1 so w2 becomes least-recently used
        server.world_summary(world_id="w1")
        self.assertEqual(server.get_world_ids(), ["w2", "w3", "w1"])

        # Creating w4 must evict w2 (LRU), keeping w3, w1, w4
        res = server.world_create(name="w4", size_x=16, size_y=16, size_z=16)
        self.assertEqual(res.get("evicted_worlds"), ["w2"])
        self.assertEqual(server.get_world_ids(), ["w3", "w1", "w4"])
        with self.assertRaises(ValueError):
            server.world_summary(world_id="w2")

    def test_registry_cache_loads_without_mc_jar(self) -> None:
        with mock.patch("world_mcp.registry._find_mc_jar", return_value=None):
            reg = get_registry(force_rebuild=False)
            self.assertNotEqual(reg.source_version, "fallback")
            self.assertGreater(len(reg), 1000)


if __name__ == "__main__":
    unittest.main()
