# ABOUTME: Multi-stage build — React frontend, then FastAPI serves it as static files.
# ABOUTME: Single Railway service; Postgres lives in its own service.

# ── Stage 1: Build frontend ────────────────────────────────────────────────
FROM node:20-slim AS frontend
ENV NODE_ENV=development
WORKDIR /app/frontend
COPY frontend/package*.json ./
COPY frontend/.npmrc ./
RUN npm install --registry https://registry.npmjs.org
COPY frontend/ ./
RUN npm run build

# ── Stage 2: Production image ──────────────────────────────────────────────
FROM python:3.12-slim
WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .

COPY --from=frontend /app/frontend/dist ../frontend/dist/

EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
