from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Player, PlayerAccount, Team
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._checks import resolve_profile_url
from dl_fantasy.routers._db import DbSession, get_or_404, not_found
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import (
    accounts,
    avatars,
    deletion,
    heroes,
    match_history,
    rosters,
    team_history,
    weeks,
)
from dl_fantasy.services.draft import changes

router = APIRouter(prefix="/players", tags=["players"])


@router.post(
    "",
    response_model=schemas.Player,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
def create_player(payload: schemas.PlayerCreate, db: DbSession) -> Player:
    if payload.team_id is not None and db.get(Team, payload.team_id) is None:
        raise not_found("Team")
    profile_url = (payload.steam_profile_url or "").strip()
    account_id = resolve_profile_url(profile_url) if profile_url else payload.account_id
    if account_id is not None and _account_id_taken(db, account_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account id is already assigned to another player",
        )
    player = Player(name=payload.name, team_id=payload.team_id)
    db.add(player)
    db.flush()
    if account_id is not None:
        accounts.link_account(db, player, account_id, primary=True)
    db.commit()
    db.refresh(player)
    return player


@router.patch("/{player_id}", response_model=schemas.Player, dependencies=[AdminOnly])
@retry_if_changed
def update_player(
    player_id: schemas.Int32, payload: schemas.PlayerPatch, db: DbSession
) -> Player:
    """Update editable player fields: name, team, and Steam account id.

    Only fields present in the request are applied, so an explicit ``null``
    team_id/account_id clears the value while an omitted field is untouched.
    A new account becomes the main one and earlier accounts stay linked.
    """
    player = get_or_404(db, Player, player_id, "Player")

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        player.name = payload.name
    since = payload.team_since
    if since is not None and since > datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The team date can't be in the future",
        )
    if "team_id" in fields or since is not None:
        team_id = payload.team_id if "team_id" in fields else player.team_id
        if team_id is not None and db.get(Team, team_id) is None:
            raise not_found("Team")
        rosters.change_team(
            db,
            player,
            team_id,
            effective_at=since,
        )
        changes.drop_absent_players(db, {player.id})
    if "account_id" in fields:
        if payload.account_id is not None and _account_id_taken(
            db, payload.account_id, player_id
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Account id is already assigned to another player",
            )
        if payload.account_id is not None:
            accounts.link_account(db, player, payload.account_id, primary=True)
        elif player.account_id is not None:
            accounts.unlink_account(db, player, player.account_id)
    if "steam_profile_url" in fields and payload.steam_profile_url is not None:
        profile_url = payload.steam_profile_url.strip()
        if profile_url:
            account_id = resolve_profile_url(profile_url)
            if _account_id_taken(db, account_id, player_id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Account id is already assigned to another player",
                )
            accounts.link_account(db, player, account_id, primary=True)

    db.commit()
    db.refresh(player)
    return player


def _account_id_taken(
    db: Session, account_id: int, exclude_player_id: int | None = None
) -> bool:
    query = select(PlayerAccount.id).where(PlayerAccount.account_id == account_id)
    if exclude_player_id is not None:
        query = query.where(PlayerAccount.player_id != exclude_player_id)
    return db.scalar(query) is not None


def _accounts_of(db: Session, player: Player) -> schemas.PlayerAccounts:
    ids = db.scalars(
        select(PlayerAccount.account_id)
        .where(PlayerAccount.player_id == player.id)
        .order_by(PlayerAccount.id)
    )
    return schemas.PlayerAccounts(
        account_ids=sorted(ids, key=lambda aid: aid != player.account_id)
    )


@router.get(
    "/{player_id}/accounts",
    response_model=schemas.PlayerAccounts,
    dependencies=[AdminOnly],
)
def list_player_accounts(
    player_id: schemas.Int32, db: DbSession
) -> schemas.PlayerAccounts:
    return _accounts_of(db, get_player(player_id, db))


@router.post(
    "/{player_id}/accounts",
    response_model=schemas.PlayerAccounts,
    dependencies=[AdminOnly],
)
def add_player_account(
    player_id: schemas.Int32, payload: schemas.PlayerAccountAdd, db: DbSession
) -> schemas.PlayerAccounts:
    """Link another Steam account; matches it already played are filled in."""
    player = get_player(player_id, db)
    url = (payload.steam_profile_url or "").strip()
    account_id = resolve_profile_url(url) if url else payload.account_id
    if account_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter a Steam account id or profile URL",
        )
    try:
        accounts.link_account(db, player, account_id)
    except accounts.AccountTakenError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
    db.commit()
    return _accounts_of(db, player)


@router.delete(
    "/{player_id}/accounts/{account_id}",
    response_model=schemas.PlayerAccounts,
    dependencies=[AdminOnly],
)
def remove_player_account(
    player_id: schemas.Int32, account_id: schemas.AccountId, db: DbSession
) -> schemas.PlayerAccounts:
    """Unlink an account, removing the stats it brought to this player."""
    player = get_player(player_id, db)
    accounts.unlink_account(db, player, account_id)
    db.commit()
    return _accounts_of(db, player)


@router.get("", response_model=list[schemas.Player])
def list_players(db: DbSession) -> list[Player]:
    return list(db.scalars(select(Player).order_by(Player.id)))


@router.get("/{player_id}", response_model=schemas.Player)
def get_player(player_id: schemas.Int32, db: DbSession) -> Player:
    player = get_or_404(db, Player, player_id, "Player")
    return player


@router.get("/{player_id}/matches", response_model=list[schemas.PlayerMatch])
def list_player_matches(
    player_id: schemas.Int32, db: DbSession
) -> list[schemas.PlayerMatch]:
    _ = get_player(player_id, db)
    return match_history.player_matches(db, player_id, heroes.load_names())


@router.get("/{player_id}/weeks/{starts_on}", response_model=schemas.PlayerWeek)
def get_player_week(
    player_id: schemas.Int32, starts_on: date, db: DbSession
) -> schemas.PlayerWeek:
    """The matches that count for a player's score of a week."""
    _ = get_player(player_id, db)
    plan = next((p for p in weeks.plans(db) if p.starts_on == starts_on), None)
    if plan is None:
        raise not_found("Week")
    return schemas.PlayerWeek(
        week_name=plan.name,
        matches=match_history.counted_matches(
            db, player_id, heroes.load_names(), plan.tournament_ids
        ),
    )


@router.get("/{player_id}/history", response_model=list[schemas.PlayerSpell])
def get_player_history(
    player_id: schemas.Int32, db: DbSession
) -> list[schemas.PlayerSpell]:
    """The teams a player was on or stood in for, latest first."""
    return team_history.of_player(db, get_player(player_id, db))


def _avatar_accounts(
    player_id: schemas.Int32, db: DbSession
) -> tuple[int | None, list[int]]:
    """The player's main account, and every player's to look up with it."""
    account_id = get_player(player_id, db).account_id
    everyone = db.scalars(select(Player.account_id)).all()
    db.commit()  # don't hold a connection while the avatar is looked up
    return account_id, [aid for aid in everyone if aid is not None]


@router.get("/{player_id}/avatar", response_class=RedirectResponse)
async def get_player_avatar(
    player_accounts: Annotated[tuple[int | None, list[int]], Depends(_avatar_accounts)],
) -> RedirectResponse:
    """Redirect to the player's Steam avatar.

    Apart from the player data so that pages never wait for Steam: images load
    by themselves, with a placeholder until they do.
    """
    account_id, everyone = player_accounts
    url = None if account_id is None else await avatars.avatar_url(account_id, everyone)
    if url is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Player has no avatar"
        )
    return RedirectResponse(
        url,
        status_code=status.HTTP_302_FOUND,
        # The URL names the player, whose account can change.
        headers={"Cache-Control": "no-cache"},
    )


@router.delete(
    "/{player_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_player(player_id: schemas.Int32, db: DbSession) -> None:
    deletion.delete_player(db, get_player(player_id, db))
    db.commit()
