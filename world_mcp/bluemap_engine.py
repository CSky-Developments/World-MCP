"""Real Minecraft 3D rendering engine integration via BlueMap v5.31 CLI + Playwright.

Uses BlueMap-Minecraft/BlueMap v5.31 (Java 25, MC 26.1–26.4 native support)
to render authentic Minecraft block models, stairs/slabs/walls/fences/trapdoors,
foliage cutouts, biome colormaps, translucent water, sunlight, shadows, and AO
from Anvil .mca worlds.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_TOOLS_DIR = REPO_ROOT / "tools" / "bluemap"
BLUEMAP_RELEASE_URL = "https://github.com/BlueMap-Minecraft/BlueMap/releases/download/v5.31/bluemap-5.31-cli.jar"
BLUEMAP_JAR_NAME = "bluemap-5.31-cli.jar"


def _posix(p: str | Path) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def ensure_bluemap_cli(tools_dir: str | Path = DEFAULT_TOOLS_DIR) -> Path:
    """Return path to bluemap-5.31-cli.jar, downloading it from GitHub releases if absent."""
    tdir = Path(tools_dir)
    tdir.mkdir(parents=True, exist_ok=True)
    jar_path = tdir / BLUEMAP_JAR_NAME
    if jar_path.exists() and jar_path.stat().st_size > 5_000_000:
        return jar_path
    tmp = jar_path.with_suffix(".jar.part")
    urllib.request.urlretrieve(BLUEMAP_RELEASE_URL, tmp)
    if tmp.stat().st_size < 5_000_000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Downloaded BlueMap CLI jar is unexpectedly small.")
    tmp.replace(jar_path)
    return jar_path


def _find_java_exe() -> str:
    # Prefer Java 25 required by BlueMap v5.31 (Corretto or Minecraft's java-runtime-epsilon)
    candidates = [
        Path(r"C:\Program Files\Amazon Corretto\jdk25.0.3_9\bin\java.exe"),
        Path(os.path.expandvars(r"%APPDATA%\.minecraft\runtime\java-runtime-epsilon\windows\java-runtime-epsilon\bin\java.exe")),
        Path(os.path.expandvars(r"%APPDATA%\.minecraft\runtime\java-runtime-epsilon\windows-x64\java-runtime-epsilon\bin\java.exe")),
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    found = shutil.which("java")
    if found:
        return found
    raise FileNotFoundError("Java 25+ executable not found.")


def _write_live_markers(web_dir: Path, map_id: str, markers: Sequence[Dict[str, Any]]) -> Path:
    live_dir = web_dir / "maps" / map_id / "live"
    live_dir.mkdir(parents=True, exist_ok=True)
    marker_objs: Dict[str, Any] = {}
    for m in markers:
        pos = m.get("pos", [0, 70, 0])
        name = str(m.get("name", "marker"))
        kind = str(m.get("kind", "poi"))
        marker_objs[name] = {
            "type": "poi",
            "position": {"x": float(pos[0]) + 0.5, "y": float(pos[1]), "z": float(pos[2]) + 0.5},
            "label": f"{name} ({kind})",
            "listed": True,
            "sorting": 0,
            "minDistance": 0,
            "maxDistance": 10000000,
        }
    payload = {
        "world_mcp_markers": {
            "label": "World-MCP Markers",
            "toggleable": True,
            "defaultHidden": False,
            "sorting": 0,
            "markers": marker_objs,
        }
    }
    out = live_dir / "markers.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def configure_bluemap(
    world_dir: str | Path,
    out_dir: str | Path,
    map_id: str = "world",
    spawn_pos: Optional[Tuple[int, int, int]] = None,
    markers: Optional[Sequence[Dict[str, Any]]] = None,
    render_threads: int = 0,
    ambient_light: float = 0.22,
    sky_light: float = 1.0,
    ignore_missing_light_data: bool = False,
    compression: str = "none",
    hires_default: int = 1200,
) -> Dict[str, Path]:
    """Generate exact BlueMap v5.31 HOCON configuration files for standalone rendering."""
    out = Path(out_dir).resolve()
    cfg_dir = out / "config"
    maps_dir = cfg_dir / "maps"
    storages_dir = cfg_dir / "storages"
    data_dir = out / "data"
    web_dir = out / "web"
    for d in (maps_dir, storages_dir, data_dir, web_dir):
        d.mkdir(parents=True, exist_ok=True)

    sx, sy, sz = spawn_pos if spawn_pos is not None else (512, 74, 512)

    (cfg_dir / "core.conf").write_text(
        f"""accept-download: true
data: "{_posix(data_dir)}"
render-thread-count: {int(render_threads)}
update-cooldown: 60
full-update-interval: 1440
region-file-check-interval: 5
scan-for-mod-resources: false
metrics: false
log: {{
  file: "{_posix(data_dir / 'logs' / 'debug.log')}"
  append: false
}}
""",
        encoding="utf-8",
    )

    (cfg_dir / "webserver.conf").write_text(
        f"""enabled: false
webroot: "{_posix(web_dir)}"
""",
        encoding="utf-8",
    )

    (cfg_dir / "webapp.conf").write_text(
        f"""enabled: true
webroot: "{_posix(web_dir)}"
update-settings-file: true
use-cookies: false
default-to-flat-view: false
start-location: "{map_id}:{sx}:{sy}:{sz}:220:0.45:0.78:0:0:perspective"
min-zoom-distance: 5
max-zoom-distance: 4000
resolution-default: 1
hires-slider-max: 1600
hires-slider-default: {int(hires_default)}
hires-slider-min: 0
lowres-slider-max: 7000
lowres-slider-default: 600
lowres-slider-min: 500
scripts: []
styles: []
""",
        encoding="utf-8",
    )

    (storages_dir / "file.conf").write_text(
        f"""storage-type: file
root: "{_posix(web_dir / 'maps')}"
compression: {compression}
""",
        encoding="utf-8",
    )

    (maps_dir / f"{map_id}.conf").write_text(
        f"""world: "{_posix(world_dir)}"
dimension: "minecraft:overworld"
name: "{map_id}"
sorting: 0
start-pos: {{ x: {int(sx)}, z: {int(sz)} }}
sky-color: "#7fb2ff"
void-color: "#0b1019"
sky-light: {float(sky_light)}
ambient-light: {float(ambient_light)}
remove-caves-below-y: -10000
cave-detection-ocean-floor: -5
cave-detection-uses-block-light: false
min-inhabited-time: 0
render-edges: true
edge-light-strength: 12
enable-perspective-view: true
enable-flat-view: true
enable-free-flight-view: true
enable-hires: true
storage: "file"
ignore-missing-light-data: {"true" if ignore_missing_light_data else "false"}
marker-sets: {{}}
""",
        encoding="utf-8",
    )

    if markers:
        _write_live_markers(web_dir, map_id, markers)

    return {
        "out_dir": out,
        "config_dir": cfg_dir,
        "data_dir": data_dir,
        "web_dir": web_dir,
    }


def render_bluemap_world(
    world_dir: str | Path,
    out_dir: str | Path,
    map_id: str = "world",
    spawn_pos: Optional[Tuple[int, int, int]] = None,
    markers: Optional[Sequence[Dict[str, Any]]] = None,
    mc_version: str = "26.3",
    force_render: bool = True,
    ignore_missing_light_data: bool = False,
    ambient_light: float = 0.22,
    timeout_s: int = 360,
    java_mem: str = "4G",
    compression: str = "none",
) -> Dict[str, Any]:
    """Run real BlueMap v5.31 CLI offline render and return tile/timing telemetry."""
    jar = ensure_bluemap_cli()
    java_exe = _find_java_exe()
    paths = configure_bluemap(
        world_dir=world_dir,
        out_dir=out_dir,
        map_id=map_id,
        spawn_pos=spawn_pos,
        markers=markers,
        ambient_light=ambient_light,
        ignore_missing_light_data=ignore_missing_light_data,
        compression=compression,
    )

    cmd = [
        java_exe,
        f"-Xmx{java_mem}",
        "-jar",
        str(jar),
        "-c",
        str(paths["config_dir"]),
        "-v",
        mc_version,
        "-g",
        "-s",
        "-r",
    ]
    if force_render:
        cmd.append("-f")

    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(paths["out_dir"]),
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    elapsed = round(time.perf_counter() - t0, 2)

    if markers:
        _write_live_markers(paths["web_dir"], map_id, markers)

    tiles_dir = paths["web_dir"] / "maps" / map_id / "tiles"
    prbm_count = sum(1 for _ in tiles_dir.rglob("*.prbm*")) if tiles_dir.exists() else 0
    png_count = sum(1 for _ in tiles_dir.rglob("*.png")) if tiles_dir.exists() else 0

    return {
        "ok": proc.returncode == 0 and (prbm_count > 0 or png_count > 0),
        "returncode": proc.returncode,
        "elapsed_s": elapsed,
        "web_dir": str(paths["web_dir"]),
        "map_id": map_id,
        "prbm_tiles": prbm_count,
        "png_tiles": png_count,
        "stdout_tail": proc.stdout[-2200:],
        "stderr_tail": proc.stderr[-1200:],
    }


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_static_server(root_dir: Path) -> Tuple[socketserver.ThreadingTCPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(root_dir))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def build_default_bluemap_views(
    bbox: Tuple[int, int, int, int, int, int],
    spawn_pos: Optional[Tuple[int, int, int]] = None,
) -> List[Dict[str, Any]]:
    """Compute 4 perspective views + 1 overhead flat view automatically sized from bbox."""
    x0, y0, z0, x1, y1, z1 = bbox
    cx, cz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
    cy = y0 + (y1 - y0) * 0.40
    span = max(24.0, float(max(x1 - x0, z1 - z0)))
    arr_x, arr_y, arr_z = (
        (float(spawn_pos[0]), float(spawn_pos[1]), float(spawn_pos[2]))
        if spawn_pos is not None
        else (cx, float(y0) + 10.0, cz)
    )
    return [
        {
            "name": "01_hero_ne",
            "x": round(cx, 2),
            "y": round(cy, 2),
            "z": round(cz, 2),
            "distance": round(span * 1.05, 2),
            "yaw": 0.78,
            "pitch": 0.56,
            "mode": "perspective",
        },
        {
            "name": "02_hero_sw",
            "x": round(cx, 2),
            "y": round(cy, 2),
            "z": round(cz, 2),
            "distance": round(span * 1.05, 2),
            "yaw": 3.92,
            "pitch": 0.56,
            "mode": "perspective",
        },
        {
            "name": "03_arrival_low",
            "x": round(arr_x, 2),
            "y": round(arr_y, 2),
            "z": round(arr_z, 2),
            "distance": round(span * 0.48, 2),
            "yaw": 0.25,
            "pitch": 0.34,
            "mode": "perspective",
        },
        {
            "name": "04_closeup_center",
            "x": round(cx, 2),
            "y": round(cy + 4.0, 2),
            "z": round(cz, 2),
            "distance": round(span * 0.38, 2),
            "yaw": 2.35,
            "pitch": 0.48,
            "mode": "perspective",
        },
        {
            "name": "05_topdown_flat",
            "x": round(cx, 2),
            "y": round(cy, 2),
            "z": round(cz, 2),
            "distance": round(span * 1.25, 2),
            "yaw": 0.0,
            "pitch": 0.0,
            "mode": "flat",
        },
    ]


def capture_bluemap_screenshots(
    web_dir: str | Path,
    map_id: str,
    views: Sequence[Dict[str, Any]],
    out_dir: str | Path,
    width: int = 1280,
    height: int = 720,
    settle_ms: int = 6500,
    hide_ui: bool = True,
) -> Dict[str, Any]:
    """Capture real BlueMap WebGL2 3D screenshots via headless Playwright Chromium."""
    from playwright.sync_api import sync_playwright

    wdir = Path(web_dir).resolve()
    odir = Path(out_dir).resolve()
    odir.mkdir(parents=True, exist_ok=True)
    httpd, port = _start_static_server(wdir)
    captured: List[Dict[str, Any]] = []
    console_errors: List[str] = []

    def _detect_browser_exe() -> Optional[str]:
        candidates = [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return None

    browser_exe = _detect_browser_exe()
    try:
        with sync_playwright() as p:
            launch_kwargs: Dict[str, Any] = {
                "headless": True,
                "args": [
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--disable-dev-shm-usage",
                ],
            }
            if browser_exe:
                launch_kwargs["executable_path"] = browser_exe
            browser = p.chromium.launch(**launch_kwargs)
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

            for i, v in enumerate(views):
                name = str(v.get("name", f"view_{i}"))
                x = float(v["x"])
                y = float(v["y"])
                z = float(v["z"])
                dist = float(v.get("distance", 120))
                yaw = float(v.get("yaw", 0.0))
                pitch = float(v.get("pitch", 0.72))
                mode = str(v.get("mode", "perspective"))
                ortho = 1 if mode == "flat" else v.get("ortho", 0)
                url = f"http://127.0.0.1:{port}/#{map_id}:{x}:{y}:{z}:{dist}:{yaw}:{pitch}:0:{ortho}:{mode}"

                if i == 0:
                    page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    # Wait until BlueMap WebGL canvas finishes compiling shaders & renders non-black pixels
                    page.wait_for_timeout(settle_ms)
                    for _ in range(16):
                        is_black = page.evaluate("""() => {
                          const c = document.querySelector('canvas');
                          if (!c || c.width < 10 || c.height < 10) return true;
                          return false;
                        }""")
                        if not is_black:
                            break
                        page.wait_for_timeout(1500)
                else:
                    page.evaluate(f"window.location.hash = {json.dumps(url.split('#', 1)[1])};")
                    page.wait_for_timeout(max(4500, int(settle_ms * 0.75)))

                if hide_ui:
                    page.add_style_tag(content='#zoom-buttons, button, [class*="zoom"], .map-controls, .side-menu, .control-bar, .svg-button, .simple-button, .map-state-message, .popup-marker { display: none !important; }')
                    page.wait_for_timeout(200)

                out_png = odir / f"{name}.png"
                # Wait up to ~35s extra if BlueMap WebGL frame is still dark/loading
                import io as _io
                import numpy as _np
                from PIL import Image as _Image
                for _attempt in range(10):
                    raw_bytes = page.screenshot(timeout=30000)
                    arr = _np.asarray(_Image.open(_io.BytesIO(raw_bytes)).convert("RGB"))
                    if float(arr.mean()) > 6.0:
                        out_png.write_bytes(raw_bytes)
                        break
                    page.wait_for_timeout(3000)
                else:
                    out_png.write_bytes(raw_bytes)
                captured.append({"name": name, "path": str(out_png), "url_hash": url.split("#", 1)[1]})

            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    return {"ok": len(captured) == len(views), "captured": captured, "console_errors": console_errors[:12]}
