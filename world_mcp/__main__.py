"""CLI entry point for the World-MCP v2 server."""
from __future__ import annotations

import argparse

from .server import build_http_app, mcp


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

        app = build_http_app()
        uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
