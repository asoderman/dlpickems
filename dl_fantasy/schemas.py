from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from dl_fantasy.models import UserRole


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
    # TODO: modifiers are not implemented yet.
    modifiers: list[int] = Field(default_factory=list)


class DraftOffer(BaseModel):
    id: int
    players: list[DraftPlayer] = Field(default_factory=list)
    # Offer-level modifiers; not implemented yet.
    modifiers: list[int] = Field(default_factory=list)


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


class MatchSummary(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_name: str
    team2_name: str


class Match(BaseModel):
    id: int
    valve_match_id: int | None
    date_played: datetime
    team1_id: int
    team2_id: int
    team1_name: str
    team2_name: str
    player_stats: list[PlayerMatchStats] = Field(default_factory=list)
