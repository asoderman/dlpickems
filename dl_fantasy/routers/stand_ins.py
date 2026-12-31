"""Players who are out for a while, and who plays instead."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Player, StandIn, Team
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._checks import resolve_profile_url
from dl_fantasy.routers._db import DbSession, get_or_404
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import accounts, stand_ins, team_history, weeks
from dl_fantasy.services.draft import changes

router = APIRouter(prefix="/stand-ins", tags=["stand-ins"])

# Of a request: they are about the player rather than the entry.
NOT_COLUMNS = set(schemas.StandInPlayer.model_fields)


def _check(db: Session, entry: StandIn, *, roster: bool = True) -> None:
    try:
        stand_ins.check(db, entry, roster=roster)
    except stand_ins.StandInError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None


def _check_player(db: Session, player_id: int | None) -> None:
    if player_id is not None:
        _ = get_or_404(db, Player, player_id, "Player")


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _add_player(db: Session, name: str) -> Player:
    """Someone who only stands in, so without a team."""
    # Compared here, since SQLite only knows the capitals of ASCII letters.
    same = name.casefold()
    names = db.scalars(select(Player.name))
    existing = next((other for other in names if other.casefold() == same), None)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"There already is a player called {existing}; choose them instead",
        )
    player = Player(name=name)
    db.add(player)
    db.flush()
    return player


def _account_of(payload: schemas.StandInPlayer) -> int | None:
    url = (payload.steam_profile_url or "").strip()
    return resolve_profile_url(url) if url else payload.account_id


def _link(db: Session, player_id: int | None, account_id: int | None) -> None:
    """Fill in the matches a stand-in played on an account nobody had."""
    if account_id is None:
        return
    if player_id is None:
        raise _bad_request("Choose who stands in to link their Steam account")
    try:
        accounts.link_account(
            db, get_or_404(db, Player, player_id, "Player"), account_id
        )
    except accounts.AccountTakenError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None


def _players_of(entry: StandIn) -> set[int]:
    return {id_ for id_ in (entry.absent_id, entry.player_id) if id_ is not None}


@router.get("", response_model=list[schemas.StandIn])
def list_stand_ins(db: DbSession) -> list[schemas.StandIn]:
    """Past, current and upcoming ones, latest first."""
    return team_history.entries(db)


@router.get(
    "/unrecorded", response_model=list[schemas.Absence], dependencies=[AdminOnly]
)
def list_unrecorded(db: DbSession) -> list[schemas.Absence]:
    """Who missed an event their team played, unless an entry says so."""
    return [
        schemas.Absence(
            tournament_id=row.tournament.id,
            tournament_name=row.tournament.name,
            starts_at=row.event.starts_at,
            ends_at=row.event.ends_at,
            team=schemas.TeamSummary.model_validate(row.team),
            missing=[schemas.PlayerSummary.model_validate(p) for p in row.missing],
            extra=[schemas.PlayerSummary.model_validate(p) for p in row.extra],
            unknown=[
                schemas.UnknownAccount(account_id=account_id, match_ids=match_ids)
                for account_id, match_ids in row.unknown.items()
            ],
        )
        for row in stand_ins.unrecorded(db)
    ]


@router.get(
    "/unknown-accounts",
    response_model=list[schemas.UnknownAccounts],
    dependencies=[AdminOnly],
)
def list_unknown_accounts(db: DbSession) -> list[schemas.UnknownAccounts]:
    """Whom a stand-in could turn out to be, per event and team."""
    return [
        schemas.UnknownAccounts(
            team_id=team_id,
            starts_at=event.starts_at,
            unknown=[
                schemas.UnknownAccount(account_id=account_id, match_ids=match_ids)
                for account_id, match_ids in played.unknown.items()
            ],
            played=sorted(played.players),
        )
        for team_id, event, played in stand_ins.unknown_accounts(db)
    ]


@router.post(
    "",
    response_model=schemas.StandIn,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
@retry_if_changed
def create_stand_in(payload: schemas.StandInCreate, db: DbSession) -> schemas.StandIn:
    """Users keep a player who is out: they get the points of the stand-in."""
    _ = get_or_404(db, Team, payload.team_id, "Team")
    _check_player(db, payload.absent_id)
    _check_player(db, payload.player_id)
    account_id = _account_of(payload)
    entry = StandIn(**payload.model_dump(exclude=NOT_COLUMNS))
    if payload.new_player_name is not None:
        entry.player_id = _add_player(db, payload.new_player_name).id
    _check(db, entry)
    _link(db, entry.player_id, account_id)
    db.add(entry)
    db.flush()
    changes.drop_absent_players(db, _players_of(entry))
    db.commit()
    return team_history.entry_to_schema(entry, weeks.now())


@router.patch("/{entry_id}", response_model=schemas.StandIn, dependencies=[AdminOnly])
@retry_if_changed
def update_stand_in(
    entry_id: schemas.Int32, payload: schemas.StandInPatch, db: DbSession
) -> schemas.StandIn:
    entry = get_or_404(db, StandIn, entry_id, "Stand-in")
    before = _players_of(entry)
    checked = (entry.absent_id, entry.starts_at)
    account_id = _account_of(payload)
    fields = payload.model_dump(exclude_unset=True, exclude=NOT_COLUMNS)
    if fields.get("starts_at", entry.starts_at) is None:
        del fields["starts_at"]  # it has to have one
    _check_player(db, fields.get("absent_id"))
    _check_player(db, fields.get("player_id"))
    if payload.new_player_name is not None:
        # Before the entry changes: this flushes, and an entry can't be of nobody.
        fields["player_id"] = _add_player(db, payload.new_player_name).id
    for name, value in fields.items():
        setattr(entry, name, value)
    # Sessions don't flush by themselves here, so this still reads the other entries.
    # Someone who left the team since must not keep the entry from being ended.
    _check(db, entry, roster=(entry.absent_id, entry.starts_at) != checked)
    _link(db, entry.player_id, account_id)
    db.flush()
    db.expire(entry, ["absent", "player"])
    changes.drop_absent_players(db, before | _players_of(entry))
    db.commit()
    return team_history.entry_to_schema(entry, weeks.now())


@router.delete(
    "/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_stand_in(entry_id: schemas.Int32, db: DbSession) -> None:
    entry = get_or_404(db, StandIn, entry_id, "Stand-in")
    affected = _players_of(entry)
    db.delete(entry)
    db.flush()
    changes.drop_absent_players(db, affected)
    db.commit()
