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

## Game assets

All assets belong to Valve.

The fonts and textures in `frontend/src/assets/` were extracted from the
Deadlock game files with [Source 2 Viewer](https://valveresourceformat.github.io)
(`Source2Viewer-CLI`):

| Asset | Source |
|---|---|
| `fonts/valveoracle-*`, `fonts/retaildemo-*` | `game/citadel/panorama/fonts/` (loose files in the install) |
| `textures/draft/sigil_*` | `panorama/images/hud/brawl/brawl_sigil_*_psd.vtex_c` in `game/citadel/pak01_dir.vpk` |
| `textures/draft/ring_background` | `panorama/images/hud/brawl/rings/ring_background_psd.vtex_c` in the same VPK |
| `textures/draft/background` | Map screenshot (`Broadway_01.jpg`) from the deadlock.wiki CDN |

The draft picker's layout and colours follow the game's
`citadel_item_draft_panel` and `citadel_item_draft_option` Panorama layouts and
styles in the same VPK. To re-extract after a game update:

```sh
Source2Viewer-CLI -i <Deadlock>/game/citadel/pak01_dir.vpk \
  -f "panorama/images/hud/brawl/" -o <out-dir> -d
```

The extracted PNGs were converted to WebP and the fonts to WOFF2 to keep the
page small. `sigil_inner_blurred` is also scaled to half size, since it is only
drawn blurred and faint:

```sh
magick in.png -quality 90 -define webp:alpha-quality=90 -define webp:method=6 out.webp
uvx --from 'fonttools[woff]' fonttools ttLib.woff2 compress -o out.woff2 in.ttf
```

Vite gives these files content-hashed names in `dist/assets/`, and the backend
serves that folder with `Cache-Control: immutable`. Browsers download them once
and keep them until a build changes them.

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