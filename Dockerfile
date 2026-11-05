# Base images are pinned by digest so a rebuild months later gets the same layers;
# to upgrade, change the tag and look up its digest with `docker buildx imagetools inspect <tag>`.
FROM node:22-slim@sha256:4b150b48b4116e2a22f2c39cc27025fbf4f153e2078fd3b14d159fdb5c7279da AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# tsc -b then vite build: a type error fails the image build.
RUN npm run build

FROM python:3.12-slim@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30
COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /usr/local/bin/uv
RUN useradd --create-home --uid 10001 app
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ ./
COPY documents/ /app/documents/
COPY --from=frontend /app/frontend/dist /app/frontend/dist
ENV DEMO_CONFIG=/app/config.yaml DEMO_STATIC_DIR=/app/frontend/dist
# The app only reads its files, so it runs unprivileged; config.yaml must be readable by others.
USER app
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "demo.main:app", "--host", "0.0.0.0", "--port", "8000"]
