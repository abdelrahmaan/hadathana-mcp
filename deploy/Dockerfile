# The public MCP endpoint: a small Python process, nothing else in the image.
# Build from the repository root:
#   docker build -f deploy/Dockerfile -t hadathna-mcp:local .

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# The locked dependencies first, so editing a tool does not re-resolve them.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN uv sync --locked --no-dev

RUN useradd --create-home --uid 10001 hadathna
USER hadathna

# The server writes nothing: the compose file mounts the filesystem read-only.
EXPOSE 8765
CMD ["hadathana-mcp", "--http"]
