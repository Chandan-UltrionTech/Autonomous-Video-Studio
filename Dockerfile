FROM python:3.12-slim-bookworm AS dependencies
ENV UV_PROJECT_ENVIRONMENT=/opt/studio-venv \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
RUN pip install --no-cache-dir 'uv==0.6.17'
COPY pyproject.toml uv.lock ./
COPY contracts/ ./contracts/
COPY backend/ ./backend/
RUN uv sync --frozen --no-dev --no-editable --no-python-downloads

FROM python:3.12-slim-bookworm AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates espeak-ng ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 studio \
    && useradd --uid 10001 --gid studio --no-create-home --home-dir /nonexistent studio \
    && install -d -m 0750 -o studio -g studio /var/lib/studio \
    && install -d -m 0700 -o studio -g studio /run/avs-render
COPY --from=dependencies /opt/studio-venv /opt/studio-venv
WORKDIR /app
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY contracts/ ./contracts/
COPY product/campaigns/ ./product/campaigns/
ENV PATH=/opt/studio-venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STUDIO_DATA_DIR=/var/lib/studio
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "studio.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
