# DLNS Pick'ems

Fantasy drafts for Deadlock Night Shift. Every week you spend your souls on a team of six
pros, equip them with items that change how they score, and climb the leaderboard with
what they do in their matches.

![Drafting a team: three players to choose from, each with a price in souls and their items](frontend/src/assets/draft-screenshot.webp)

- **Draft like in Street Brawl** Three random players are on offer at a time. Pick one,
  pay to re-roll, or sell someone for half their price.
- **Real results.** Matches come from [deadlock-api.com](https://deadlock-api.com) and
  wait for an admin's approval before they count.
- **Try it without an account.** The demo drafts for a week that was already played,
  and scores your team at once.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Node.js 22.12 or newer.

```sh
uv sync                                # the backend, in .venv
uv run python scripts/seed_demo.py     # real teams and results to play with
uv run dev                             # build and start everything
```

Then open http://localhost:8000 and choose **Try a demo draft**, or sign in through
Steam to draft for the coming week.

`uv run dev` installs and builds the frontend, updates the database, and starts two
servers:

- http://localhost:8000: the backend (FastAPI), which also serves the built frontend.
  It reloads when Python files change. The API is under `/api`, documented at `/docs`.
- http://localhost:5173: the Vite dev server, for hot reloading while working on the
  frontend. It forwards `/api` to the backend.

To run them separately:

```sh
uv run alembic upgrade head                  # create or update the database
uv run uvicorn dl_fantasy.app:app --reload   # backend only
cd frontend && npm run dev                   # frontend only
```

## How it is built

A React single-page app talks to a FastAPI backend, which keeps everything in SQLite,
or in PostgreSQL on the server.

| Where | What |
|---|---|
| `dl_fantasy/routers/` | The API: checks who is asking and what they send, then calls a service |
| `dl_fantasy/services/` | The rules: weeks, scoring, team changes, signing in through Steam |
| `dl_fantasy/services/draft/` | Offers, souls, re-rolls and qualifying players |
| `dl_fantasy/services/sync/` | Finds matches, Steam accounts and roster moves for admins to review |
| `dl_fantasy/models/` | The tables, explained in [their own README](dl_fantasy/models/README.md) |
| `dl_fantasy/schemas.py` | What the API accepts and returns |
| `migrations/` | Every change to the tables |
| `frontend/src/` | The site, with the admin page in `components/admin/` |
| `scripts/` | Seeding data, adding admins, the scheduled sync, and moving and backing up the server's data |

From a match to the leaderboard:

1. The sync saves private lobbies in which known accounts played during a Night Shift.
2. An admin approves the real matches, which records every player's stats.
3. Scoring a week multiplies those stats by the scoring scheme and each player's items,
   and stores the total with a breakdown.
4. Everyone sees how their draft ranked, and what each player and item added, under
   **Previous results**. The demo compares with simulated drafts instead
   (`dl_fantasy/services/draft/simulate.py`).

Every route's access level (public, signed in or admin) is listed in
`tests/backend/test_access.py`, which fails for a route that isn't.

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

The demo needs no account, so each address can ask it for 120 things a minute. Behind a
proxy, start uvicorn with `--forwarded-allow-ips <the proxy's address>`. Otherwise all
visitors share one limit.

## The weekly draft

Everyone drafts one team per week from the players of that week's numbered Night
Shifts. The rules are on the site (`frontend/src/components/Rules.tsx`) and enforced in
`dl_fantasy/services/draft/`. What an admin does each week:

1. Drafting opens once every event of the week has at least two teams. Last week's
   finalists are entered for you when that week is scored; change them, or add teams,
   under **Tournaments**. Add the third team when its qualifier is played: "random
   qualifying players" then turn into real ones, also after teams locked.
2. After the matches, import them in the **Review** tab.
3. Under **Weekly draft**, score the week. Once every region's grand final is in (two
   wins), this opens the next draft. Scoring again is safe. If a Night Shift was
   cancelled or can't be imported, close the week there instead.

To correct someone's draft, use **Drafts**.

Items belong to sets, and the draft offers those of the active one. Under **Items**, make
another set active, copy one to change it in peace, or export it to a JSON file.
Importing such a file, here or on another server, always adds a new set. A new database
starts with the set in `seed_data/items.json`.

When a new version tracks more stats, matches imported before have zeros for them. Press
**Re-import all matches** under **Matches** once to fill them in.

The budget, the lock and the Twitch channel are set under **Weekly draft**, and item
prices under **Items**, next to what each item is worth on average.

## Tests

```sh
uv run pytest                              # backend, in memory
npm test --prefix frontend                 # the frontend's calculations and requests
npm run build --prefix frontend            # the browser test needs the built site
uv run playwright install chromium         # once
uv run pytest tests/e2e                    # in a browser, on a temporary database
```

No test touches `dl_fantasy.db`.

The server runs PostgreSQL, which is stricter than SQLite. Run the backend tests on it
too before deploying, above all after adding a migration:

```sh
docker compose -f compose.dev.yaml up -d --wait
TEST_DATABASE_URL=postgresql+psycopg://postgres:dev@localhost:5433/postgres \
  uv run pytest tests/backend
docker compose -f compose.dev.yaml down
```

## Changing the database

The tables only change through migrations. After changing a model:

```sh
uv run alembic revision --autogenerate --rev-id 0003 -m "Add player nicknames"
uv run alembic upgrade head
```

Read the generated file before running it. SQLite can't alter a column, so Alembic
rebuilds the whole table; `migrations/env.py` makes sure that no rows are lost and that
a failed migration changes nothing. A test fails when the models and the migrations
disagree.

## Deploying

`compose.yaml` runs three containers: PostgreSQL, the app, and the sync, which looks for
matches every 10 minutes. Migrations run whenever the app starts. The version at the
bottom of the site's menu comes from `pyproject.toml`; raise it there (and run `uv lock`)
before a release.

The server needs Git and Docker, and builds the image itself. The first time, there:

1. Clone the repository. In it, copy [.env.example](.env.example) to `.env` and fill it
   in.
2. Build and start everything:

   ```sh
   docker compose up -d --build --wait
   ```

3. Copy the dev database, before anyone signs in. Drafted teams and sign-ins stay
   behind; users and admins are kept. On the development machine:

   ```sh
   uv run alembic upgrade head
   scp dl_fantasy.db <ssh host>:<folder>/dev.db
   ```

   and then on the server:

   ```sh
   chmod 644 dev.db
   docker compose stop sync
   docker compose run --rm -v ./dev.db:/tmp/dev.db:ro app \
     python scripts/copy_to_postgres.py /tmp/dev.db
   docker compose start sync
   rm dev.db
   ```

4. Point the reverse proxy at `http://127.0.0.1:8000`, or the `APP_PORT` in `.env`. It
   has to send `X-Forwarded-For`, or all visitors share one rate limit. nginx also needs
   `client_max_body_size 2m;` for team logos.
5. Run `scripts/backup.sh` every night; the line for `crontab -e` is at the top of the
   script. Backups are on the same server, so copy them somewhere else now and then.

To update:

```sh
scripts/backup.sh
git pull
docker compose up -d --build --wait
```

To go back, check out the commit from before and run the last command again. If the
update had migrations, also restore the backup, with that older commit checked out.

To restore a backup, on the server:

```sh
docker compose stop app sync
docker compose exec -T db pg_restore -U dl_fantasy -d dl_fantasy \
  --clean --if-exists --single-transaction < backups/<file>.dump
docker compose up -d
```

Other scripts run in the app's container, such as
`docker compose exec app python scripts/add_admin.py <steam id>`.

## Loading other data

To start from your own rosters instead of the demo's, generate a JSON file from a saved
Liquipedia page and load it:

```sh
uv run python scripts/fetch_liquipedia.py <path-to-html-file>
uv run python scripts/insert_players.py
```

See the docstring in each script for more details.

## Night Shift automation

`scripts/sync.py` finds Deadlock Night Shift matches on
[deadlock-api.com](https://deadlock-api.com), creates upcoming events, and suggests
Steam account links and roster changes. The **Review** tab has a separate button for
each of those steps; the script runs all of them. Everything waits there until an
admin approves it.

```sh
uv run python scripts/sync.py          # does nothing unless a sync is due
uv run python scripts/sync.py --force  # run every step now
```

On the server, the `sync` container runs it. To run it automatically elsewhere, call it every 10 minutes, e.g. with `crontab -e`:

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

## Lint, format and types

Python (ruff, basedpyright) and TypeScript (oxlint):

```sh
uv run ruff check .
uv run ruff format .
uvx basedpyright --level error         # types
cd frontend && npm run lint
```

`uv run pre-commit install` runs the linters before every commit.
