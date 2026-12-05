from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from dl_fantasy import schemas
from dl_fantasy.app import app
from dl_fantasy.db import enable_sqlite_foreign_keys, get_db
from dl_fantasy.models import (
    Base,
    Match,
    Player,
    PlayerMatchStats,
    Team,
    User,
    UserRole,
    UserTeam,
)

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
event.listen(engine, "connect", enable_sqlite_foreign_keys)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False)


@pytest.fixture()
def client() -> Generator[TestClient]:
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db() -> Generator[Session]:
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as session:
        yield session
    Base.metadata.drop_all(bind=engine)


def test_read_root(client: TestClient):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"message": "Hello, world"}


def test_create_team(client: TestClient):
    response = client.post("/teams", json={"name": "Buff Enjoyers"})

    assert response.status_code == 201
    team = schemas.Team.model_validate(response.json())
    assert team.id == 1
    assert team.name == "Buff Enjoyers"
    assert team.players == []


def test_list_teams(client: TestClient):
    _ = client.post("/teams", json={"name": "Buff Enjoyers"})
    _ = client.post("/teams", json={"name": "Melee Creeps"})

    response = client.get("/teams")

    assert response.status_code == 200
    teams = TypeAdapter(list[schemas.TeamSummary]).validate_python(response.json())
    assert [team.name for team in teams] == ["Buff Enjoyers", "Melee Creeps"]


def test_list_teams_has_no_players(client: TestClient):
    _ = client.post("/teams", json={"name": "Buff Enjoyers"})

    response = client.get("/teams")

    assert response.status_code == 200
    assert response.json()[0] == {"id": 1, "name": "Buff Enjoyers"}


def test_list_users_has_no_user_teams(client: TestClient):
    _ = client.post("/users", json={"username": "Yoshi"})

    response = client.get("/users")

    assert response.status_code == 200
    assert response.json()[0] == {"id": 1, "username": "Yoshi", "role": "standard"}


def test_list_user_teams_has_no_players(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    _ = client.post("/user-teams", json={"name": "30 minute egg", "user_id": user.id})

    response = client.get("/user-teams")

    assert response.status_code == 200
    user_team = schemas.UserTeamSummary.model_validate(response.json()[0])
    assert user_team == schemas.UserTeamSummary(
        id=1, name="30 minute egg", user_id=user.id
    )


def test_create_player(client: TestClient):
    team = schemas.Team.model_validate(
        client.post("/teams", json={"name": "Buff Enjoyers"}).json()
    )

    response = client.post("/players", json={"name": "Zergyy", "team_id": team.id})

    assert response.status_code == 201
    player = schemas.Player.model_validate(response.json())
    assert player.name == "Zergyy"
    assert player.team_id == team.id


def test_create_player_missing_team(client: TestClient):
    response = client.post("/players", json={"name": "Zergyy", "team_id": 999})

    assert response.status_code == 404


def test_create_player_without_team(client: TestClient):
    response = client.post("/players", json={"name": "Zergyy"})

    assert response.status_code == 201
    player = schemas.Player.model_validate(response.json())
    assert player.name == "Zergyy"
    assert player.team_id is None


def test_duplicate_team_name_conflict(client: TestClient):
    first = client.post("/teams", json={"name": "Buff Enjoyers"})
    assert first.status_code == 201

    duplicate = client.post("/teams", json={"name": "Buff Enjoyers"})

    assert duplicate.status_code == 409


def test_get_team_includes_players(client: TestClient):
    team = schemas.Team.model_validate(
        client.post("/teams", json={"name": "Buff Enjoyers"}).json()
    )
    _ = client.post("/players", json={"name": "Zergyy", "team_id": team.id})
    _ = client.post("/players", json={"name": "Birdring", "team_id": team.id})

    response = client.get(f"/teams/{team.id}")

    assert response.status_code == 200
    body = schemas.Team.model_validate(response.json())
    assert {player.name for player in body.players} == {"Zergyy", "Birdring"}


def test_get_team_not_found(client: TestClient):
    response = client.get("/teams/999")

    assert response.status_code == 404


def test_get_player_not_found(client: TestClient):
    response = client.get("/players/999")

    assert response.status_code == 404


def test_team_and_player_relationship(db: Session):
    team = Team(name="Buff Enjoyers")
    db.add_all(
        [team, Player(name="Zergyy", team=team), Player(name="Lomein", team=team)]
    )
    db.commit()

    team = db.scalar(select(Team).where(Team.name == "Buff Enjoyers"))
    assert team is not None
    assert {player.name for player in team.players} == {"Zergyy", "Lomein"}

    player = db.scalar(select(Player).where(Player.name == "Zergyy"))
    assert player is not None
    assert player.team is not None
    assert player.team.name == "Buff Enjoyers"


def test_team_name_unique_constraint(db: Session):
    db.add(Team(name="Buff Enjoyers"))
    db.commit()

    db.add(Team(name="Buff Enjoyers"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_move_player_between_teams(db: Session):
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="AUSKR")
    player = Player(name="Zergyy", team=team_a)
    db.add_all([team_a, team_b, player])
    db.commit()

    player.team = team_b
    db.commit()
    db.refresh(player)
    assert player.team_id == team_b.id

    player.team = None
    db.commit()
    db.refresh(player)
    assert player.team_id is None


def test_match_between_two_teams(db: Session):
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="AUSKR")
    match = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=team_a,
        team2=team_b,
    )
    db.add_all([team_a, team_b, match])
    db.commit()

    match = db.scalar(select(Match).where(Match.valve_match_id == 122539002))
    assert match is not None
    assert match.team1.name == "Buff Enjoyers"
    assert match.team2.name == "AUSKR"


def test_valve_match_id_unique(db: Session):
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="Melee Creeps")
    db.add_all([team_a, team_b])
    db.commit()

    db.add(
        Match(
            valve_match_id=122539002,
            date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
            team1=team_a,
            team2=team_b,
        )
    )
    db.commit()

    db.add(
        Match(
            valve_match_id=122539002,
            date_played=datetime(2025, 1, 16, 20, 30, tzinfo=UTC),
            team1=team_a,
            team2=team_b,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_synthetic_match_without_valve_match_id(db: Session):
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="Melee Creeps")
    db.add_all([team_a, team_b])
    db.commit()

    synthetic = Match(
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=team_a,
        team2=team_b,
    )
    db.add(synthetic)
    db.commit()

    synthetic = db.scalar(select(Match).where(Match.valve_match_id.is_(None)))
    assert synthetic is not None
    assert synthetic.id == 1

    real = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 16, 20, 30, tzinfo=UTC),
        team1=team_a,
        team2=team_b,
    )
    db.add(real)
    db.commit()
    assert real.valve_match_id == 122539002


def test_player_match_stats_links_player_and_match(db: Session):
    player = Player(name="Zergyy")
    match = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=Team(name="Buff Enjoyers"),
        team2=Team(name="Melee Creeps"),
    )
    db.add(PlayerMatchStats(player=player, match=match))
    db.commit()

    stats = db.scalar(select(PlayerMatchStats))
    assert stats is not None
    assert stats.player.name == "Zergyy"
    assert stats.match.valve_match_id == 122539002
    assert stats in player.player_match_stats
    assert stats in match.player_match_stats


def test_player_match_stats_unique_per_player_match(db: Session):
    player = Player(name="Zergyy")
    match = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=Team(name="Buff Enjoyers"),
        team2=Team(name="Melee Creeps"),
    )
    db.add(PlayerMatchStats(player=player, match=match))
    db.commit()

    db.add(PlayerMatchStats(player=player, match=match))
    with pytest.raises(IntegrityError):
        db.commit()


def test_user_default_role(db: Session):
    user = User(username="Yoshi")
    db.add(user)
    db.commit()

    assert user.role == UserRole.STANDARD


def test_user_admin_role(db: Session):
    user = User(username="Yoshi", role=UserRole.ADMIN)
    db.add(user)
    db.commit()

    assert user.role == UserRole.ADMIN


def test_user_team_players_relationship(db: Session):
    user = User(username="Yoshi")
    player_a = Player(name="Zergyy")
    player_b = Player(name="Birdring")
    user_team = UserTeam(name="30 minute egg", user=user)
    db.add_all([user, player_a, player_b, user_team])
    db.commit()

    user_team.players.extend([player_a, player_b])
    db.commit()

    user_team = db.scalar(select(UserTeam).where(UserTeam.name == "30 minute egg"))
    assert user_team is not None
    assert {player.name for player in user_team.players} == {"Zergyy", "Birdring"}

    player = db.scalar(select(Player).where(Player.name == "Zergyy"))
    assert player is not None
    assert {team.name for team in player.user_teams} == {"30 minute egg"}

    user = db.scalar(select(User).where(User.username == "Yoshi"))
    assert user is not None
    assert [team.name for team in user.user_teams] == ["30 minute egg"]


def test_create_user_default_role(client: TestClient):
    response = client.post("/users", json={"username": "Yoshi"})

    assert response.status_code == 201
    user = schemas.User.model_validate(response.json())
    assert user.username == "Yoshi"
    assert user.role == UserRole.STANDARD
    assert user.user_teams == []


def test_create_user_with_role(client: TestClient):
    response = client.post("/users", json={"username": "Yoshi", "role": "admin"})

    assert response.status_code == 201
    user = schemas.User.model_validate(response.json())
    assert user.username == "Yoshi"
    assert user.role == UserRole.ADMIN


def test_duplicate_username_conflict(client: TestClient):
    first = client.post("/users", json={"username": "Yoshi"})
    assert first.status_code == 201

    duplicate = client.post("/users", json={"username": "Yoshi"})

    assert duplicate.status_code == 409


def test_create_user_team(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )

    response = client.post(
        "/user-teams", json={"name": "30 minute egg", "user_id": user.id}
    )

    assert response.status_code == 201
    user_team = schemas.UserTeam.model_validate(response.json())
    assert user_team.name == "30 minute egg"
    assert user_team.user_id == user.id
    assert user_team.players == []


def test_create_user_team_missing_user(client: TestClient):
    response = client.post(
        "/user-teams", json={"name": "30 minute egg", "user_id": 999}
    )

    assert response.status_code == 404


def test_add_player_to_user_team(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    user_team = schemas.UserTeam.model_validate(
        client.post(
            "/user-teams", json={"name": "Magic Carpet Abrams", "user_id": user.id}
        ).json()
    )
    player = schemas.Player.model_validate(
        client.post("/players", json={"name": "Zergyy"}).json()
    )

    response = client.post(
        f"/user-teams/{user_team.id}/players", json={"player_id": player.id}
    )

    assert response.status_code == 200
    user_team = schemas.UserTeam.model_validate(response.json())
    assert {p.name for p in user_team.players} == {"Zergyy"}


def test_add_player_to_user_team_missing_player(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    user_team = schemas.UserTeam.model_validate(
        client.post(
            "/user-teams", json={"name": "Magic Carpet Abrams", "user_id": user.id}
        ).json()
    )

    response = client.post(
        f"/user-teams/{user_team.id}/players", json={"player_id": 999}
    )

    assert response.status_code == 404


def test_get_user_team_includes_players(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    user_team = schemas.UserTeam.model_validate(
        client.post(
            "/user-teams", json={"name": "30 minute egg", "user_id": user.id}
        ).json()
    )
    player = schemas.Player.model_validate(
        client.post("/players", json={"name": "Zergyy"}).json()
    )
    _ = client.post(
        f"/user-teams/{user_team.id}/players", json={"player_id": player.id}
    )

    response = client.get(f"/user-teams/{user_team.id}")

    assert response.status_code == 200
    user_team = schemas.UserTeam.model_validate(response.json())
    assert {p.name for p in user_team.players} == {"Zergyy"}


def test_get_user_includes_user_teams(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    _ = client.post("/user-teams", json={"name": "Gaben's Yacht", "user_id": user.id})

    response = client.get(f"/users/{user.id}")

    assert response.status_code == 200
    user = schemas.User.model_validate(response.json())
    assert [team.name for team in user.user_teams] == ["Gaben's Yacht"]


def test_duplicate_user_team_name_conflict(client: TestClient):
    user = schemas.User.model_validate(
        client.post("/users", json={"username": "Yoshi"}).json()
    )
    first = client.post(
        "/user-teams", json={"name": "30 minute egg", "user_id": user.id}
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/user-teams", json={"name": "30 minute egg", "user_id": user.id}
    )

    assert duplicate.status_code == 409


def test_user_team_name_unique_per_user(db: Session):
    user = User(username="Yoshi")
    db.add_all(
        [
            user,
            UserTeam(name="30 minute egg", user=user),
            UserTeam(name="30 minute egg", user=user),
        ]
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_match_cannot_have_same_team_twice(db: Session):
    team = Team(name="Buff Enjoyers")
    match = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=team,
        team2=team,
    )
    db.add_all([team, match])
    with pytest.raises(IntegrityError):
        db.commit()


def test_delete_user_cascades_user_teams(db: Session):
    user = User(username="Yoshi")
    db.add_all([user, UserTeam(name="30 minute egg", user=user)])
    db.commit()

    db.delete(user)
    db.commit()

    assert db.scalar(select(UserTeam)) is None


def test_delete_team_sets_player_team_null(db: Session):
    team = Team(name="AUSKR")
    db.add_all([team, Player(name="Zergyy", team=team)])
    db.commit()

    db.delete(team)
    db.commit()

    player = db.scalar(select(Player).where(Player.name == "Zergyy"))
    assert player is not None
    assert player.team_id is None


def test_delete_team_with_match_blocked(db: Session):
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="AUSKR")
    db.add_all([team_a, team_b])
    db.commit()
    db.add(
        Match(
            valve_match_id=122539002,
            date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
            team1=team_a,
            team2=team_b,
        )
    )
    db.commit()

    db.delete(team_a)
    with pytest.raises(IntegrityError):
        db.commit()


def test_delete_player_cascades_stats_and_rosters(db: Session):
    user = User(username="Yoshi")
    user_team = UserTeam(name="30 minute egg", user=user)
    player = Player(name="Zergyy")
    match = Match(
        valve_match_id=122539002,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=Team(name="Buff Enjoyers"),
        team2=Team(name="Melee Creeps"),
    )
    db.add_all([user, user_team, player, match])
    db.commit()
    user_team.players.append(player)
    db.add(PlayerMatchStats(player=player, match=match))
    db.commit()

    db.delete(player)
    db.commit()

    assert db.scalar(select(PlayerMatchStats)) is None
    user_team = db.scalar(select(UserTeam).where(UserTeam.name == "30 minute egg"))
    assert user_team is not None
    assert user_team.players == []


def test_delete_user_team_removes_roster_links(db: Session):
    user = User(username="Yoshi")
    user_team = UserTeam(name="30 minute egg", user=user)
    player = Player(name="Zergyy")
    db.add_all([user, user_team, player])
    db.commit()
    user_team.players.append(player)
    db.commit()

    db.delete(user_team)
    db.commit()

    player = db.scalar(select(Player).where(Player.name == "Zergyy"))
    assert player is not None
    assert player.user_teams == []


def test_fk_pragma_listener_ignores_non_sqlite_connections():
    class FakeConnection:
        def cursor(self):
            raise AssertionError("cursor should not be called")

    enable_sqlite_foreign_keys(FakeConnection(), None)
