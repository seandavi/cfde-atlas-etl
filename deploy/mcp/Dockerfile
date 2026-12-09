# Data MCP server (#96). Build from the repo root:
#   docker compose -f deploy/mcp/docker-compose.yml up -d --build
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
RUN uv sync --frozen --no-dev

RUN chmod -R a+rX /app && adduser --disabled-password --gecos "" app
USER app
EXPOSE 8000
CMD ["/app/.venv/bin/python", "-m", "cfde_atlas_etl.mcp_server", "--host", "0.0.0.0", "--port", "8000"]
