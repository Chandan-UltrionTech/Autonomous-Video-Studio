FROM ghcr.io/astral-sh/uv:0.6.17 AS uv
FROM mcr.microsoft.com/playwright:v1.66.0-noble@sha256:34fd38488e4367bb217f88795119f8f07eb2822ee8684d7f24d3430945319bbe

ENV UV_PROJECT_ENVIRONMENT=/opt/studio-venv \
    UV_LINK_MODE=copy \
    PATH=/opt/studio-venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STUDIO_RENDER_SOCKET=/run/avs-render/render.sock
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends bubblewrap ffmpeg python3.12 python3.12-venv util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 studio \
    && useradd --uid 10001 --gid studio --no-create-home --home-dir /nonexistent studio \
    && install -d -m 0700 -o studio -g studio /run/avs-render
WORKDIR /opt/playwright
RUN PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --ignore-scripts --no-audit --no-fund --save-exact playwright@1.66.0
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY contracts/ ./contracts/
COPY backend/ ./backend/
RUN uv sync --frozen --no-dev --no-editable --no-python-downloads --python /usr/bin/python3.12
WORKDIR /
USER 10001:10001
CMD ["python", "-m", "studio.media.render_service"]
