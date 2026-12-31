import re
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Literal
from urllib.parse import urlsplit
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from dl_fantasy.models import ITEM_PRICES, Region, Stat, UserRole
from dl_fantasy.models.match import Match as MatchModel
from dl_fantasy.services.weeks import WeekStatus
from dl_fantasy.utc import as_utc


def _deadfrag_url(value: str | None) -> str | None:
    """These become links in the admin pages, so only allow Deadfrag's site."""
    if not value:
        return None
    # Browsers read "\\" as "/" and drop some whitespace, so they could open another
    # site than the one checked here. Comparing the whole netloc also rules out
    # user names and ports.
    parts = urlsplit(value)
    if (
        re.search(r"[\\\s\x00-\x1f]", value)
        or parts.scheme != "https"
        or parts.netloc.lower() not in ("deadfrag.com", "www.deadfrag.com")
    ):
        raise ValueError("must be an https://www.deadfrag.com link")
    return value


def _timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("unknown time zone")
    return value


def _plausible[T: date](value: T) -> T:
    """Catch mistyped years, which would have the sync search impossible dates."""
    if not 2024 <= value.year <= 2100:
        raise ValueError("the year must be between 2024 and 2100")
    return value


# As in "Deadlock Night Shift #70". ``schedule`` reads up to six digits from a name.
SeriesNumber = Annotated[int, Field(ge=1, le=999_999)]

# A time in a request. Checked first: the years 1 and 9999 can't change time zone.
UtcTime = Annotated[datetime, AfterValidator(_plausible), AfterValidator(as_utc)]

# What an integer column can hold. Looking up a larger number is an error in the
# database, so refuse it first.
Int32 = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]

# Valve's id of a match, which needs a larger column.
ValveMatchId = Annotated[int, Field(gt=0, le=2**63 - 1)]

# A Steam id3. Longer numbers are SteamID64s, which have to be converted first.
AccountId = Annotated[int, Field(gt=0, le=0xFFFFFFFF)]

DeadfragUrl = Annotated[
    str | None, Field(max_length=256), AfterValidator(_deadfrag_url)
]


def _item_price(value: int) -> int:
    if value not in ITEM_PRICES:
        raise ValueError(f"must be one of {', '.join(map(str, ITEM_PRICES))}")
    return value


ItemPrice = Annotated[Int32, AfterValidator(_item_price)]


# Far beyond any sensible effect, but keeps scores finite.
EffectValue = Annotated[float, Field(ge=-1000, le=1000, allow_inf_nan=False)]


class StatEffect(BaseModel):
    """One tunable effect an Item has on a single Stat."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    stat: Stat
    multiplier: EffectValue
    add_points: EffectValue


def _one_effect_per_stat(value: list[StatEffect]) -> list[StatEffect]:
    if len({effect.stat for effect in value}) < len(value):
        raise ValueError("an item can only have one effect per stat")
    return value


StatEffects = Annotated[list[StatEffect], AfterValidator(_one_effect_per_stat)]


class ItemSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Item(ItemSummary):
    description: str = ""
    icon: str | None = None
    price: int
    effects: list[StatEffect] = Field(default_factory=list)


class ItemText(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=255)
    icon: str | None = Field(default=None, max_length=64)


class ItemCreate(ItemText):
    price: ItemPrice = ITEM_PRICES[0]
    effects: StatEffects = Field(default_factory=list)
    # Defaults to the active set.
    item_set_id: Int32 | None = None


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    # Explicit null clears the icon.
    icon: str | None = Field(default=None, max_length=64)
    price: ItemPrice | None = None
    effects: StatEffects | None = None


class ItemSetEntry(ItemText):
    """An item in a file. Its price and effects can't be left out by accident."""

    price: ItemPrice
    effects: StatEffects


def _unique_names(value: list[ItemSetEntry]) -> list[ItemSetEntry]:
    names = [item.name for item in value]
    if repeated := sorted({name for name in names if names.count(name) > 1}):
        raise ValueError(f"these items are listed twice: {', '.join(repeated)}")
    return value


ItemSetEntries = Annotated[
    list[ItemSetEntry], Field(max_length=500), AfterValidator(_unique_names)
]
ItemSetName = Annotated[str, Field(min_length=1, max_length=64)]


class ItemSetFile(BaseModel):
    """What the admin page exports and imports; ``seed_data/items.json`` is one."""

    format: Literal["dl-fantasy-items"]
    version: Annotated[int, Field(ge=1, le=1)]
    name: ItemSetName
    items: ItemSetEntries


class ItemSetCreate(BaseModel):
    name: ItemSetName
    items: ItemSetEntries = Field(default_factory=list)


class ItemSetPatch(BaseModel):
    name: ItemSetName


class ItemSetSummary(BaseModel):
    id: int
    name: str
    is_active: bool
    # How many items it has.
    size: int


class ScoringSchemeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    points: dict[Stat, Int32] | None = None
    is_default: bool = False


class ScoringSchemePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    points: dict[Stat, Int32] | None = None
    is_default: bool | None = None


class ScoringSchemeSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    points: dict[Stat, int]
    is_default: bool


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class PlayerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    team_id: Int32 | None = None
    account_id: AccountId | None = None
    # Resolved to an account id, overriding ``account_id``, as in PlayerPatch.
    steam_profile_url: str | None = None


class PlayerPatch(BaseModel):
    """Editable player fields. All optional: only provided fields change.

    ``team_id`` and ``account_id`` accept ``null`` to clear the value; omitted
    fields are left untouched by the router (``model_fields_set``). When
    ``steam_profile_url`` is provided, it is resolved to an account id and
    overrides ``account_id``. ``team_since`` is when they joined that team, which
    may be the one they are already on; it defaults to now.
    """

    name: str | None = Field(default=None, min_length=1, max_length=32)
    team_id: Int32 | None = None
    team_since: UtcTime | None = None
    account_id: AccountId | None = None
    steam_profile_url: str | None = None


class TeamPatch(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class TeamDetails(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    region: Region | None = None
    deadfrag_url: DeadfragUrl = None


class TeamDetailsRow(TeamDetails):
    team_id: int


class PlayerSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Player(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    team_id: int | None
    account_id: int | None


class PlayerAccounts(BaseModel):
    """A player's Steam accounts; the primary one is listed first."""

    account_ids: list[int]


class PlayerAccountAdd(BaseModel):
    """A Steam account id, or a profile URL that resolves to one."""

    account_id: AccountId | None = None
    steam_profile_url: str | None = None


class TeamSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    logo_url: str | None = None


class Team(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    logo_url: str | None = None
    players: list[PlayerSummary] = Field(default_factory=list)


class StandInStatus(StrEnum):
    UPCOMING = "upcoming"
    CURRENT = "current"
    PAST = "past"


class StandIn(BaseModel):
    """A player who is out, who plays instead, or both."""

    id: int
    team: TeamSummary
    absent: PlayerSummary | None
    player: PlayerSummary | None
    starts_at: datetime
    # Null is until further notice.
    ends_at: datetime | None
    status: StandInStatus


class StandInPlayer(BaseModel):
    """What can be done about who stands in, together with saving the entry."""

    # Adds a player without a team, instead of choosing one with ``player_id``.
    new_player_name: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)
        ]
        | None
    ) = None
    # Linked to the stand-in for good. As in PlayerCreate, a profile URL wins.
    account_id: AccountId | None = None
    steam_profile_url: str | None = None


class StandInCreate(StandInPlayer):
    team_id: Int32
    absent_id: Int32 | None = None
    player_id: Int32 | None = None
    starts_at: UtcTime
    ends_at: UtcTime | None = None


class StandInPatch(StandInPlayer):
    """Only the fields in the request change; an explicit ``null`` clears one."""

    absent_id: Int32 | None = None
    player_id: Int32 | None = None
    starts_at: UtcTime | None = None
    ends_at: UtcTime | None = None


class UnknownAccount(BaseModel):
    account_id: int
    match_ids: list[int]


class UnknownAccounts(BaseModel):
    """Accounts without a player that played for a team in one event."""

    team_id: int
    # When the event started, which is what an entry has to cover.
    starts_at: datetime
    unknown: list[UnknownAccount]
    # The players who are known to have played for the team there.
    played: list[int]


class Absence(BaseModel):
    """Players who missed an event their team played, without an entry saying so."""

    tournament_id: int
    tournament_name: str
    starts_at: datetime
    ends_at: datetime
    team: TeamSummary
    missing: list[PlayerSummary]
    # Played for the team without being on it.
    extra: list[PlayerSummary]
    unknown: list[UnknownAccount]


class RosterMove(BaseModel):
    id: int
    player: PlayerSummary
    # Null for no team.
    from_team: TeamSummary | None
    to_team: TeamSummary | None
    # They came from a team that was deleted since.
    from_deleted_team: bool
    effective_at: datetime
    # Only the latest move of a player, unless its old team was deleted.
    can_undo: bool


class PastPlayer(BaseModel):
    player: PlayerSummary
    # Null when it isn't known.
    since: datetime | None
    until: datetime


class TeamHistory(BaseModel):
    """Who else played for a team."""

    # Latest first.
    past_players: list[PastPlayer]
    stand_ins: list[StandIn]


class PlayerSpell(BaseModel):
    """A time a player was on a team, or stood in for it."""

    team: TeamSummary
    since: datetime | None
    until: datetime | None
    stand_in: bool
    # Whom they replaced, if anyone.
    replaced: PlayerSummary | None = None


class RecentMatch(BaseModel):
    """How a player did in one match, as shown when drafting them."""

    match_id: int
    date_played: datetime
    hero_id: int | None
    hero: str | None
    kills: int
    deaths: int
    assists: int


class PlayerMatch(RecentMatch):
    """One match in a player's history, from their side."""

    player_damage: int
    healing: int
    net_worth: int
    # Null when it is unknown which side they played on.
    team: TeamSummary | None
    opponent: TeamSummary | None
    won: bool | None
    tournament_name: str | None
    # Who played it for them, among the matches a score is made of.
    stand_in: PlayerSummary | None = None


class PlayerWeek(BaseModel):
    """The matches a player's score of one week is made of."""

    week_name: str
    # Newest first.
    matches: list[PlayerMatch]


class DraftedPlayer(BaseModel):
    """A player on a user's team, with what they were drafted with."""

    # Their place on the team; what to name when selling them.
    slot_id: int
    # Null for a random qualifying player whose team is not known yet.
    id: int | None
    name: str
    team_id: int | None
    # Set for random qualifying players, also once it is known who they are.
    qualifier_region: Region | None = None
    # Unknown for players that were not added through the draft.
    price: int | None
    items: list[Item] = Field(default_factory=list)


class PricePart(BaseModel):
    label: str
    # Set when this is the price of one of the items.
    item_id: int | None = None
    # 0 for an item that comes for free.
    price: int


class DraftPlayer(BaseModel):
    """A player on offer."""

    # Their position in the offer; what to name when drafting them.
    choice: int
    id: int | None
    name: str
    team_id: int | None
    qualifier_region: Region | None = None
    # Includes the items.
    price: int
    # What the price is made up of.
    price_parts: list[PricePart] = Field(default_factory=list)
    # Items offered alongside this player; they persist once drafted.
    items: list[Item] = Field(default_factory=list)
    # Newest first.
    recent_matches: list[RecentMatch] = Field(default_factory=list)


class DraftAccept(BaseModel):
    offer_id: Int32
    choice: Int32


class DraftReroll(BaseModel):
    offer_id: Int32


class DraftSell(BaseModel):
    slot_id: Int32


class WeekInfo(BaseModel):
    name: str
    # When the first region starts to play.
    starts_at: datetime
    # When teams can no longer be changed.
    locks_at: datetime
    status: WeekStatus


class DemoWeek(BaseModel):
    # Names the week in the demo's requests.
    starts_on: date
    name: str


class DraftInfo(BaseModel):
    """What anyone may know about drafting: the dates and the rules."""

    # Null when no event is planned.
    week: WeekInfo | None
    budget: int
    lock_minutes: int
    reroll_cost: int
    price_per_game: int
    twitch_channel: str
    # The weeks to try the demo with, newest first: those with results.
    demo_weeks: list[DemoWeek]


def _twitch_channel(value: str) -> str:
    """Accept a link to the channel as well as its name."""
    name = re.sub(r"^(https?://)?(www\.)?twitch\.tv/", "", value.strip()).rstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,25}", name):
        raise ValueError("not a Twitch channel")
    return name


class DraftSettings(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # For weeks nobody has drafted for yet; others keep theirs.
    budget: int
    lock_minutes: int
    twitch_channel: str


class DraftSettingsPatch(BaseModel):
    budget: int | None = Field(default=None, ge=800, le=1_000_000)
    lock_minutes: int | None = Field(default=None, ge=0, le=1440)
    twitch_channel: Annotated[str, AfterValidator(_twitch_channel)] | None = None


class DemoTeam(BaseModel):
    """Players the visitor already has. The demo stores nothing on the server."""

    # `DemoWeek.starts_on`; the latest week when left out.
    week: date | None = None
    player_ids: list[Int32] = Field(default_factory=list, max_length=6)


class DemoOfferRequest(DemoTeam):
    # The souls they would have after selling everyone; no limit when left out.
    reach: Int32 | None = None


class DemoPick(BaseModel):
    player_id: Int32
    item_ids: list[Int32] = Field(default_factory=list, max_length=2)


class DemoLineup(BaseModel):
    week: date | None = None
    players: list[DemoPick] = Field(min_length=1, max_length=6)


class AdminAdd(BaseModel):
    # A Steam id, or a profile URL that resolves to one.
    steam: str = Field(min_length=1, max_length=200)


class Standing(BaseModel):
    """Where a team ended up among everyone's teams of its week."""

    rank: int
    # How many teams were scored, this one included.
    drafts: int
    # The share of the other teams it beat, from 0 to 100, with ties counting half.
    # Null when it is the only one.
    percentile: float | None


class UserResult(BaseModel):
    """One of a user's scored weeks."""

    user_team_id: int
    week_name: str
    points: float
    standing: Standing
    # False while results can still come in.
    final: bool


class UserTeam(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    user_id: int
    # In the order they were drafted.
    players: list[DraftedPlayer] = Field(default_factory=list)
    owner_name: str | None = None
    week_name: str | None = None
    # Names the week in links to its matches.
    week_starts_on: date | None = None
    # The players are left out: others can't see them until the week locks.
    hidden: bool = False
    # Null until the week is scored.
    score: float | None = None
    standing: Standing | None = None
    # What the week's other teams got, lowest first, without saying whose it was.
    other_scores: list[float] = Field(default_factory=list)
    # False while results can still come in.
    final: bool = False
    # Per player, how ``score`` came about: a TestPlayerScore and its ``slot_id``.
    # Weeks scored before items were broken down lack ``base_total`` and
    # ``item_points``.
    breakdown: list[dict[str, Any]] = Field(default_factory=list)


class Draft(BaseModel):
    """The signed-in user's draft for the current week."""

    # Null when they have none, because the draft isn't open or they missed it.
    team: UserTeam | None
    souls: int
    # The team was filled at random, so it can't be changed any more.
    autofilled: bool = False
    offer_id: int
    # Empty when the team is full.
    offer: list[DraftPlayer] = Field(default_factory=list)
    # They can't afford anyone, so the empty places can be filled at random.
    can_fill: bool = False


class UserSummary(BaseModel):
    """An account as admins see it."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    steam_id: str
    display_name: str | None
    role: UserRole


class SignedInUser(BaseModel):
    """The visitor's own account."""

    id: int
    display_name: str | None
    is_admin: bool


class MatchImport(BaseModel):
    match_id: ValveMatchId
    # Re-fetch from deadlock-api.com even if a cached seed response exists.
    refresh: bool = False


class MatchStats(BaseModel):
    """What someone did in one match; see ``accounts.STAT_FIELDS``."""

    kills: int
    deaths: int
    assists: int
    player_damage: int
    healing: int
    net_worth: int
    objective_damage: int
    jungle_damage: int
    denies: int
    melee_kills: int
    ability_kills: int
    healing_prevented: int
    barrier: int
    damage_mitigated: int
    gun_damage: int
    spirit_damage: int
    melee_damage: int


class PlayerMatchStats(MatchStats):
    id: int
    player_id: int
    player_name: str


class MatchReimport(BaseModel):
    updated: int
    # Valve ids of matches that could not be fetched, which are unchanged.
    failed: list[int]


class MatchParticipant(MatchStats):
    """One account in a match, with its hero so an admin can recognise it."""

    account_id: int
    side: int
    hero_id: int | None
    hero: str | None
    player_id: int | None
    player_name: str | None
    # Picked for this match only, rather than through a linked account.
    manual: bool


class ParticipantAssign(BaseModel):
    """Who used an account. ``link`` also makes the account theirs for good."""

    player_id: Int32 | None
    link: bool = False


class MatchSummary(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_id: int
    team2_id: int
    team1_name: str
    team2_name: str
    team1_logo_url: str | None = None
    team2_logo_url: str | None = None
    tournament_id: int | None
    tournament_name: str | None
    # Which of team1 and team2 won. Both are null when the result is unknown.
    winner: Literal[1, 2] | None
    duration_s: int | None
    # Accounts without a player; above zero, the match's stats are incomplete.
    unmatched_accounts: int = 0

    @classmethod
    def from_match(cls, match: MatchModel) -> MatchSummary:
        """Serialize an ORM Match to a summary.

        Load it with ``match_history.SUMMARY_OPTIONS`` to avoid a query per field.
        """
        return cls(
            id=match.id,
            valve_match_id=match.valve_match_id,
            date_played=match.date_played,
            team1_id=match.team1_id,
            team2_id=match.team2_id,
            team1_name=match.team1.name,
            team2_name=match.team2.name,
            team1_logo_url=match.team1.logo_url,
            team2_logo_url=match.team2.logo_url,
            tournament_id=match.tournament_id,
            tournament_name=(
                None if match.tournament is None else match.tournament.name
            ),
            winner=match.winner,
            duration_s=match.duration_s,
            unmatched_accounts=match.unmatched_accounts,
        )


class Match(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_id: int
    team2_id: int
    team1_name: str
    team2_name: str
    team1_logo_url: str | None = None
    team2_logo_url: str | None = None
    tournament_id: int | None
    tournament_name: str | None
    # As in MatchSummary.
    winner: Literal[1, 2] | None
    duration_s: int | None
    player_stats: list[PlayerMatchStats] = Field(default_factory=list)
    participants: list[MatchParticipant] = Field(default_factory=list)


class TournamentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    region: Region | None = None
    starts_at: UtcTime | None = None
    team_ids: list[Int32] = Field(default_factory=list)


class TournamentPatch(BaseModel):
    """Editable tournament fields. All optional: only provided fields change.

    ``region`` accepts ``null`` to clear the value; omitted fields are left
    untouched by the router (``model_fields_set``). Moving ``starts_at`` keeps the
    length. Participants are added and removed rather than replaced as a list, so
    two edits in quick succession can't undo each other.
    """

    name: str | None = Field(default=None, min_length=1, max_length=128)
    region: Region | None = None
    starts_at: UtcTime | None = None
    add_team_ids: list[Int32] = Field(default_factory=list)
    remove_team_ids: list[Int32] = Field(default_factory=list)


class MatchTournament(BaseModel):
    """The tournament a match belongs to, or null for none."""

    tournament_id: Int32 | None


class TournamentAddMatch(BaseModel):
    match_id: Int32


class MissingWeek(BaseModel):
    """A Night Shift that was not added yet, to fill in the form with."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    number: int
    name: str
    starts_at: datetime


class TournamentSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    region: Region | None
    # Set once the tournament has a start time; its matches are reviewed there.
    event_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    # The teams taking part.
    team_ids: list[int] = Field(default_factory=list)
    # The Night Shift a week earlier, when it was not added.
    missing_before: MissingWeek | None = None


class Tournament(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    region: Region | None
    matches: list[MatchSummary] = Field(default_factory=list)


class TestPlayer(BaseModel):
    """A throwaway player (and their items) in an admin test lineup."""

    player_id: Int32
    item_ids: list[Int32] = Field(default_factory=list)


class TestScoreRequest(BaseModel):
    """Ephemeral scoring: pick a scheme, a set of matches (or tournament), and a
    temporary lineup. Nothing here is persisted."""

    scheme_id: Int32 | None = None  # falls back to the default scheme
    tournament_id: Int32 | None = None
    match_ids: list[Int32] = Field(default_factory=list)
    players: list[TestPlayer] = Field(default_factory=list)


class ItemPoints(BaseModel):
    """What an item added to a player's points, or cost them."""

    item_id: int
    name: str
    icon: str | None
    points: float


class StandInGames(PlayerSummary):
    # How many of the matches they played.
    games: int


class TestPlayerScore(BaseModel):
    player_id: int
    player_name: str
    items: list[str] = Field(default_factory=list)
    # How many matches the stats add up.
    games: int
    stats: dict[str, int] = Field(default_factory=dict)
    points: dict[str, float] = Field(default_factory=dict)
    total: float
    # The points without items.
    base_total: float
    item_points: list[ItemPoints] = Field(default_factory=list)
    # Who played some of these matches for them.
    stand_ins: list[StandInGames] = Field(default_factory=list)


class TestScoreResult(BaseModel):
    scheme_name: str
    total: float
    players: list[TestPlayerScore] = Field(default_factory=list)


class DemoResult(TestScoreResult):
    # Compared with this many simulated drafts; see ``Standing``.
    percentile: float | None
    sample_size: int
    # What those drafts got, lowest first.
    other_scores: list[float]


class WeekSummary(BaseModel):
    """A week people drafted for, as admins see it."""

    # Null when nobody has started a draft.
    id: int | None
    # Names the week when scoring it.
    starts_on: date
    name: str
    status: WeekStatus
    ends_at: datetime
    budget: int
    # User teams with at least one player.
    teams: int
    matches: int
    # The regions whose matches are not all imported.
    missing: list[Region]
    scored_at: datetime | None
    # Scoring it again could change the scores.
    outdated: bool
    # Done, so the next draft can open.
    closed: bool


class AdminDraft(BaseModel):
    """What a user drafted for a week, for admins to correct."""

    id: int
    user_id: int
    user_name: str | None
    souls: int
    autofilled: bool
    players: list[DraftedPlayer]
    # Null until the week is scored.
    score: float | None


class SoulsGift(BaseModel):
    # Negative to take souls away.
    amount: int = Field(ge=-1_000_000, le=1_000_000)


class PlayerValue(BaseModel):
    id: int
    name: str
    team_id: int | None
    # Over every match.
    games: int
    points_per_game: float
    # In the latest week with results, and the price that follows from it.
    last_games: int
    price: int


class Balance(BaseModel):
    """What admins need to judge prices and item effects."""

    # How many player games the averages are over.
    games: int
    average_stats: dict[Stat, float]
    points: dict[Stat, int]
    players: list[PlayerValue]


class LeaderboardWeek(BaseModel):
    id: int
    name: str


class LeaderboardRow(BaseModel):
    rank: int
    user_id: int
    user_name: str | None
    # Null when adding up several weeks.
    user_team_id: int | None
    points: float


class Leaderboard(BaseModel):
    # Scored weeks, newest first.
    weeks: list[LeaderboardWeek]
    # How many teams or people are ranked; ``rows`` has only the best.
    total: int
    rows: list[LeaderboardRow]
    # The signed-in user's own row, wherever it ranks.
    mine: LeaderboardRow | None


class SyncStatus(BaseModel):
    started_at: datetime | None = None
    ok: bool = True
    message: str = "Not run yet"


class StepResult(BaseModel):
    """What one sync step did."""

    message: str


class EventScheduleOut(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    region: Region
    start_time: str
    duration_minutes: int
    timezone: str
    next_date: date
    next_number: int
    active: bool
    deadfrag_url: str | None


class EventSchedulePatch(BaseModel):
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_minutes: int | None = Field(default=None, ge=30, le=1440)
    timezone: Annotated[str, AfterValidator(_timezone)] | None = None
    next_date: date | None = None
    next_number: SeriesNumber | None = None
    active: bool | None = None
    deadfrag_url: DeadfragUrl = None


class EventCreate(BaseModel):
    region: Region
    series_number: SeriesNumber
    day: Annotated[date, AfterValidator(_plausible)]


class EventPatch(BaseModel):
    series_number: SeriesNumber | None = None
    starts_at: UtcTime | None = None
    ends_at: UtcTime | None = None
    deadfrag_url: DeadfragUrl = None


class EventSummary(BaseModel):
    id: int
    tournament_id: int
    name: str
    region: Region
    # Null for tournaments outside the weekly Night Shifts.
    series_number: int | None
    starts_at: datetime
    ends_at: datetime
    last_synced_at: datetime | None
    deadfrag_url: str | None


class CandidateSide(BaseModel):
    team_id: int | None
    team_name: str | None
    deadfrag_url: str | None
    known_players: int
    won: bool
    participants: list[MatchParticipant]


class Candidate(BaseModel):
    valve_match_id: int
    started_at: datetime
    duration_s: int
    state: Literal["ready", "check", "needs_linking", "imported", "removed", "rejected"]
    notes: list[str]
    series: int
    sides: list[CandidateSide]


class EventDetail(EventSummary):
    # When there are any, only matches between these teams are offered.
    team_names: list[str] = Field(default_factory=list)
    candidates: list[Candidate] = Field(default_factory=list)


class EventApprove(BaseModel):
    """Matches to import, and ones to never suggest again."""

    match_ids: list[ValveMatchId] = Field(default_factory=list)
    reject_ids: list[ValveMatchId] = Field(default_factory=list)


class Suggestion(BaseModel):
    id: int
    kind: Literal["account", "roster"]
    team_id: int | None
    team_name: str | None
    # Account suggestions.
    account_id: int | None = None
    steam_name: str | None = None
    games: int | None = None
    # The player whose name looks closest, or the player who moved.
    player_id: int | None = None
    player_name: str | None = None
    similarity: float | None = None
    # Roster suggestions; team_* above is the team they left.
    to_team_id: int | None = None
    to_team_name: str | None = None
    effective_at: datetime | None = None
    reason: str | None = None


class SuggestionApprove(BaseModel):
    """For an account: an existing player, or a name to create a new one."""

    player_id: Int32 | None = None
    new_player_name: str | None = Field(default=None, min_length=1, max_length=32)
