"""CLI entry point for the World-MCP v2 server."""
from __future__ import annotations

import argparse

from .server import build_http_app, is_public_mcp, mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the World-MCP v2 FastMCP server.")
    parser.add_argument("--transport", choices=("stdio", "http", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        import uvicorn

        from .logging_config import configure_logging

        logger = configure_logging()
        logger.info(
            "Starting World-MCP HTTP server on %s:%d (transport=%s, public_mcp=%s)",
            args.host,
            args.port,
            args.transport,
            is_public_mcp(),
        )
        app = build_http_app()
        uvicorn.run(app, host=args.host, port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
