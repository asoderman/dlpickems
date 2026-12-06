# dl-fantasy

Fantasy leagues for deadlock tournaments.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Node.js (for the frontend).

```sh
uv sync          # create .venv and install the package + dev deps
pre-commit install  # install git hooks (lint/format)
```

## Run the full stack

```sh
uv run dev
```

This installs the frontend dependencies, type-checks and builds the frontend,
then starts both servers:

- Backend: http://localhost:8000 (FastAPI, auto-reload)
- Frontend: http://localhost:5173 (Vite dev server, proxied to the API)

The backend also serves the built frontend at http://localhost:8000, so the
app is reachable from a single URL (the Vite dev server on 5173 is for
hot-reload during development).

## Run pieces separately

```sh
uv run uvicorn dl_fantasy.app:app --reload   # backend only
cd frontend && npm run dev                   # frontend only
```

## Seed player data

Generate a roster JSON file from a saved Liquipedia page, then load it into the
database:

```sh
uv run python scripts/fetch_liquipedia.py <path-to-html-file>
uv run python scripts/insert_players.py
```

See the docstring in each script for more details.

## Test

```sh
uv run pytest
```

## Lint / format

Python (ruff) and TypeScript (oxlint):

```sh
uv run ruff check .
uv run ruff format .
cd frontend && npm run lint
```