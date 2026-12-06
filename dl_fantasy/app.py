from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from dl_fantasy.db import create_tables
from dl_fantasy.routers import (
    draft,
    matches,
    players,
    teams,
    tournaments,
    user_teams,
    users,
)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_tables()
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(draft.router)
app.include_router(teams.router)
app.include_router(players.router)
app.include_router(matches.router)
app.include_router(tournaments.router)
app.include_router(users.router)
app.include_router(user_teams.router)


@app.get("/{full_path:path}", include_in_schema=False, response_model=None)
def serve_frontend(full_path: str) -> FileResponse | JSONResponse:
    """Serve the built frontend for any non-API path.

    Serves static files (JS/CSS/favicon) directly from the Vite build and
    falls back to index.html so client-side routes (e.g. /players/1) work on
    refresh. Registered after the API routes, so /teams, /players, /users and
    /user-teams still hit the API first.
    """
    index_html = FRONTEND_DIST / "index.html"
    if not index_html.is_file():
        return JSONResponse({"detail": "Frontend not built"}, status_code=404)
    target = FRONTEND_DIST / full_path
    if full_path and target.is_file():
        return FileResponse(target)
    return FileResponse(index_html)
