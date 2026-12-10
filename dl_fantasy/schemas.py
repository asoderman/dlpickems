from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from dl_fantasy.models import Region, Stat, UserRole
from dl_fantasy.models.match import Match as MatchModel


class StatEffect(BaseModel):
    """One tunable effect an Item has on a single Stat."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    stat: Stat
    multiplier: float
    add_points: float


class ItemSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Item(ItemSummary):
    description: str = ""
    icon: str | None = None
    effects: list[StatEffect] = Field(default_factory=list)


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    icon: str | None = Field(default=None, max_length=64)
    effects: list[StatEffect] = Field(default_factory=list)


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = None
    # Explicit null clears the icon.
    icon: str | None = Field(default=None, max_length=64)
    effects: list[StatEffect] | None = None


class ScoringSchemeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    points: dict[Stat, int] | None = None
    is_default: bool = False


class ScoringSchemePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    points: dict[Stat, int] | None = None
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
    team_id: int | None = None
    account_id: int | None = None


class PlayerPatch(BaseModel):
    """Editable player fields. All optional: only provided fields change.

    ``team_id`` and ``account_id`` accept ``null`` to clear the value; omitted
    fields are left untouched by the router (``model_fields_set``). When
    ``steam_profile_url`` is provided, it is resolved to an account id and
    overrides ``account_id``.
    """

    name: str | None = Field(default=None, min_length=1, max_length=32)
    team_id: int | None = None
    account_id: int | None = None
    steam_profile_url: str | None = None


class TeamPatch(BaseModel):
    name: str = Field(min_length=1, max_length=32)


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


class TeamSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Team(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    players: list[PlayerSummary] = Field(default_factory=list)


class DraftPlayer(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    team_id: int | None
    price: int
    # Items offered alongside this player; they persist once drafted.
    items: list[Item] = Field(default_factory=list)


class DraftOffer(BaseModel):
    id: int
    players: list[DraftPlayer] = Field(default_factory=list)
    # Offer-level items; not implemented yet.
    items: list[Item] = Field(default_factory=list)


class DraftAccept(BaseModel):
    offer_id: int
    player_id: int


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    role: UserRole = UserRole.STANDARD


class UserTeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    user_id: int


class UserTeamAddPlayer(BaseModel):
    player_id: int


class UserTeamSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    user_id: int


class UserTeam(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    user_id: int
    players: list[PlayerSummary] = Field(default_factory=list)


class UserSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole


class User(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole
    user_teams: list[UserTeam] = Field(default_factory=list)


class MatchImport(BaseModel):
    match_id: int = Field(gt=0)
    # Re-fetch from deadlock-api.com even if a cached seed response exists.
    refresh: bool = False


class PlayerMatchStats(BaseModel):
    id: int
    player_id: int
    player_name: str
    kills: int
    deaths: int
    assists: int
    player_damage: int
    healing: int
    net_worth: int


class MatchSummary(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_name: str
    team2_name: str
    tournament_id: int | None

    @classmethod
    def from_match(cls, match: MatchModel) -> MatchSummary:
        """Serialize an ORM Match (with ``team1``/``team2`` loaded) to a summary."""
        return cls(
            id=match.id,
            valve_match_id=match.valve_match_id,
            date_played=match.date_played,
            team1_name=match.team1.name,
            team2_name=match.team2.name,
            tournament_id=match.tournament_id,
        )


class Match(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_id: int
    team2_id: int
    team1_name: str
    team2_name: str
    tournament_id: int | None
    player_stats: list[PlayerMatchStats] = Field(default_factory=list)


class TournamentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    region: Region | None = None


class TournamentPatch(BaseModel):
    """Editable tournament fields. All optional: only provided fields change.

    ``region`` accepts ``null`` to clear the value; omitted fields are left
    untouched by the router (``model_fields_set``).
    """

    name: str | None = Field(default=None, min_length=1, max_length=128)
    region: Region | None = None


class TournamentAddMatch(BaseModel):
    match_id: int


class TournamentSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    region: Region | None


class Tournament(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    region: Region | None
    matches: list[MatchSummary] = Field(default_factory=list)


class TestPlayer(BaseModel):
    """A throwaway player (and their items) in an admin test lineup."""

    player_id: int
    item_ids: list[int] = Field(default_factory=list)


class TournamentScoreRequest(BaseModel):
    """Trigger persisted scoring of all user teams for a tournament."""

    scheme_id: int | None = None  # falls back to the default scheme


class TestScoreRequest(BaseModel):
    """Ephemeral scoring: pick a scheme, a set of matches (or tournament), and a
    temporary lineup. Nothing here is persisted."""

    scheme_id: int | None = None  # falls back to the default scheme
    tournament_id: int | None = None
    match_ids: list[int] = Field(default_factory=list)
    players: list[TestPlayer] = Field(default_factory=list)


class TestPlayerScore(BaseModel):
    player_id: int
    player_name: str
    items: list[str] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)
    points: dict[str, float] = Field(default_factory=dict)
    total: float


class TestScoreResult(BaseModel):
    scheme_name: str
    total: float
    players: list[TestPlayerScore] = Field(default_factory=list)


class UserScoreOut(BaseModel):
    id: int
    user_team_id: int
    user_team_name: str
    total: float
    breakdown: dict = Field(default_factory=dict)
