FROM python:3.13-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv==0.11.7
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY doc/mcp-tools.yaml ./doc/mcp-tools.yaml
COPY src ./src
RUN uv sync --locked --no-dev --no-editable \
    && useradd --uid 10001 --create-home datasheet \
    && mkdir /data \
    && chown datasheet:datasheet /data
USER datasheet
EXPOSE 8001
CMD ["datasheet-agent"]
