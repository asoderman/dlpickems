from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from dl_fantasy.models import UserRole


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class PlayerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    team_id: int | None = None


class PlayerSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Player(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    team_id: int | None


class TeamSummary(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str


class Team(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: int
    name: str
    players: list[PlayerSummary] = Field(default_factory=list)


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
