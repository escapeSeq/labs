# syntax=docker/dockerfile:1

# ---------- Stage 1: build the React/Three.js frontend ----------
FROM node:20-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: build gltfpack for the target container architecture ----------
FROM debian:bookworm-slim AS gltfpack

ARG GLTFPACK_VERSION=v1.1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl cmake g++ make \
    && curl -fsSL -o /tmp/meshoptimizer.tar.gz \
        "https://github.com/zeux/meshoptimizer/archive/refs/tags/${GLTFPACK_VERSION}.tar.gz" \
    && mkdir -p /src \
    && tar -xzf /tmp/meshoptimizer.tar.gz --strip-components=1 -C /src \
    && cmake -S /src -B /build \
        -DMESHOPT_BUILD_GLTFPACK=ON \
        -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /build --target gltfpack --config Release -j "$(nproc)" \
    && install -m 0755 /build/gltfpack /usr/local/bin/gltfpack \
    && /usr/local/bin/gltfpack -v >/dev/null

# ---------- Stage 3: Python runtime + gltfpack ----------
FROM python:3.12-slim-bookworm AS runtime

ENV MODELS_DIR=/app/models \
    CACHE_DIR=/app/cache \
    STATIC_DIR=/app/static \
    PYTHONUNBUFFERED=1

# gltfpack (meshoptimizer) — the LOD/simplification engine. It is compiled in a
# separate stage so Apple Silicon builds get a native arm64 binary instead of an
# x86_64 Linux release binary.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY --from=gltfpack /usr/local/bin/gltfpack /usr/local/bin/gltfpack
RUN gltfpack -v >/dev/null

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend /frontend/dist ./static

RUN mkdir -p "$MODELS_DIR" "$CACHE_DIR"

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
