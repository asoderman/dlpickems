from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.routers import (
    admins,
    auth,
    demo,
    draft,
    drafts,
    items,
    leaderboards,
    matches,
    players,
    review,
    scores,
    scoring_schemes,
    teams,
    tournaments,
    user_teams,
    users,
    weeks,
)
from dl_fantasy.services import seed
from dl_fantasy.services.sync import runner

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
# Vite puts content-hashed files in dist/assets/, so a given URL never changes
# and browsers can cache it for good.
IMMUTABLE_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_tables()
    # Make sure a default scheme and the seed items always exist so draft offers
    # and scoring work out of the box; idempotent and non-overwriting.
    with SessionLocal() as db:
        seed.seed_default_scoring(db)
        runner.prepare(db)
    yield


app = FastAPI(lifespan=lifespan)
# Kept apart from the page URLs: /players/1 is a page, /api/players/1 its data.
api = APIRouter(prefix="/api")
api.include_router(auth.router)
api.include_router(admins.router)
api.include_router(draft.router)
api.include_router(drafts.router)
api.include_router(demo.router)
api.include_router(teams.router)
api.include_router(players.router)
api.include_router(matches.router)
api.include_router(tournaments.router)
api.include_router(users.router)
api.include_router(user_teams.router)
api.include_router(scoring_schemes.router)
api.include_router(items.router)
api.include_router(scores.router)
api.include_router(weeks.router)
api.include_router(leaderboards.router)
api.include_router(review.router)


@api.get("/{path:path}", include_in_schema=False)
def unknown_api_path(path: str) -> None:
    """Without this, a mistyped API path would get the frontend's HTML."""
    raise HTTPException(status_code=404, detail=f"No such API path: /api/{path}")


app.include_router(api)


@app.get("/{full_path:path}", include_in_schema=False, response_model=None)
def serve_frontend(full_path: str) -> FileResponse | JSONResponse:
    """Serve the built frontend for any non-API path.

    Serves static files (JS/CSS/favicon) directly from the Vite build and
    falls back to index.html so client-side routes (e.g. /players/1) work on
    refresh. Registered last, so /api and /docs win.
    """
    index_html = FRONTEND_DIST / "index.html"
    if not index_html.is_file():
        return JSONResponse({"detail": "Frontend not built"}, status_code=404)
    # The path comes from the URL: "..", an absolute path or a symlink must not
    # reach files outside the build. Null characters are never valid in a path
    # and would raise.
    target = (FRONTEND_DIST / full_path.replace("\0", "")).resolve()
    inside = target.is_relative_to(FRONTEND_DIST.resolve())
    if inside and target.is_file():
        headers = IMMUTABLE_CACHE_HEADERS if full_path.startswith("assets/") else None
        return FileResponse(target, headers=headers)
    return FileResponse(index_html)
