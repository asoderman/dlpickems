from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Player, Team

router = APIRouter(prefix="/players", tags=["players"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=schemas.Player, status_code=status.HTTP_201_CREATED)
def create_player(payload: schemas.PlayerCreate, db: DbSession) -> Player:
    if payload.team_id is not None and db.get(Team, payload.team_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    player = Player(name=payload.name, team_id=payload.team_id)
    db.add(player)
    db.commit()
    db.refresh(player)
    return player


@router.get("", response_model=list[schemas.Player])
def list_players(db: DbSession) -> list[Player]:
    return list(db.scalars(select(Player).order_by(Player.id)))


@router.get("/{player_id}", response_model=schemas.Player)
def get_player(player_id: int, db: DbSession) -> Player:
    player = db.get(Player, player_id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Player not found"
        )
    return player
