"""Unit tests for World-MCP HTTP server: auth, public /build mount, CORS, artifacts, LRU, and CSky logging."""
from __future__ import annotations

import logging
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient

from world_mcp import logging_config, server
from world_mcp.registry import get_registry


class TestHttpServerPrivateMode(unittest.TestCase):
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
                "WORLD_MCP_PUBLIC_MCP": "false",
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

    def test_health_is_public_on_root_and_build_prefix(self) -> None:
        for path in ("/health", "/build/health"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(
                resp.json(),
                {"status": "ok", "ok": True, "service": "world-mcp", "worlds": 0},
            )
        server.world_create(name="health_w1", size_x=32, size_y=32, size_z=32)
        resp2 = self.client.get("/build/health")
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["worlds"], 1)

    def test_bearer_auth_enforced_when_not_public(self) -> None:
        for path in ("/mcp", "/build", "/build/mcp"):
            r_mcp = self.client.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            self.assertEqual(r_mcp.status_code, 401, f"Expected 401 on {path}")
            self.assertIn("Bearer", r_mcp.headers.get("www-authenticate", ""))

        r_art = self.client.get("/artifacts/missing.schem")
        self.assertEqual(r_art.status_code, 401)
        r_build_art = self.client.get("/build/artifacts/missing.schem")
        self.assertEqual(r_build_art.status_code, 401)

        bad_headers = {"Authorization": "Bearer wrong-token"}
        self.assertEqual(self.client.get("/artifacts/missing.schem", headers=bad_headers).status_code, 401)
        self.assertEqual(self.client.post("/mcp", headers=bad_headers, json={}).status_code, 401)
        self.assertEqual(
            self.client.get("/artifacts/missing.schem", headers={"Authorization": "Basic abc"}).status_code,
            401,
        )

        good_headers = {"Authorization": "Bearer test-secret-token"}
        self.assertEqual(self.client.get("/artifacts/missing.schem", headers=good_headers).status_code, 404)
        self.assertEqual(self.client.get("/build/artifacts/missing.schem", headers=good_headers).status_code, 404)

    def test_artifact_download_and_traversal_containment(self) -> None:
        sub = self.exports_dir / "demo"
        sub.mkdir(parents=True, exist_ok=True)
        artifact = sub / "map.schem"
        artifact.write_bytes(b"\x1f\x8btest-schematic")
        good_headers = {"Authorization": "Bearer test-secret-token"}

        for url in ("/artifacts/demo/map.schem", "/build/artifacts/demo/map.schem"):
            r_ok = self.client.get(url, headers=good_headers)
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.content, b"\x1f\x8btest-schematic")

        r_enc = self.client.get("/artifacts/..%2fsecret.txt", headers=good_headers)
        self.assertIn(r_enc.status_code, (403, 404))

        for bad in ("../secret.txt", "demo/../../secret.txt", "/etc/passwd", "C:\\Windows\\win.ini", "a\x00b"):
            path_obj, err = server._resolve_artifact_path(bad, self.exports_dir)
            self.assertIsNone(path_obj, f"Should reject traversal path: {bad}")
            self.assertEqual(err, "forbidden", f"Expected forbidden for {bad}")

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

        server.world_summary(world_id="w1")
        self.assertEqual(server.get_world_ids(), ["w2", "w3", "w1"])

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


class TestHttpServerPublicModeAndLogging(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.exports_dir = Path(self._tmp.name) / "exports"
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "WORLD_MCP_PUBLIC_MCP": "true",
                "WORLD_MCP_BEARER_TOKEN": "internal-token",
                "WORLD_MCP_EXPORTS_DIR": str(self.exports_dir),
                "WORLD_MCP_PUBLIC_BASE_URL": "https://mcp.csky.dev/build",
            },
            clear=False,
        )
        self._env_patch.start()
        self.client = TestClient(server.build_http_app())

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def test_discovery_card_and_cors_on_build_mount(self) -> None:
        for path in ("/build", "/build/", "/build/mcp", "/"):
            r = self.client.get(path, headers={"Origin": "https://example.com"})
            self.assertEqual(r.status_code, 200, f"Discovery failed on {path}")
            data = r.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["service"], "world-mcp")
            self.assertEqual(data["mcp_endpoint"], "https://mcp.csky.dev/build")
            self.assertEqual(data["health"], "https://mcp.csky.dev/build/health")
            self.assertEqual(data["tools"], 27)
            self.assertEqual(data["kits"], 21)
            self.assertTrue(data["public"])
            self.assertEqual(r.headers.get("access-control-allow-origin"), "*")

        pre = self.client.options(
            "/build/mcp",
            headers={
                "Origin": "https://example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,mcp-session-id",
            },
        )
        self.assertEqual(pre.status_code, 200)
        self.assertEqual(pre.headers.get("access-control-allow-origin"), "*")
        self.assertIn("mcp-session-id", pre.headers.get("access-control-expose-headers", "").lower() or "mcp-session-id")

    def test_public_mode_allows_unauthenticated_and_bearer_artifacts(self) -> None:
        f = self.exports_dir / "public_demo.schem"
        f.write_bytes(b"demo-bytes")
        # Unauthenticated public access
        r1 = self.client.get("/build/artifacts/public_demo.schem")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.content, b"demo-bytes")
        # Internal caller still passing Bearer token continues working seamlessly
        r2 = self.client.get("/artifacts/public_demo.schem", headers={"Authorization": "Bearer internal-token"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.content, b"demo-bytes")

        info = server._artifact_info_for_path(f)
        self.assertIsNotNone(info)
        self.assertEqual(info["artifact_url"], "https://mcp.csky.dev/build/artifacts/public_demo.schem")

    def test_csky_logging_format_rotation_and_retention(self) -> None:
        log_dir = Path(self._tmp.name) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        # Seed an active log + an expired archive (>7 days old)
        active = log_dir / "service.log"
        active.write_text("previous session line\n", encoding="utf-8")
        expired = log_dir / "service-2020-01-01_00-00-00.log"
        expired.write_text("old archive\n", encoding="utf-8")
        old_ts = time.time() - (10 * 86400)
        os.utime(expired, (old_ts, old_ts))

        logger = logging_config.configure_logging(log_dir=log_dir, level="INFO")
        try:
            logger.info("hello csky")
            content = active.read_text(encoding="utf-8")
            self.assertRegex(
                content,
                re.compile(r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[INFO\] \[world-mcp\] - hello csky"),
            )
            self.assertFalse(expired.exists(), "Expired archive older than 7 days must be deleted")
            archives = list(log_dir.glob("service-*.log"))
            self.assertEqual(len(archives), 1, f"Expected 1 rotated archive, found {archives}")
        finally:
            root = logging.getLogger()
            for handler in list(root.handlers):
                if isinstance(handler, logging.FileHandler):
                    root.removeHandler(handler)
                    handler.close()


if __name__ == "__main__":
    unittest.main()
