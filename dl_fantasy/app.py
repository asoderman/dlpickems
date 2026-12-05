from contextlib import asynccontextmanager

from fastapi import FastAPI

from dl_fantasy.db import create_tables
from dl_fantasy.routers import players, teams, user_teams, users


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_tables()
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(teams.router)
app.include_router(players.router)
app.include_router(users.router)
app.include_router(user_teams.router)


@app.get("/")
def read_root():
    return {"message": "Hello, world"}
