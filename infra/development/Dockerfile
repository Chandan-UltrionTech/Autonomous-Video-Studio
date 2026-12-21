# Build from infra/development only. No studio code or production credentials in the guest.
FROM mcr.microsoft.com/playwright:v1.66.0-noble@sha256:34fd38488e4367bb217f88795119f8f07eb2822ee8684d7f24d3430945319bbe
ENV PATH=/opt/venv/bin:/opt/tools/node_modules/.bin:$PATH \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/tools
COPY requirements.txt package.json package-lock.json ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3.12 python3.12-venv ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && python3.12 -m venv /opt/venv \
    && pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt \
    && npm ci --ignore-scripts --no-fund --no-audit \
    && tsc --version && node --version && ffprobe -version
WORKDIR /tmp
USER 65534:65534
CMD ["python3","--version"]
