# The site: compiled by Vite, and then served by the backend.
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
# Vite reads the version from it.
COPY pyproject.toml /app/
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON=/usr/local/bin/python
WORKDIR /app
# Before the code, so that changing the code doesn't download these again.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
# Installed in place: the app finds its migrations, site and seed data next to it.
COPY dl_fantasy/ dl_fantasy/
RUN uv sync --locked --no-dev

FROM python:3.14-slim
RUN useradd --uid 10001 --no-create-home app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=backend /app ./
COPY migrations/ migrations/
COPY scripts/ scripts/
# The only folder the app writes to: hero names and imported matches.
COPY --chown=app:app seed_data/ seed_data/
COPY --from=frontend /app/frontend/dist/ frontend/dist/
USER app
EXPOSE 8000
# A single process: rate limits and used sign-ins are remembered in memory.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn dl_fantasy.app:app --host 0.0.0.0 --port 8000"]
