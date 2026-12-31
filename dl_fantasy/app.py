import logging
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from dl_fantasy.db import SessionLocal
from dl_fantasy.middleware import LimitBody, SecurityHeaders
from dl_fantasy.routers import (
    admins,
    auth,
    demo,
    draft,
    drafts,
    item_sets,
    items,
    leaderboards,
    matches,
    players,
    review,
    roster_moves,
    scores,
    scoring_schemes,
    stand_ins,
    teams,
    tournaments,
    user_teams,
    weeks,
)
from dl_fantasy.routers._db import DbSession
from dl_fantasy.services import seed
from dl_fantasy.services.sync import schedule

logger = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
# Vite puts content-hashed files in dist/assets/, so a given URL never changes
# and browsers can cache it for good.
IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
# Anything else is checked for changes each time. The page above all: an old one asks
# for assets that the next build removed.
REVALIDATE = {"Cache-Control": "no-cache"}
# What the page may load. Should someone manage to put a script in it, the browser
# won't run it.
PAGE = REVALIDATE | {
    "Content-Security-Policy": (
        "default-src 'self'; "
        "img-src 'self' https://*.steamstatic.com; "
        "frame-src https://player.twitch.tv; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    )
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Make sure a default scheme, the seed items and the schedules always exist, so
    # drafting and scoring work out of the box; idempotent and non-overwriting.
    with SessionLocal() as db:
        seed.seed_default_scoring(db)
        schedule.ensure_schedules(db)
    yield


app = FastAPI(
    title="dl-fantasy",
    description="Fantasy drafts for Deadlock's weekly Night Shift tournaments.",
    version=version("dl-fantasy"),
    lifespan=lifespan,
)
app.add_middleware(LimitBody)
app.add_middleware(SecurityHeaders)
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
api.include_router(user_teams.router)
api.include_router(scoring_schemes.router)
api.include_router(items.router)
api.include_router(item_sets.router)
api.include_router(scores.router)
api.include_router(weeks.router)
api.include_router(leaderboards.router)
api.include_router(review.router)
api.include_router(stand_ins.router)
api.include_router(roster_moves.router)


@api.get("/health")
def health(db: DbSession) -> dict[str, str]:
    """Whether the app can reach its database. Docker asks this every so often."""
    db.execute(select(1))
    return {"status": "ok"}


@api.get("/{path:path}", include_in_schema=False)
def unknown_api_path(path: str) -> None:
    """Without this, a mistyped API path would get the frontend's HTML."""
    raise HTTPException(status_code=404, detail=f"No such API path: /api/{path}")


app.include_router(api)


@app.exception_handler(RequestValidationError)
async def refuse_invalid_request(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    """FastAPI's response, but without the input it repeats.

    That can be megabytes long, or something JSON can't express, such as NaN.
    """
    detail = [
        {key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()
    ]
    return JSONResponse(
        {"detail": detail}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT
    )


@app.exception_handler(IntegrityError)
async def report_conflict(request: Request, exc: IntegrityError) -> JSONResponse:
    """For what the routes can't check: someone else saving at the very same time."""
    logger.warning("%s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        {"detail": "This conflicts with another change. Reload and try again."},
        status_code=status.HTTP_409_CONFLICT,
    )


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
    is_asset = full_path.startswith("assets/")
    if inside and target.is_file() and target != index_html.resolve():
        return FileResponse(target, headers=IMMUTABLE if is_asset else REVALIDATE)
    if is_asset:
        # From a page that is older than this build. HTML would only confuse it.
        return JSONResponse({"detail": "No such file"}, status_code=404)
    return FileResponse(index_html, headers=PAGE)
