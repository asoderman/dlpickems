"""The history of players changing teams. ``players`` has the route that adds to it."""

from fastapi import APIRouter, HTTPException, status

from dl_fantasy import schemas
from dl_fantasy.models import Player, RosterChange
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._db import DbSession, get_or_404
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import rosters, team_history
from dl_fantasy.services.draft import changes

router = APIRouter(
    prefix="/roster-moves", tags=["roster-moves"], dependencies=[AdminOnly]
)


@router.get("", response_model=list[schemas.RosterMove])
def list_moves(db: DbSession) -> list[schemas.RosterMove]:
    return team_history.moves(db)


@router.delete("/{move_id}", status_code=status.HTTP_204_NO_CONTENT)
@retry_if_changed
def undo_move(move_id: schemas.Int32, db: DbSession) -> None:
    """Put a player back on the team they were on before their latest move."""
    change = get_or_404(db, RosterChange, move_id, "Roster move")
    player = get_or_404(db, Player, change.player_id, "Player")
    try:
        rosters.undo_change(db, player, change)
    except rosters.UndoError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
    changes.drop_absent_players(db, {player.id})
    db.commit()
