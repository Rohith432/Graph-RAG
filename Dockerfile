# Local use only. Run it through docker-compose.yml, which publishes the port on 127.0.0.1.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr util-linux && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY backend/graphrag backend/graphrag
COPY scripts scripts
RUN uv sync --frozen --no-dev
ENV PATH=/app/.venv/bin:$PATH
RUN python scripts/fetch_models.py
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home app && mkdir -m 700 data && chown app data
USER app
# Inside a container 127.0.0.1 is unreachable from the host, hence the explicit flag.
CMD ["python", "-m", "graphrag.cli", "serve", "--container"]
