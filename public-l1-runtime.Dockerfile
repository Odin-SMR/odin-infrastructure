# Build with the odin-api checkout as the Docker context.
FROM python:3.13.12-slim-bookworm@sha256:a58daefb915e1e03ad48f3ca4df8832065412c5c35cacb9d39f4229184de12b6 AS build
COPY --from=ghcr.io/astral-sh/uv:0.9.4@sha256:c4089b0085cf4d38e38d5cdaa5e57752c1878a6f41f2e3a3a234dc5f23942cb4 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/odin-venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never INCLUDE_DIRS=/usr/include/hdf
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libhdf4-dev libjpeg-dev zlib1g-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY uv.lock pyproject.toml README.md ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache
FROM python:3.13.12-slim-bookworm@sha256:a58daefb915e1e03ad48f3ca4df8832065412c5c35cacb9d39f4229184de12b6
RUN apt-get update && apt-get install -y --no-install-recommends libhdf4-0 && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/odin-venv /opt/odin-venv
RUN /opt/odin-venv/bin/python -c 'from pyhdf.SD import SD; import pyarrow, s3fs, duckdb, flasgger, netCDF4, flask'
