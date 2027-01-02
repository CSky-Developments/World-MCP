"""CSky Developments standardized logging configuration for World-MCP.

Implements LOGGING_STANDARD.md:
- Format: [YYYY-MM-DD HH:mm:ss] [LEVEL] [world-mcp] - Message
- Dual output: stdout + <log_dir>/service.log
- Startup archival: renames existing service.log to service-YYYY-MM-DD_HH-mm-ss.log
- Retention: automatically deletes archived service-*.log files older than 7 days
"""
from __future__ import annotations

import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

SERVICE_NAME = "world-mcp"
RETENTION_DAYS = 7
LOG_FORMAT = f"[%(asctime)s] [%(levelname)s] [{SERVICE_NAME}] - %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def get_log_dir() -> Path:
    """Resolve the persistent log directory (default: /app/logs if present, else ./data/logs)."""
    configured = os.environ.get("WORLD_MCP_LOG_DIR", "").strip()
    if configured:
        return Path(configured)
    if Path("/app").exists():
        return Path("/app/logs")
    return Path.cwd() / "data" / "logs"


def archive_and_prune_logs(log_dir: Path, retention_days: int = RETENTION_DAYS) -> dict[str, object]:
    """Rotate any existing service.log with a timestamp and delete archives older than retention_days."""
    log_dir.mkdir(parents=True, exist_ok=True)
    active_log = log_dir / "service.log"
    archived_to: Path | None = None

    if active_log.exists() and active_log.stat().st_size > 0:
        mtime = datetime.fromtimestamp(active_log.stat().st_mtime)
        stamp = mtime.strftime("%Y-%m-%d_%H-%M-%S")
        candidate = log_dir / f"service-{stamp}.log"
        counter = 1
        while candidate.exists():
            candidate = log_dir / f"service-{stamp}_{counter}.log"
            counter += 1
        active_log.rename(candidate)
        archived_to = candidate

    cutoff = time.time() - (retention_days * 86400)
    pruned: list[str] = []
    for old_file in log_dir.glob("service-*.log"):
        try:
            if old_file.is_file() and old_file.stat().st_mtime < cutoff:
                old_file.unlink()
                pruned.append(old_file.name)
        except OSError:
            continue

    return {
        "log_dir": str(log_dir),
        "active_log": str(active_log),
        "archived_to": str(archived_to) if archived_to else None,
        "pruned": pruned,
    }


def configure_logging(log_dir: Path | None = None, level: str | None = None) -> logging.Logger:
    """Configure root and world-mcp loggers for HTTP server runtime.

    Do NOT call this in stdio MCP mode because stdout must carry only JSON-RPC frames.
    """
    target_dir = log_dir or get_log_dir()
    archive_info = archive_and_prune_logs(target_dir)

    resolved_level_name = (level or os.environ.get("WORLD_MCP_LOG_LEVEL", "INFO")).upper()
    resolved_level = getattr(logging, resolved_level_name, logging.INFO)

    formatter = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    root = logging.getLogger()
    root.setLevel(resolved_level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    file_handler = logging.FileHandler(target_dir / "service.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Suppress repetitive health-check access log spam per LOGGING_STANDARD Rule 5.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").setLevel(resolved_level)

    logger = logging.getLogger(SERVICE_NAME)
    logger.setLevel(resolved_level)
    if archive_info["archived_to"]:
        logger.info("Archived previous session log to %s", Path(str(archive_info["archived_to"])).name)
    if archive_info["pruned"]:
        logger.info("Pruned %d expired log archive(s)", len(archive_info["pruned"]))
    logger.info("Logging initialized at %s (level=%s)", target_dir / "service.log", resolved_level_name)
    return logger
