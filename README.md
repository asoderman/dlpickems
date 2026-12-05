# dl-fantasy

Fantasy leagues for deadlock tournaments.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync          # create .venv and install the package + dev deps
pre-commit install  # install git hooks (lint/format)
```

## Run the dev server

```sh
uv run uvicorn dl_fantasy.app:app --reload
```

## Test

```sh
uv run pytest
```

## Lint / format

```sh
uv run ruff check .
uv run ruff format .
```
