# Gateway — FastAPI facade over geomemory + geoagent (multi-stage slim image)
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Copy dependency manifests first for layer caching
COPY libs/geodomain/pyproject.toml libs/geodomain/README.md* libs/geodomain/
COPY libs/geospatial_core/pyproject.toml libs/geospatial_core/README.md* libs/geospatial_core/
COPY libs/data_engine/pyproject.toml libs/data_engine/README.md* libs/data_engine/
COPY libs/geolearn/pyproject.toml libs/geolearn/README.md* libs/geolearn/
COPY libs/geomemory/pyproject.toml libs/geomemory/README.md* libs/geomemory/
COPY libs/geoagent/pyproject.toml libs/geoagent/README.md* libs/geoagent/
COPY server/pyproject.toml server/

# Copy package sources only (exclude tests and fixtures)
COPY libs/geodomain/src libs/geodomain/src
COPY libs/geospatial_core/src libs/geospatial_core/src
COPY libs/data_engine/src libs/data_engine/src
COPY libs/geolearn/src libs/geolearn/src
COPY libs/geomemory/src libs/geomemory/src
COPY libs/geoagent/src libs/geoagent/src
COPY server/src server/src

# Non-editable install of all 6 libs + gateway into /install in a single resolve
# so declared deps (incl. rio-tiler, sqlite-vec, onnxruntime, matplotlib, STAC)
# are installed once without editable source links.
# Pin scikit-learn<1.10 because libs/geolearn still imports
# PassiveAggressiveClassifier (removed in scikit-learn 1.10.0).
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip \
 && pip install --prefix=/install \
      "scikit-learn>=1.3,<1.10" \
      ./libs/geodomain \
      ./libs/geospatial_core \
      ./libs/data_engine \
      ./libs/geolearn \
      ./libs/geomemory \
      ./libs/geoagent \
      ./server

FROM python:3.12-slim AS slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/geomind \
    GEOMIND_WORKSPACE=/workspace \
    HF_HOME=/workspace/.cache/hf \
    MPLCONFIGDIR=/tmp/mpl \
    GEOMEMORY_LLM_API_KEY=""

WORKDIR /app

# rasterio/pyogrio wheels link against system libexpat.so.1 at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libexpat1 \
  && rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

RUN groupadd -g 10001 geomind \
 && useradd -m -u 10001 -g 10001 -s /usr/sbin/nologin geomind \
 && mkdir -p /workspace/.cache/hf /tmp/mpl \
 && chown -R 10001:10001 /workspace /tmp/mpl /home/geomind

USER geomind

EXPOSE 8000

# Single worker per SPEC (SQLite single writer). Bind loopback by default;
# compose sets GEOMIND_BIND=0.0.0.0 inside the bridge network while publishing
# host ports on 127.0.0.1 only.
CMD ["sh", "-c", "exec uvicorn geofront_api.main:app --host \"${GEOMIND_BIND:-127.0.0.1}\" --port \"${GEOMIND_PORT:-8000}\" --workers 1"]
