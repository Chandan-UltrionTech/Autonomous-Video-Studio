# Pinned, network-disabled Manim Community render runtime. Network is used only at image build time; renders run
# with --network=none. manimpango and pycairo publish no Linux wheels, so they are built here from hash-pinned sdists
# (pip does not hash-check PEP 517 build-isolation dependencies; recorded deviation).
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libcairo2 libpango-1.0-0 libpangocairo-1.0-0 \
       build-essential pkg-config libcairo2-dev libpango1.0-dev python3-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /opt/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /opt/requirements.txt \
    && apt-get purge -y build-essential pkg-config libcairo2-dev libpango1.0-dev python3-dev && apt-get autoremove -y \
    && manim --version
WORKDIR /tmp
USER 65534:65534
