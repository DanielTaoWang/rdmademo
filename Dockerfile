FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npx vite build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ ./
COPY documents/ /app/documents/
COPY --from=frontend /app/frontend/dist /app/frontend/dist
ENV DEMO_CONFIG=/app/config.yaml DEMO_STATIC_DIR=/app/frontend/dist
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "demo.main:app", "--host", "0.0.0.0", "--port", "8000"]
