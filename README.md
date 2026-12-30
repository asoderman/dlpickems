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

- Backend: http://localhost:8000 (FastAPI, auto-reload; API routes are under `/api`)
- Frontend: http://localhost:5173 (Vite dev server, proxied to the API)

The backend also serves the built frontend at http://localhost:8000, so the
app is reachable from a single URL (the Vite dev server on 5173 is for
hot-reload during development).

## Accounts

People sign in through Steam; no API key is needed. Reading is public, drafting
needs an account, and everything else needs an admin. Make the first admin with:

```sh
uv run python scripts/add_admin.py <17-digit steam id or profile URL>
```

Admins can add others under **Admins** on the admin page, by Steam ID.

Set `PUBLIC_URL` to the address people open the site at (default
`http://localhost:8000`). Steam sends them back there, so signing in from the Vite
dev server ends up on port 8000. With an `https://` address, cookies are only sent
over HTTPS.

## The weekly draft

Everyone drafts one team per week from the players of that week's numbered Night
Shifts. The rules are on the site (`frontend/src/components/Rules.tsx`) and enforced in
`dl_fantasy/services/draft_service.py`. What an admin does each week:

1. Drafting opens once every event of the week has at least two teams. Last week's
   finalists are entered for you when that week is scored; change them, or add teams,
   under **Tournaments**. Add the third team when its qualifier is played: "random
   qualifying players" then turn into real ones, also after teams locked.
2. After the matches, import them in the **Review** tab.
3. Under **Weekly draft**, score the week. Once every region's grand final is in (two
   wins), this opens the next draft. Scoring again is safe. If a Night Shift was
   cancelled or can't be imported, close the week there instead.

To correct someone's draft, use **Drafts**.

The budget, the lock and the Twitch channel are set under **Weekly draft**, and item
prices under **Items**, next to what each item is worth on average.

## Tests

```sh
uv run pytest                              # backend, in memory
npm run build --prefix frontend            # the browser test needs the built site
uv run playwright install chromium         # once
uv run pytest tests/e2e                    # in a browser, on a temporary database
```

No test touches `dl_fantasy.db`.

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

## Night Shift automation

`scripts/sync.py` finds Deadlock Night Shift matches on
[deadlock-api.com](https://deadlock-api.com), creates upcoming events, and suggests
Steam account links and roster changes. The **Review** tab has a separate button for
each of those steps; the script runs all of them. Everything waits in the admin **Review** tab until an admin
approves it.

```sh
uv run python scripts/sync.py          # does nothing unless a sync is due
uv run python scripts/sync.py --force  # run every step now
```

To run it automatically, call it every 10 minutes, e.g. with `crontab -e`:

```cron
*/10 * * * * cd /path/to/dl_fantasy && .venv/bin/python scripts/sync.py
```

- To fill in a past tournament, open **Tournaments**, set its region and start time,
  open the row and add the teams that played. **Find matches** then searches that
  evening for matches between those teams, from two hours before the start to two
  hours after the end. The script does the same for any tournament that has not been
  searched yet, or whose time, teams or linked accounts changed.
- Matches are found through linked Steam accounts, so link a few players on each
  team first, and set each team's region under **Teams**.
- Only private lobbies that start inside an event's window are offered. The
  windows are under "Schedule and past events" in the Review tab.
- Teams scrim in private lobbies too. The API doesn't label them, so compare the
  list with the linked Deadfrag bracket before importing.
- Deadfrag's terms forbid automated access: link to it, never fetch from it.

## Game assets

All assets belong to Valve.

Except where noted, the fonts and textures in `frontend/src/assets/` were extracted from the
Deadlock game files with [Source 2 Viewer](https://valveresourceformat.github.io)
(`Source2Viewer-CLI`):

| Asset | Source |
|---|---|
| `fonts/valveoracle-*`, `fonts/retaildemo-*`, `fonts/valvepulp-bold` | `game/citadel/panorama/fonts/` (loose files in the install) |
| `textures/draft/sigil_*` | `panorama/images/hud/brawl/brawl_sigil_*_psd.vtex_c` in `game/citadel/pak01_dir.vpk` |
| `textures/draft/ring_background` | `panorama/images/hud/brawl/rings/ring_background_psd.vtex_c` in the same VPK |
| `textures/draft/ring_reveal_mask` | outline of `panorama/images/hud/brawl/rings/ring_reveal_mask_psd.vtex_c` in the same VPK |
| `soul.svg` | `panorama/images/hud/icons/icon_soul.vsvg_c` in the same VPK |
| `textures/draft/background` | Map screenshot (`Broadway_01.jpg`) from the deadlock.wiki CDN |
| `items/<category>/*` | `panorama/images/items/{weapon,vitality,spirit,brawl,seasonal}/*_psd.vtex_c` in the same VPK, scaled to 128px |
| `heroes/<hero id>` | `icon_image_small` of each hero in deadlock-api.com's `/v1/assets/heroes`, scaled to 64px; heroes with only a placeholder image are left out |
| `textures/tooltip/header_*` | `panorama/images/shop/catalog/catalog_tooltip_header_*_psd.vtex_c` in the same VPK |
| `textures/tooltip/backer_*` | `panorama/images/tooltips/items/tooltip_backer_*_psd.vtex_c` in the same VPK, trimmed and scaled to 900px wide |

The hero tags (`HeroTags`) follow `panorama/styles/citadel_hero_tags.vcss_c` in
the same VPK.

The draft picker's layout and colours follow the game's
`citadel_item_draft_panel` and `citadel_item_draft_option` Panorama layouts and
styles in the same VPK, including the reveal and select animations. To re-extract after a game update:

```sh
Source2Viewer-CLI -i <Deadlock>/game/citadel/pak01_dir.vpk \
  -f "panorama/images/hud/brawl/" -o <out-dir> -d
```

Items use the same command with `-f "panorama/images/items/"`. An item's
`icon` is its path under `items/` without the extension (e.g.
`weapon/glass_cannon`), and the folder gives the tooltip's category colours.
The item tooltip follows `citadel_tooltip_mod_details` in
`panorama/layout/tooltips/` and `panorama/styles/tooltips/`.

The drafted players panel follows the in-game inventory: `.ModsContainer` in
`panorama/styles/hud.vcss_c` and the slots in `citadel_shop_mod_icon.vcss_c`.

Player pictures are their Steam avatars. `/api/players/<id>/avatar` looks the
URL up through deadlock-api.com, remembers it for a day and redirects to Steam's
CDN. Players show their initials until the picture
loads, or if they have none.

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