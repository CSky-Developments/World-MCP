FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORLD_MCP_EXPORTS_DIR=/app/data/exports \
    WORLD_MCP_LOG_DIR=/app/logs \
    WORLD_MCP_MAX_WORLDS=3 \
    WORLD_MCP_MAX_CONCURRENT_JOBS=1

WORKDIR /app

# Create non-root runtime user matching CSky deployment standard (1001:1001)
RUN groupadd --gid 1001 worldmcp \
    && useradd --uid 1001 --gid 1001 --create-home --shell /usr/sbin/nologin worldmcp \
    && mkdir -p /app/data/exports /app/logs \
    && chown -R 1001:1001 /app

# Copy package metadata and source (includes world_mcp/_cache/mc_26_3_registry.json)
COPY pyproject.toml README.md ./
COPY world_mcp ./world_mcp

RUN pip install --no-cache-dir . \
    && chown -R 1001:1001 /app

USER 1001:1001

EXPOSE 8765

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=4).read()"]

CMD ["python", "-m", "world_mcp", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8765"]
