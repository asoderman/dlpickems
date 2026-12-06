from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Player, Team
from dl_fantasy.services import steam_ids

router = APIRouter(prefix="/players", tags=["players"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=schemas.Player, status_code=status.HTTP_201_CREATED)
def create_player(payload: schemas.PlayerCreate, db: DbSession) -> Player:
    if payload.team_id is not None and db.get(Team, payload.team_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    if payload.account_id is not None and _account_id_taken(db, payload.account_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account id is already assigned to another player",
        )
    player = Player(
        name=payload.name, team_id=payload.team_id, account_id=payload.account_id
    )
    db.add(player)
    db.commit()
    db.refresh(player)
    return player


@router.patch("/{player_id}", response_model=schemas.Player)
def update_player(
    player_id: int, payload: schemas.PlayerPatch, db: DbSession
) -> Player:
    """Update editable player fields: name, team, and Steam account id.

    Only fields present in the request are applied, so an explicit ``null``
    team_id/account_id clears the value while an omitted field is untouched.
    """
    player = db.get(Player, player_id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Player not found"
        )

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        player.name = payload.name
    if "team_id" in fields:
        if payload.team_id is not None and db.get(Team, payload.team_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
            )
        player.team_id = payload.team_id
    if "account_id" in fields:
        if payload.account_id is not None and _account_id_taken(
            db, payload.account_id, player_id
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Account id is already assigned to another player",
            )
        player.account_id = payload.account_id
    if "steam_profile_url" in fields and payload.steam_profile_url is not None:
        profile_url = payload.steam_profile_url.strip()
        if profile_url:
            try:
                account_id = steam_ids.resolve_steam_profile_url(profile_url)
            except steam_ids.SteamUrlError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                ) from None
            if _account_id_taken(db, account_id, player_id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Account id is already assigned to another player",
                )
            player.account_id = account_id

    db.commit()
    db.refresh(player)
    return player


def _account_id_taken(
    db: Session, account_id: int, exclude_player_id: int | None = None
) -> bool:
    query = select(Player.id).where(Player.account_id == account_id)
    if exclude_player_id is not None:
        query = query.where(Player.id != exclude_player_id)
    return db.scalar(query) is not None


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
