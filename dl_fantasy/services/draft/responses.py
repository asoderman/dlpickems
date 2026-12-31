"""Drafts and teams as the API returns them."""

from collections.abc import Mapping, Sequence
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import (
    Item,
    OfferEntry,
    Player,
    Region,
    Tournament,
    User,
    UserTeam,
    UserTeamPlayer,
)
from dl_fantasy.services import heroes, match_history, results, stand_ins, weeks
from dl_fantasy.services.draft.offers import MIN_PRICE, PRICE_PER_GAME
from dl_fantasy.services.draft.user_teams import can_fill

# How many of a player's latest matches are shown when drafting them.
RECENT_MATCHES = 3


def recent_matches(
    db: Session, player_id: int, hero_names: dict[int, str]
) -> list[schemas.RecentMatch]:
    """The player's latest matches, newest first."""
    rows = db.execute(
        match_history.stats_with_participants(player_id).limit(RECENT_MATCHES)
    )
    return [
        schemas.RecentMatch(
            match_id=match.id,
            date_played=match.date_played,
            hero_id=None if participant is None else participant.hero_id,
            hero=(
                None
                if participant is None
                else hero_names.get(participant.hero_id or 0)
            ),
            kills=stats.kills,
            deaths=stats.deaths,
            assists=stats.assists,
        )
        for stats, match, participant in rows
    ]


def qualifier_name(region: Region | None) -> str:
    return " ".join(
        ["Random", *([region.value] if region else []), "qualifying player"]
    )


def _price_parts(entry: OfferEntry, items: Sequence[Item]) -> list[schemas.PricePart]:
    if entry["price"] == 0:
        return []
    # Offers from before item prices were stored use the current ones.
    paid = dict(zip(entry["item_ids"], entry.get("item_prices", []), strict=False))
    # A qualifying player's item is free.
    free = entry["player_id"] is None
    parts = [
        schemas.PricePart(
            label=item.name,
            item_id=item.id,
            price=0 if free else paid.get(item.id, item.price),
        )
        for item in items
    ]
    base = entry["price"] - sum(part.price for part in parts)
    if base < MIN_PRICE:
        return []
    label = (
        f"{base // PRICE_PER_GAME} games last week" if base > MIN_PRICE else "Player"
    )
    return [schemas.PricePart(label=label, price=base), *parts]


def _team_id(player: Player | None, stand_in_teams: Mapping[int, int]) -> int | None:
    """The team they play for that week, which a stand-in isn't on."""
    if player is None:
        return None
    return stand_in_teams.get(player.id, player.team_id)


def offer_to_schema(
    db: Session, offer: list[OfferEntry], stand_in_teams: Mapping[int, int]
) -> list[schemas.DraftPlayer]:
    hero_names = heroes.load_names()
    result: list[schemas.DraftPlayer] = []
    for choice, entry in enumerate(offer):
        player = (
            None if entry["player_id"] is None else db.get(Player, entry["player_id"])
        )
        tournament = (
            None
            if entry["qualifier_id"] is None
            else db.get(Tournament, entry["qualifier_id"])
        )
        region = None if tournament is None else tournament.region
        items = db.scalars(
            select(Item).where(Item.id.in_(entry["item_ids"])).order_by(Item.id)
        ).all()
        result.append(
            schemas.DraftPlayer(
                choice=choice,
                id=None if player is None else player.id,
                name=qualifier_name(region) if player is None else player.name,
                team_id=_team_id(player, stand_in_teams),
                qualifier_region=region,
                price=entry["price"],
                price_parts=_price_parts(entry, items),
                items=[schemas.Item.model_validate(item) for item in items],
                recent_matches=(
                    [] if player is None else recent_matches(db, player.id, hero_names)
                ),
            )
        )
    return result


def _plan_of(db: Session, starts_on: date) -> weeks.WeekPlan | None:
    return next((p for p in weeks.plans(db) if p.starts_on == starts_on), None)


def draft_to_schema(db: Session, team: UserTeam | None) -> schemas.Draft:
    if team is None:
        return schemas.Draft(team=None, souls=0, offer_id=0)
    plan = None if team.week is None else _plan_of(db, team.week.starts_on)
    playing = {} if plan is None else stand_ins.teams_in(db, plan)
    return schemas.Draft(
        team=user_team_to_schema(team, playing),
        souls=team.souls,
        autofilled=team.autofilled,
        offer_id=team.offer_number,
        offer=offer_to_schema(db, team.offer, playing),
        can_fill=can_fill(team),
    )


def _drafted_player(
    row: UserTeamPlayer, stand_in_teams: Mapping[int, int]
) -> schemas.DraftedPlayer:
    region = None if row.qualifier is None else row.qualifier.region
    return schemas.DraftedPlayer(
        slot_id=row.id,
        id=row.player_id,
        name=qualifier_name(region) if row.player is None else row.player.name,
        team_id=_team_id(row.player, stand_in_teams),
        qualifier_region=region,
        price=row.price,
        items=[schemas.Item.model_validate(item) for item in row.items],
    )


def user_team_to_schema(
    team: UserTeam, stand_in_teams: Mapping[int, int] | None = None
) -> schemas.UserTeam:
    return schemas.UserTeam(
        id=team.id,
        name=team.name,
        user_id=team.user_id,
        players=[_drafted_player(row, stand_in_teams or {}) for row in team.roster],
    )


def visible_teams(
    db: Session, teams: list[UserTeam], viewer: User | None
) -> list[schemas.UserTeam]:
    """Teams as others may see them: without the players until their week locks."""
    at = weeks.now()
    by_monday = {plan.starts_on: plan for plan in weeks.plans(db)}
    places = results.standings(
        db, {team.week_id for team in teams if team.week_id is not None}
    )
    result: list[schemas.UserTeam] = []
    for team in teams:
        plan = None if team.week is None else by_monday.get(team.week.starts_on)
        shown = user_team_to_schema(
            team, None if plan is None else stand_ins.teams_in(db, plan)
        )
        shown.owner_name = team.user.display_name
        if team.week is not None:
            shown.week_name = None if plan is None else plan.name
            shown.week_starts_on = None if plan is None else plan.starts_on
            own = viewer is not None and viewer.id == team.user_id
            if not own and (plan is None or plan.locks_at > at):
                shown.hidden = True
                shown.players = []
            elif team.score is not None:
                shown.score = team.score.total
                shown.breakdown = team.score.breakdown.get("players", [])
                shown.standing = places.get(team.id)
                shown.other_scores = results.other_scores(db, team)
                shown.final = team.week.closed
        result.append(shown)
    return result
