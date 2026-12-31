import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import enable_sqlite_foreign_keys
from dl_fantasy.models import (
    Item,
    ItemEffect,
    ItemSet,
    Match,
    MatchCandidate,
    MatchParticipant,
    Player,
    PlayerMatchStats,
    Region,
    ScoringScheme,
    Stat,
    SyncRun,
    Team,
    Tournament,
    User,
    UserRole,
    UserTeam,
    UserTeamPlayer,
)
from dl_fantasy.services import accounts, deadlock_api, scoring, seed, steam_ids


def test_create_team(admin_client: TestClient):
    response = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})

    assert response.status_code == 201
    team = schemas.Team.model_validate(response.json())
    assert team.id == 1
    assert team.name == "Buff Enjoyers"
    assert team.players == []


def test_list_teams(admin_client: TestClient):
    _ = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})
    _ = admin_client.post("/api/teams", json={"name": "Melee Creeps"})

    response = admin_client.get("/api/teams")

    assert response.status_code == 200
    teams = TypeAdapter(list[schemas.TeamSummary]).validate_python(response.json())
    assert [team.name for team in teams] == ["Buff Enjoyers", "Melee Creeps"]


def test_list_teams_has_no_players(admin_client: TestClient):
    _ = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})

    response = admin_client.get("/api/teams")

    assert response.status_code == 200
    assert response.json()[0] == {
        "id": 1,
        "name": "Buff Enjoyers",
        "logo_url": None,
    }


def test_list_team_details(admin_client: TestClient):
    _ = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})
    _ = admin_client.post("/api/teams", json={"name": "Melee Creeps"})
    _ = admin_client.patch("/api/teams/2/details", json={"region": "EU"})

    response = admin_client.get("/api/teams/details")

    assert response.status_code == 200
    assert response.json() == [{"team_id": 2, "region": "EU", "deadfrag_url": None}]


def test_create_player(admin_client: TestClient):
    team = schemas.Team.model_validate(
        admin_client.post("/api/teams", json={"name": "Buff Enjoyers"}).json()
    )

    response = admin_client.post(
        "/api/players", json={"name": "Zergyy", "team_id": team.id}
    )

    assert response.status_code == 201
    player = schemas.Player.model_validate(response.json())
    assert player.name == "Zergyy"
    assert player.team_id == team.id


def test_create_player_missing_team(admin_client: TestClient):
    response = admin_client.post(
        "/api/players", json={"name": "Zergyy", "team_id": 999}
    )

    assert response.status_code == 404


def test_create_player_without_team(admin_client: TestClient):
    response = admin_client.post("/api/players", json={"name": "Zergyy"})

    assert response.status_code == 201
    player = schemas.Player.model_validate(response.json())
    assert player.name == "Zergyy"
    assert player.team_id is None


def test_duplicate_team_name_conflict(admin_client: TestClient):
    first = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})
    assert first.status_code == 201

    duplicate = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})

    assert duplicate.status_code == 409


def test_get_team_includes_players(admin_client: TestClient):
    team = schemas.Team.model_validate(
        admin_client.post("/api/teams", json={"name": "Buff Enjoyers"}).json()
    )
    _ = admin_client.post("/api/players", json={"name": "Zergyy", "team_id": team.id})
    _ = admin_client.post("/api/players", json={"name": "Birdring", "team_id": team.id})

    response = admin_client.get(f"/api/teams/{team.id}")

    assert response.status_code == 200
    body = schemas.Team.model_validate(response.json())
    assert {player.name for player in body.players} == {"Zergyy", "Birdring"}


def test_get_team_not_found(client: TestClient):
    response = client.get("/api/teams/999")

    assert response.status_code == 404


def test_get_player_not_found(client: TestClient):
    response = client.get("/api/players/999")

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
    user = User(steam_id="Yoshi")
    db.add(user)
    db.commit()

    assert user.role == UserRole.STANDARD


def test_user_admin_role(db: Session):
    user = User(steam_id="Yoshi", role=UserRole.ADMIN)
    db.add(user)
    db.commit()

    assert user.role == UserRole.ADMIN


def test_user_team_players_relationship(db: Session):
    user = User(steam_id="Yoshi")
    player_a = Player(name="Zergyy")
    player_b = Player(name="Birdring")
    user_team = UserTeam(name="30 minute egg", user=user)
    db.add_all([user, player_a, player_b, user_team])
    db.commit()

    user_team.roster.extend(
        [UserTeamPlayer(player=player_a), UserTeamPlayer(player=player_b)]
    )
    db.commit()

    user_team = db.scalar(select(UserTeam).where(UserTeam.name == "30 minute egg"))
    assert user_team is not None
    assert {player.name for player in user_team.players} == {"Zergyy", "Birdring"}

    player = db.scalar(select(Player).where(Player.name == "Zergyy"))
    assert player is not None
    assert {team.name for team in player.user_teams} == {"30 minute egg"}

    user = db.scalar(select(User).where(User.steam_id == "Yoshi"))
    assert user is not None
    assert [team.name for team in user.user_teams] == ["30 minute egg"]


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
    user = User(steam_id="Yoshi")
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
    user = User(steam_id="Yoshi")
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
    user_team.roster.append(UserTeamPlayer(player=player))
    db.add(PlayerMatchStats(player=player, match=match))
    db.commit()

    db.delete(player)
    db.commit()

    assert db.scalar(select(PlayerMatchStats)) is None
    user_team = db.scalar(select(UserTeam).where(UserTeam.name == "30 minute egg"))
    assert user_team is not None
    assert user_team.players == []


def test_delete_user_team_removes_roster_links(db: Session):
    user = User(steam_id="Yoshi")
    user_team = UserTeam(name="30 minute egg", user=user)
    player = Player(name="Zergyy")
    db.add_all([user, user_team, player])
    db.commit()
    user_team.roster.append(UserTeamPlayer(player=player))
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


def test_player_avatar_redirects_to_steam(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
):
    calls: list[list[int]] = []

    def fetch(account_ids: list[int]) -> dict[int, str]:
        calls.append(sorted(account_ids))
        return {100: "https://avatars.example/100.jpg"}

    monkeypatch.setattr(deadlock_api, "fetch_steam_avatars", fetch)
    db.add_all(
        [
            Player(name="Zergyy", account_id=100),
            Player(name="Birdring", account_id=200),
            Player(name="Lomein"),
        ]
    )
    db.commit()

    found = client.get("/api/players/1/avatar", follow_redirects=False)
    assert found.status_code == 302
    assert found.headers["location"] == "https://avatars.example/100.jpg"
    # No Steam avatar, no Steam account, no such player.
    for player_id in (2, 3, 4):
        assert client.get(f"/api/players/{player_id}/avatar").status_code == 404
    assert calls == [[100, 200]]


def test_malformed_steam_profiles_are_skipped(monkeypatch: pytest.MonkeyPatch):
    rows = [
        {"account_id": None, "avatarfull": "https://avatars.example/a.jpg"},
        {"avatarfull": "https://avatars.example/b.jpg"},
        None,
        {"account_id": 100, "avatarfull": "https://avatars.example/100.jpg"},
    ]
    monkeypatch.setattr(deadlock_api, "_get", lambda *args: rows)

    assert deadlock_api.fetch_steam_avatars([100, 200]) == {
        100: "https://avatars.example/100.jpg"
    }


def test_avatar_follows_a_changed_account(
    admin_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        deadlock_api,
        "fetch_steam_avatars",
        lambda ids: {aid: f"https://avatars.example/{aid}.jpg" for aid in ids},
    )
    db.add(Player(name="Zergyy", account_id=100))
    db.commit()
    first = admin_client.get("/api/players/1/avatar", follow_redirects=False)
    admin_client.patch("/api/players/1", json={"account_id": 200})
    second = admin_client.get("/api/players/1/avatar", follow_redirects=False)

    assert first.headers["cache-control"] == "no-cache"
    assert first.headers["location"] == "https://avatars.example/100.jpg"
    assert second.headers["location"] == "https://avatars.example/200.jpg"


def test_user_team_includes_drafted_players(client: TestClient, db: Session):
    team = UserTeam(name="My Team", user=User(steam_id="drafter"))
    item_set = ItemSet(name="Default", is_active=True)
    db.add(item_set)
    db.flush()
    item = Item(item_set_id=item_set.id, name="Glass Cannon")
    team.roster.append(
        UserTeamPlayer(player=Player(name="Zergyy"), price=800, items=[item])
    )
    db.add(team)
    db.commit()

    response = client.get("/api/user-teams/1")

    assert response.status_code == 200
    player = response.json()["players"][0]
    assert (player["name"], player["price"]) == ("Zergyy", 800)
    assert [i["name"] for i in player["items"]] == ["Glass Cannon"]


def test_failed_avatar_lookup_is_not_repeated_at_once(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
):
    calls = 0

    def fail(account_ids: list[int]) -> dict[int, str]:
        nonlocal calls
        calls += 1
        raise deadlock_api.DeadlockApiError("down")

    monkeypatch.setattr(deadlock_api, "fetch_steam_avatars", fail)
    db.add(Player(name="Zergyy", account_id=100))
    db.commit()

    assert client.get("/api/players/1/avatar").status_code == 404
    assert client.get("/api/players/1/avatar").status_code == 404
    assert calls == 1


# --- Deadlock match stats / account ids ---


def _deadlock_match_fixture(
    match_id: int = 149431448,
    start_time: str = "2026-12-06 01:45:07",
    players: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A lean /v1/matches/metadata response, used without any network."""
    return {
        "match_id": match_id,
        "start_time": start_time,
        "duration_s": 2167,
        "game_mode": 1,
        "match_mode": 4,
        "winning_team": 1,
        "players": players
        or [
            {
                "account_id": 9001,
                "player_slot": 0,
                "team": "Team0",
                "hero_id": 1,
                "kills": 9,
                "deaths": 7,
                "assists": 13,
                "final_stats": {"player_damage": 48717, "player_healing": 8355},
            },
            {
                "account_id": 9002,
                "player_slot": 6,
                "team": "Team1",
                "hero_id": 15,
                "kills": 3,
                "deaths": 7,
                "assists": 22,
                "final_stats": {"player_damage": 28554, "player_healing": 18721},
            },
        ],
    }


def _create_rostered_players(admin_client: TestClient) -> None:
    """Create two teams with players whose account ids match the fixture."""
    team_a = schemas.Team.model_validate(
        admin_client.post("/api/teams", json={"name": "Buff Enjoyers"}).json()
    )
    team_b = schemas.Team.model_validate(
        admin_client.post("/api/teams", json={"name": "Melee Creeps"}).json()
    )
    player_a = schemas.Player.model_validate(
        admin_client.post(
            "/api/players", json={"name": "Zergyy", "team_id": team_a.id}
        ).json()
    )
    player_b = schemas.Player.model_validate(
        admin_client.post(
            "/api/players", json={"name": "Birdring", "team_id": team_b.id}
        ).json()
    )
    _ = admin_client.patch(f"/api/players/{player_a.id}", json={"account_id": 9001})
    _ = admin_client.patch(f"/api/players/{player_b.id}", json={"account_id": 9002})


def _single_match_fixture(
    match_id: int = 147812257,
    start_time: int = 1796269573,
    players: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A lean single-match endpoint response (nested under ``match_info``).

    Heavy stats (player_damage/player_healing) come from the last entry of the
    per-time-bucket ``stats`` array; net_worth sits at the player top level.
    """
    return {
        "match_info": {
            "match_id": match_id,
            "start_time": start_time,
            "winning_team": 0,
            "players": players
            or [
                {
                    "account_id": 9001,
                    "player_slot": 0,
                    "team": 0,
                    "kills": 2,
                    "deaths": 9,
                    "assists": 8,
                    "net_worth": 32042,
                    "stats": [
                        {"player_damage": 100, "player_healing": 50},
                        {"player_damage": 12612, "player_healing": 4702},
                    ],
                },
                {
                    "account_id": 9002,
                    "player_slot": 6,
                    "team": 1,
                    "kills": 3,
                    "deaths": 7,
                    "assists": 22,
                    "net_worth": 50000,
                    "stats": [{"player_damage": 28554, "player_healing": 18721}],
                },
            ],
        },
        "banned_hero_ids": [],
    }


def test_extract_player_stats_from_fixture():
    stats = deadlock_api.extract_player_stats(_deadlock_match_fixture())

    assert stats[9001] == {
        **dict.fromkeys(accounts.STAT_FIELDS, 0),
        "kills": 9,
        "deaths": 7,
        "assists": 13,
        "player_damage": 48717,
        "healing": 8355,
    }
    assert stats[9002] == {
        **dict.fromkeys(accounts.STAT_FIELDS, 0),
        "kills": 3,
        "deaths": 7,
        "assists": 22,
        "player_damage": 28554,
        "healing": 18721,
    }


def test_extract_player_stats_from_single_endpoint_shape():
    """Heavy stats come from stats[-1]; net_worth is a top-level field."""
    stats = deadlock_api.extract_player_stats(_single_match_fixture())

    assert stats[9001] == {
        **dict.fromkeys(accounts.STAT_FIELDS, 0),
        "kills": 2,
        "deaths": 9,
        "assists": 8,
        "player_damage": 12612,
        "healing": 4702,
        "net_worth": 32042,
    }
    assert stats[9002]["player_damage"] == 28554
    assert stats[9002]["healing"] == 18721
    assert stats[9002]["net_worth"] == 50000


def test_import_match_from_single_endpoint_shape(admin_client, monkeypatch, tmp_path):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "147812257.json").write_text(
        json.dumps(_single_match_fixture()), encoding="utf-8"
    )

    response = admin_client.post("/api/matches/import", json={"match_id": 147812257})

    assert response.status_code == 200
    match = schemas.Match.model_validate(response.json())
    zergyy = next(s for s in match.player_stats if s.player_name == "Zergyy")
    assert (zergyy.kills, zergyy.deaths, zergyy.assists) == (2, 9, 8)
    assert zergyy.player_damage == 12612
    assert zergyy.healing == 4702
    assert zergyy.net_worth == 32042


def test_fetch_match_metadata_disables_steam_then_falls_back(monkeypatch):
    """Cache-first: request disable_steam=true; on empty players retry live."""
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._data

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args) -> bool:
            return False

        def get(self, url: str, params: dict[str, Any]) -> FakeResponse:
            calls.append(params)
            if params.get("disable_steam") == "true":
                return FakeResponse({"match_info": {"players": []}})
            return FakeResponse(
                {"match_info": {"players": [{"account_id": 1, "team": 0}]}}
            )

    monkeypatch.setattr(deadlock_api.httpx2, "Client", lambda *a, **k: FakeClient())

    data = deadlock_api.fetch_match_metadata(147812257)

    assert [c["disable_steam"] for c in calls] == ["true", "false"]
    assert len(deadlock_api._players(data)) == 1


def test_parse_start_time_accepts_timestamp_and_string():
    epoch = deadlock_api.parse_start_time(1796521507)
    iso = deadlock_api.parse_start_time("2026-12-06 01:45:07")

    assert epoch.tzinfo is not None
    assert iso == datetime(2026, 12, 6, 1, 45, 7, tzinfo=UTC)


def test_assign_account_id(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )

    response = admin_client.patch(
        f"/api/players/{player.id}", json={"account_id": 9001}
    )

    assert response.status_code == 200
    assert schemas.Player.model_validate(response.json()).account_id == 9001
    fetched = schemas.Player.model_validate(
        admin_client.get(f"/api/players/{player.id}").json()
    )
    assert fetched.account_id == 9001


def test_assign_account_id_conflict(admin_client: TestClient):
    first = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )
    second = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Birdring"}).json()
    )
    _ = admin_client.patch(f"/api/players/{first.id}", json={"account_id": 9001})

    response = admin_client.patch(
        f"/api/players/{second.id}", json={"account_id": 9001}
    )

    assert response.status_code == 409


def test_assign_account_id_clears_value(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )
    _ = admin_client.patch(f"/api/players/{player.id}", json={"account_id": 9001})

    response = admin_client.patch(
        f"/api/players/{player.id}", json={"account_id": None}
    )

    assert response.status_code == 200
    assert schemas.Player.model_validate(response.json()).account_id is None


def test_assign_account_id_player_not_found(admin_client: TestClient):
    response = admin_client.patch("/api/players/999", json={"account_id": 9001})

    assert response.status_code == 404


def test_create_player_with_account_id(admin_client: TestClient):
    response = admin_client.post(
        "/api/players", json={"name": "Zergyy", "account_id": 9001}
    )

    assert response.status_code == 201
    assert schemas.Player.model_validate(response.json()).account_id == 9001


def _create_team(admin_client: TestClient, name: str) -> schemas.TeamSummary:
    return schemas.TeamSummary.model_validate(
        admin_client.post("/api/teams", json={"name": name}).json()
    )


def test_patch_player_rename_keeps_other_fields(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )
    _ = admin_client.patch(f"/api/players/{player.id}", json={"account_id": 9001})

    response = admin_client.patch(
        f"/api/players/{player.id}", json={"name": "Zergyy Jr"}
    )

    assert response.status_code == 200
    updated = schemas.Player.model_validate(response.json())
    assert updated.name == "Zergyy Jr"
    assert updated.account_id == 9001


def test_patch_player_reassign_team(admin_client: TestClient):
    team_a = _create_team(admin_client, "Buff Enjoyers")
    team_b = _create_team(admin_client, "AUSKR")
    player = schemas.Player.model_validate(
        admin_client.post(
            "/api/players", json={"name": "Zergyy", "team_id": team_a.id}
        ).json()
    )

    response = admin_client.patch(
        f"/api/players/{player.id}", json={"team_id": team_b.id}
    )

    assert response.status_code == 200
    assert schemas.Player.model_validate(response.json()).team_id == team_b.id


def test_patch_player_clear_team(admin_client: TestClient):
    team = _create_team(admin_client, "Buff Enjoyers")
    player = schemas.Player.model_validate(
        admin_client.post(
            "/api/players", json={"name": "Zergyy", "team_id": team.id}
        ).json()
    )

    response = admin_client.patch(f"/api/players/{player.id}", json={"team_id": None})

    assert response.status_code == 200
    assert schemas.Player.model_validate(response.json()).team_id is None


def test_patch_player_unknown_team_returns_404(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )

    response = admin_client.patch(f"/api/players/{player.id}", json={"team_id": 999})

    assert response.status_code == 404


def test_steam_url_numeric_conversion():
    url_with_slash = "https://steamcommunity.com/profiles/76561198005742893/"
    url_without_slash = "https://steamcommunity.com/profiles/76561198005742893"

    assert steam_ids.account_id_from_profile_url(url_with_slash) == 45477165
    assert steam_ids.account_id_from_profile_url(url_without_slash) == 45477165


def test_steam_url_rejects_invalid_id64():
    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.account_id_from_profile_url(
            "https://steamcommunity.com/profiles/123/"
        )
    # A number that is not a Steam account once the universe offset is removed.
    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.account_id_from_profile_url(
            "https://steamcommunity.com/profiles/76560000000000000/"
        )
    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.account_id_from_profile_url(
            "https://steamcommunity.com/profiles/99999999999999999/"
        )


def test_steam_url_rejects_garbage():
    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.account_id_from_profile_url("https://example.com/foo")
    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.account_id_from_profile_url("not a url")


def test_steam_vanity_url_resolves_via_xml(monkeypatch):
    monkeypatch.setattr(
        steam_ids, "_resolve_vanity_to_id64", lambda vanity: 76561198005742893
    )

    account_id = steam_ids.resolve_steam_profile_url(
        "https://steamcommunity.com/id/example/"
    )

    assert account_id == 45477165


def test_steam_vanity_url_unresolved_raises(monkeypatch):
    def no_profile(_vanity: str) -> int:
        raise steam_ids.SteamUrlError("Steam reported no profile for this vanity URL")

    monkeypatch.setattr(steam_ids, "_resolve_vanity_to_id64", no_profile)

    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids.resolve_steam_profile_url("https://steamcommunity.com/id/example/")


def test_steam_id64_from_xml():
    body = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        "<profile>\n<steamID64>76561198360575981</steamID64></profile>"
    )

    assert steam_ids._steam_id64_from_xml(body) == 76561198360575981


def test_steam_id64_from_xml_missing_profile_raises():
    body = '<?xml version="1.0"?><response><error>The specified profile could not be found.</error></response>'

    with pytest.raises(steam_ids.SteamUrlError):
        steam_ids._steam_id64_from_xml(body)


def test_patch_player_sets_account_id_from_steam_url(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )

    response = admin_client.patch(
        f"/api/players/{player.id}",
        json={
            "steam_profile_url": "https://steamcommunity.com/profiles/76561198005742893/"
        },
    )

    assert response.status_code == 200
    updated = schemas.Player.model_validate(response.json())
    assert updated.account_id == 45477165


def test_patch_player_steam_url_wins_over_account_id(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )

    response = admin_client.patch(
        f"/api/players/{player.id}",
        json={
            "account_id": 111,
            "steam_profile_url": "https://steamcommunity.com/profiles/76561198005742893/",
        },
    )

    assert response.status_code == 200
    assert schemas.Player.model_validate(response.json()).account_id == 45477165


def test_patch_player_invalid_steam_url_returns_400(admin_client: TestClient):
    player = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )

    response = admin_client.patch(
        f"/api/players/{player.id}",
        json={"steam_profile_url": "https://example.com/foo"},
    )

    assert response.status_code == 400


def test_patch_player_steam_url_conflict_returns_409(admin_client: TestClient):
    first = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Zergyy"}).json()
    )
    second = schemas.Player.model_validate(
        admin_client.post("/api/players", json={"name": "Birdring"}).json()
    )
    _ = admin_client.patch(f"/api/players/{first.id}", json={"account_id": 45477165})

    response = admin_client.patch(
        f"/api/players/{second.id}",
        json={
            "steam_profile_url": "https://steamcommunity.com/profiles/76561198005742893/"
        },
    )

    assert response.status_code == 409


def test_patch_player_partial_update_leaves_other_fields(admin_client: TestClient):
    team = _create_team(admin_client, "Buff Enjoyers")
    player = schemas.Player.model_validate(
        admin_client.post(
            "/api/players",
            json={"name": "Zergyy", "team_id": team.id, "account_id": 9001},
        ).json()
    )

    response = admin_client.patch(f"/api/players/{player.id}", json={"name": "Renamed"})

    assert response.status_code == 200
    updated = schemas.Player.model_validate(response.json())
    assert updated.name == "Renamed"
    assert updated.team_id == team.id
    assert updated.account_id == 9001


def test_patch_team_rename(admin_client: TestClient):
    team = _create_team(admin_client, "Buff Enjoyers")

    response = admin_client.patch(
        f"/api/teams/{team.id}", json={"name": "Melee Creeps"}
    )

    assert response.status_code == 200
    updated = schemas.Team.model_validate(response.json())
    assert updated.name == "Melee Creeps"


def test_patch_team_not_found(admin_client: TestClient):
    response = admin_client.patch("/api/teams/999", json={"name": "Melee Creeps"})

    assert response.status_code == 404


def test_patch_team_duplicate_name_conflict(admin_client: TestClient):
    _ = _create_team(admin_client, "Buff Enjoyers")
    other = _create_team(admin_client, "AUSKR")

    response = admin_client.patch(
        f"/api/teams/{other.id}", json={"name": "Buff Enjoyers"}
    )

    assert response.status_code == 409


def test_import_match_creates_match_and_stats(
    admin_client: TestClient, monkeypatch, tmp_path
):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )

    response = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    assert response.status_code == 200
    match = schemas.Match.model_validate(response.json())
    assert match.valve_match_id == 149431448
    assert match.team1_name == "Buff Enjoyers"
    assert match.team2_name == "Melee Creeps"
    assert len(match.player_stats) == 2
    zergyy = next(s for s in match.player_stats if s.player_name == "Zergyy")
    assert (zergyy.kills, zergyy.deaths, zergyy.assists) == (9, 7, 13)
    assert zergyy.player_damage == 48717
    assert zergyy.healing == 8355
    birdring = next(s for s in match.player_stats if s.player_name == "Birdring")
    assert birdring.player_damage == 28554
    assert birdring.healing == 18721


def test_import_match_is_idempotent(admin_client: TestClient, monkeypatch, tmp_path):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )

    first = admin_client.post("/api/matches/import", json={"match_id": 149431448})
    second = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    assert first.status_code == 200
    assert second.status_code == 200
    match = schemas.Match.model_validate(second.json())
    assert len(match.player_stats) == 2

    listing = admin_client.get("/api/matches")
    assert listing.status_code == 200
    matches = TypeAdapter(list[schemas.MatchSummary]).validate_python(listing.json())
    assert len(matches) == 1


@pytest.mark.parametrize(
    ("data", "winner"),
    # The two shapes deadlock-api answers with.
    [(_deadlock_match_fixture(), 2), (_single_match_fixture(149431448), 1)],
)
def test_import_match_knows_the_winner(
    admin_client: TestClient, monkeypatch, tmp_path, data: dict[str, Any], winner: int
):
    """Without it, a grand final is never decided and the next draft stays closed."""
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(json.dumps(data), encoding="utf-8")

    for _ in range(2):
        response = admin_client.post(
            "/api/matches/import", json={"match_id": 149431448}
        )
        assert response.json()["winner"] == winner


def test_import_match_unresolved_teams_returns_400(
    admin_client: TestClient, monkeypatch, tmp_path
):
    # No players have account ids assigned, so both teams are unresolvable.
    _ = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"})
    _ = admin_client.post("/api/teams", json={"name": "Melee Creeps"})
    _ = admin_client.post("/api/players", json={"name": "Zergyy"})
    _ = admin_client.post("/api/players", json={"name": "Birdring"})
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )

    response = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    assert response.status_code == 400
    assert "account ids" in response.json()["detail"]


def test_import_match_fetches_and_caches_when_no_cache(
    admin_client: TestClient, monkeypatch, tmp_path
):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    calls: list[int] = []
    monkeypatch.setattr(
        deadlock_api,
        "fetch_match_metadata",
        lambda match_id: calls.append(match_id) or _deadlock_match_fixture(),
    )

    response = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    assert response.status_code == 200
    assert calls == [149431448]
    assert (tmp_path / "149431448.json").is_file()


def test_import_match_uses_cache_without_fetching(
    admin_client: TestClient, monkeypatch, tmp_path
):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )
    calls: list[int] = []
    monkeypatch.setattr(
        deadlock_api,
        "fetch_match_metadata",
        lambda match_id: calls.append(match_id) or _deadlock_match_fixture(),
    )

    response = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    assert response.status_code == 200
    assert calls == []


def test_import_match_refresh_fetches_anyway(
    admin_client: TestClient, monkeypatch, tmp_path
):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )
    calls: list[int] = []
    monkeypatch.setattr(
        deadlock_api,
        "fetch_match_metadata",
        lambda match_id: calls.append(match_id) or _deadlock_match_fixture(),
    )

    response = admin_client.post(
        "/api/matches/import", json={"match_id": 149431448, "refresh": True}
    )

    assert response.status_code == 200
    assert calls == [149431448]


def test_get_match_and_list_matches(admin_client: TestClient, monkeypatch, tmp_path):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )
    imported = schemas.Match.model_validate(
        admin_client.post("/api/matches/import", json={"match_id": 149431448}).json()
    )

    listing = admin_client.get("/api/matches")
    assert listing.status_code == 200
    matches = TypeAdapter(list[schemas.MatchSummary]).validate_python(listing.json())
    assert [(m.valve_match_id, m.team1_name, m.team2_name) for m in matches] == [
        (149431448, "Buff Enjoyers", "Melee Creeps")
    ]

    detail = admin_client.get(f"/api/matches/{imported.id}")
    assert detail.status_code == 200
    match = schemas.Match.model_validate(detail.json())
    assert len(match.player_stats) == 2


def test_get_match_not_found(admin_client: TestClient):
    response = admin_client.get("/api/matches/999")

    assert response.status_code == 404


# --- Tournaments ---


def _import_fixture_match(
    admin_client: TestClient, monkeypatch, tmp_path
) -> schemas.MatchSummary:
    """Import the shared deadlock fixture so a real (team-linked) match exists."""
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(
        json.dumps(_deadlock_match_fixture()), encoding="utf-8"
    )
    _ = admin_client.post("/api/matches/import", json={"match_id": 149431448})
    listing = admin_client.get("/api/matches")
    return TypeAdapter(list[schemas.MatchSummary]).validate_python(listing.json())[0]


def test_create_tournament_default_region(admin_client: TestClient):
    response = admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"})

    assert response.status_code == 201
    tournament = schemas.Tournament.model_validate(response.json())
    assert tournament.id == 1
    assert tournament.name == "NA Qualifiers"
    assert tournament.region is None
    assert tournament.matches == []


def test_create_tournament_with_region(admin_client: TestClient):
    response = admin_client.post(
        "/api/tournaments", json={"name": "EU Masters", "region": "EU"}
    )

    assert response.status_code == 201
    tournament = schemas.Tournament.model_validate(response.json())
    assert tournament.region == Region.EU


def test_create_tournament_long_name(admin_client: TestClient):
    name = "Deadlock Night Shift #67 - North America"
    assert len(name) > 32
    response = admin_client.post(
        "/api/tournaments", json={"name": name, "region": "NA"}
    )

    assert response.status_code == 201
    assert schemas.Tournament.model_validate(response.json()).name == name


def test_list_tournaments(admin_client: TestClient):
    _ = admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"})
    _ = admin_client.post(
        "/api/tournaments", json={"name": "EU Masters", "region": "APAC"}
    )

    listing = TypeAdapter(list[schemas.TournamentSummary]).validate_python(
        admin_client.get("/api/tournaments").json()
    )

    assert [(t.name, t.region) for t in listing] == [
        ("NA Qualifiers", None),
        ("EU Masters", Region.APAC),
    ]


def test_duplicate_tournament_name_conflict(admin_client: TestClient):
    first = admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"})
    assert first.status_code == 201

    duplicate = admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"})

    assert duplicate.status_code == 409


def test_create_tournament_invalid_region(admin_client: TestClient):
    response = admin_client.post(
        "/api/tournaments", json={"name": "Bad Region", "region": "SA"}
    )

    assert response.status_code == 422


def test_patch_tournament_rename_and_region(admin_client: TestClient):
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )

    response = admin_client.patch(
        f"/api/tournaments/{tournament.id}",
        json={"name": "NA Playoffs", "region": "NA"},
    )

    assert response.status_code == 200
    updated = schemas.Tournament.model_validate(response.json())
    assert updated.name == "NA Playoffs"
    assert updated.region == Region.NA


def test_patch_tournament_clears_region(admin_client: TestClient):
    tournament = schemas.Tournament.model_validate(
        admin_client.post(
            "/api/tournaments", json={"name": "NA Qualifiers", "region": "NA"}
        ).json()
    )

    response = admin_client.patch(
        f"/api/tournaments/{tournament.id}", json={"region": None}
    )

    assert response.status_code == 200
    assert schemas.Tournament.model_validate(response.json()).region is None


def test_patch_tournament_duplicate_name_conflict(admin_client: TestClient):
    _ = admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"})
    other = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "EU Masters"}).json()
    )

    response = admin_client.patch(
        f"/api/tournaments/{other.id}", json={"name": "NA Qualifiers"}
    )

    assert response.status_code == 409


def test_patch_tournament_not_found(admin_client: TestClient):
    response = admin_client.patch("/api/tournaments/999", json={"name": "EU Masters"})

    assert response.status_code == 404


def test_add_match_to_tournament(admin_client: TestClient, monkeypatch, tmp_path):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )

    response = admin_client.post(
        f"/api/tournaments/{tournament.id}/matches", json={"match_id": match.id}
    )

    assert response.status_code == 200
    tournament = schemas.Tournament.model_validate(response.json())
    assert [m.id for m in tournament.matches] == [match.id]
    assert tournament.matches[0].team1_name == "Buff Enjoyers"

    # The match list now reports the tournament assignment.
    listing = TypeAdapter(list[schemas.MatchSummary]).validate_python(
        admin_client.get("/api/matches").json()
    )
    assert listing[0].tournament_id == tournament.id


def test_add_match_twice_conflict(admin_client: TestClient, monkeypatch, tmp_path):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )
    _ = admin_client.post(
        f"/api/tournaments/{tournament.id}/matches", json={"match_id": match.id}
    )

    response = admin_client.post(
        f"/api/tournaments/{tournament.id}/matches", json={"match_id": match.id}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Match already belongs to a tournament"


def test_add_match_already_in_other_tournament_conflict(
    admin_client: TestClient, monkeypatch, tmp_path
):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)
    first = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )
    second = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "EU Masters"}).json()
    )
    _ = admin_client.post(
        f"/api/tournaments/{first.id}/matches", json={"match_id": match.id}
    )

    response = admin_client.post(
        f"/api/tournaments/{second.id}/matches", json={"match_id": match.id}
    )

    assert response.status_code == 409


def test_add_match_to_missing_tournament(
    admin_client: TestClient, monkeypatch, tmp_path
):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)

    response = admin_client.post(
        "/api/tournaments/999/matches", json={"match_id": match.id}
    )

    assert response.status_code == 404


def test_add_missing_match_to_tournament(admin_client: TestClient):
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )

    response = admin_client.post(
        f"/api/tournaments/{tournament.id}/matches", json={"match_id": 999}
    )

    assert response.status_code == 404


def test_remove_match_from_tournament(admin_client: TestClient, monkeypatch, tmp_path):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )
    _ = admin_client.post(
        f"/api/tournaments/{tournament.id}/matches", json={"match_id": match.id}
    )

    response = admin_client.delete(
        f"/api/tournaments/{tournament.id}/matches/{match.id}"
    )

    assert response.status_code == 200
    tournament = schemas.Tournament.model_validate(response.json())
    assert tournament.matches == []

    listing = TypeAdapter(list[schemas.MatchSummary]).validate_python(
        admin_client.get("/api/matches").json()
    )
    assert listing[0].tournament_id is None


def test_remove_match_not_in_tournament_returns_404(
    admin_client: TestClient, monkeypatch, tmp_path
):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)
    tournament = schemas.Tournament.model_validate(
        admin_client.post("/api/tournaments", json={"name": "NA Qualifiers"}).json()
    )

    response = admin_client.delete(
        f"/api/tournaments/{tournament.id}/matches/{match.id}"
    )

    assert response.status_code == 404


def test_remove_match_from_missing_tournament_returns_404(
    admin_client: TestClient, monkeypatch, tmp_path
):
    match = _import_fixture_match(admin_client, monkeypatch, tmp_path)

    response = admin_client.delete(f"/api/tournaments/999/matches/{match.id}")

    assert response.status_code == 404


def test_match_belongs_to_tournament(db: Session):
    tournament = Tournament(name="NA Qualifiers", region=Region.EU)
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="AUSKR")
    match = Match(
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=team_a,
        team2=team_b,
        tournament=tournament,
    )
    db.add_all([tournament, team_a, team_b, match])
    db.commit()

    match = db.scalar(select(Match).where(Match.id == match.id))
    assert match is not None
    assert match.tournament is not None
    assert match.tournament.name == "NA Qualifiers"
    assert match in match.tournament.matches


def test_delete_tournament_leaves_matches_unassigned(db: Session):
    tournament = Tournament(name="NA Qualifiers")
    team_a = Team(name="Buff Enjoyers")
    team_b = Team(name="AUSKR")
    match = Match(
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=team_a,
        team2=team_b,
        tournament=tournament,
    )
    db.add_all([tournament, team_a, team_b, match])
    db.commit()
    match_id = match.id

    db.delete(tournament)
    db.commit()

    match = db.get(Match, match_id)
    assert match is not None
    assert match.tournament_id is None


# --- Scoring engine ---


def test_units_for_heavy_and_light():
    assert scoring.units_for(Stat.KILLS, 900) == 900
    assert scoring.units_for(Stat.DAMAGE, 2500) == 2.5
    assert scoring.units_for(Stat.HEALING, 8355) == 8.355
    assert scoring.units_for(Stat.NET_WORTH, 1000) == 1.0


def test_resolve_modifiers_combine():
    item = Item(
        name="Glass Cannon",
        effects=[
            ItemEffect(stat=Stat.DAMAGE, multiplier=1.25, add_points=0.0),
            ItemEffect(stat=Stat.DEATHS, multiplier=1.0, add_points=-1.0),
        ],
    )
    mods = scoring.resolve_modifiers([item])
    assert mods[Stat.DAMAGE] == (1.25, 0.0)
    assert mods[Stat.DEATHS] == (1.0, -1.0)


def test_per_stat_points_with_item():
    scheme = ScoringScheme(
        name="Default",
        points={
            Stat.KILLS.value: 3,
            Stat.DEATHS.value: 0,
            Stat.ASSISTS.value: 1,
            Stat.DAMAGE.value: 1,
            Stat.HEALING.value: 1,
            Stat.NET_WORTH.value: 0,
        },
    )
    item = Item(
        name="Glass Cannon",
        effects=[
            ItemEffect(stat=Stat.DAMAGE, multiplier=1.25, add_points=0.0),
            ItemEffect(stat=Stat.DEATHS, multiplier=1.0, add_points=-1.0),
        ],
    )
    raw = {stat.value: 0 for stat in Stat}
    raw[Stat.KILLS.value] = 3
    raw[Stat.DEATHS.value] = 2
    raw[Stat.DAMAGE.value] = 2000
    points = scoring.per_stat_points(raw, scheme, scoring.resolve_modifiers([item]))

    assert points[Stat.KILLS.value] == 9.0
    # deaths: 2 units * (0 * 1 + (-1)) = -2
    assert points[Stat.DEATHS.value] == -2.0
    # damage: 2 units * (1 * 1.25 + 0) = 2.5
    assert points[Stat.DAMAGE.value] == 2.5


def test_seed_default_scoring_idempotent(db: Session):
    scheme, items = seed.seed_default_scoring(db)
    assert scheme.is_default
    assert scheme.name == "Default"
    assert len(items) == 29
    # Re-running does not duplicate.
    seed.seed_default_scoring(db)
    assert db.scalar(select(func.count()).select_from(Item)) == 29
    assert db.scalar(select(func.count()).select_from(ScoringScheme)) == 1


def test_actual_player_score_aggregation(db: Session):
    """Score a player against a match, applying a Glass Cannon modifier."""
    seed.seed_default_scoring(db)
    match = Match(
        valve_match_id=149431448,
        date_played=datetime(2025, 1, 15, 20, 30, tzinfo=UTC),
        team1=Team(name="Buff Enjoyers"),
        team2=Team(name="Melee Creeps"),
    )
    db.add(
        PlayerMatchStats(
            player=Player(name="Zergyy"),
            match=match,
            kills=9,
            deaths=7,
            assists=13,
            player_damage=48717,
            healing=8355,
        )
    )
    db.commit()
    glass_cannon = db.scalars(select(Item).where(Item.name == "Glass Cannon")).one()

    scheme = db.scalars(
        select(ScoringScheme).where(ScoringScheme.is_default.is_(True))
    ).one()
    player = db.scalars(select(Player).where(Player.name == "Zergyy")).one()
    stats_rows = list(db.scalars(select(PlayerMatchStats)))
    mods = scoring.resolve_modifiers([glass_cannon])
    score = scoring._score_player(player.id, player.name, stats_rows, scheme, mods)
    # kills 27 + assists 13 + damage 48.717*1.6 + healing 8.355 + deaths -7
    assert round(score.total, 2) == round(27 + 13 + (48.717 * 1.6) + 8.355 - 7, 2)


# --- Scoring endpoints ---


def test_create_and_list_items(admin_client: TestClient):
    response = admin_client.post(
        "/api/items",
        json={
            "name": "Glass Cannon",
            "description": "Damage boost, death penalty",
            "effects": [
                {"stat": "damage", "multiplier": 1.25, "add_points": 0.0},
                {"stat": "deaths", "multiplier": 1.0, "add_points": -1.0},
            ],
        },
    )
    assert response.status_code == 201
    item = schemas.Item.model_validate(response.json())
    assert item.name == "Glass Cannon"

    listing = admin_client.get("/api/items")
    assert listing.status_code == 200
    items = TypeAdapter(list[schemas.Item]).validate_python(listing.json())
    assert len(items) == 1
    assert items[0].icon is None


def test_item_icon_round_trip(admin_client: TestClient):
    created = admin_client.post(
        "/api/items", json={"name": "Iconic", "icon": "headshot_booster"}
    )
    assert created.status_code == 201
    item_id = created.json()["id"]
    assert created.json()["icon"] == "headshot_booster"

    # Patching other fields leaves the icon alone.
    patched = admin_client.patch(f"/api/items/{item_id}", json={"description": "x"})
    assert patched.json()["icon"] == "headshot_booster"

    patched = admin_client.patch(
        f"/api/items/{item_id}", json={"icon": "toxic_bullets"}
    )
    assert patched.json()["icon"] == "toxic_bullets"

    # An explicit null clears it.
    cleared = admin_client.patch(f"/api/items/{item_id}", json={"icon": None})
    assert cleared.json()["icon"] is None
    (saved,) = admin_client.get("/api/items").json()
    assert saved["icon"] is None


def test_item_empty_icon_is_stored_as_none(admin_client: TestClient):
    created = admin_client.post("/api/items", json={"name": "Plain", "icon": ""})
    assert created.status_code == 201
    assert created.json()["icon"] is None
    patched = admin_client.patch(
        f"/api/items/{created.json()['id']}", json={"icon": ""}
    )
    assert patched.json()["icon"] is None


def test_create_scheme(admin_client: TestClient):
    response = admin_client.post(
        "/api/scoring-schemes",
        json={
            "name": "Custom",
            "points": {
                "kills": 5,
                "deaths": -1,
                "assists": 2,
                "damage": 1,
                "healing": 1,
                "net_worth": 0,
            },
            "is_default": True,
        },
    )
    assert response.status_code == 201
    scheme = schemas.ScoringSchemeSummary.model_validate(response.json())
    assert scheme.points[scheme_points_stat(scheme, "kills")] == 5

    listed = admin_client.get("/api/scoring-schemes").json()
    assert scheme.id in [row["id"] for row in listed]


def scheme_points_stat(scheme: schemas.ScoringSchemeSummary, key: str) -> Stat:
    return next(k for k in scheme.points if k.value == key)


def test_score_test_endpoint_default_scheme(
    admin_client: TestClient, monkeypatch, tmp_path
):
    _create_rostered_players(admin_client)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    (tmp_path / "149431448.json").write_text(json.dumps(_deadlock_match_fixture()))
    _ = admin_client.post("/api/matches/import", json={"match_id": 149431448})

    players = TypeAdapter(list[schemas.Player]).validate_python(
        admin_client.get("/api/players").json()
    )
    zergyy = next(p for p in players if p.name == "Zergyy")
    match_id = admin_client.get("/api/matches").json()[0]["id"]

    response = admin_client.post(
        "/api/scores/test",
        json={
            "match_ids": [match_id],
            "players": [{"player_id": zergyy.id, "item_ids": []}],
        },
    )

    assert response.status_code == 200
    result = schemas.TestScoreResult.model_validate(response.json())
    assert len(result.players) == 1
    assert result.players[0].player_name == "Zergyy"
    # 9 kills*3 + 13 assists + 48.717 damage + 8.355 healing
    assert round(result.players[0].total, 2) == round(27 + 13 + 48.717 + 8.355, 2)
    assert round(result.total, 2) == round(result.players[0].total, 2)


def test_pages_and_api_have_separate_urls(
    admin_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr("dl_fantasy.app.FRONTEND_DIST", tmp_path)
    team = admin_client.post("/api/teams", json={"name": "Buff Enjoyers"}).json()
    player = admin_client.post("/api/players", json={"name": "Zergyy"}).json()

    for path in (f"/teams/{team['id']}", f"/players/{player['id']}"):
        assert admin_client.get(path).text == "<html></html>"
        assert admin_client.get(f"/api{path}").json()["id"] == 1

    unknown = admin_client.get("/api/nope")
    assert unknown.status_code == 404
    assert unknown.headers["content-type"] == "application/json"


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/{absolute}",
        "/%2f{absolute}",
        "/link.txt",
        "/%00",
    ],
)
def test_frontend_serves_no_files_outside_the_build(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>")
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (dist / "link.txt").symlink_to(secret)
    monkeypatch.setattr("dl_fantasy.app.FRONTEND_DIST", dist)

    # Built in full, so the client doesn't read "//tmp" as a host name.
    response = client.get("http://testserver" + path.format(absolute=secret))

    # The page, or an error for a missing asset.
    assert response.text in ("<html></html>", '{"detail":"No such file"}')


def test_frontend_hashed_assets_are_cached_forever(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html></html>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg></svg>")
    monkeypatch.setattr("dl_fantasy.app.FRONTEND_DIST", tmp_path)

    asset = client.get("/assets/app-abc123.js")
    favicon = client.get("/favicon.svg")
    page = client.get("/players/1")

    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    # Browsers check these for a new version each time.
    assert favicon.headers["cache-control"] == "no-cache"
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/index.html").headers["cache-control"] == "no-cache"
    # Not the page: it can't stand in for a script an older build had.
    assert client.get("/assets/app-old456.js").status_code == 404


def test_responses_tell_browsers_what_to_refuse(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr("dl_fantasy.app.FRONTEND_DIST", tmp_path)

    for path in ("/", "/index.html", "/players/1"):
        policy = client.get(path).headers["content-security-policy"]
        assert "default-src 'self'" in policy and "unsafe" not in policy
    for path in ("/", "/api/players", "/api/nothing"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"


def test_name_taken_at_the_same_moment_is_a_conflict(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    admin_client.post("/api/teams", json={"name": "Cloud9"})
    # As if the other admin saved right after this one's name was checked.
    monkeypatch.setattr(
        "dl_fantasy.routers.teams.ensure_unique_name", lambda *a, **k: None
    )

    response = admin_client.post("/api/teams", json={"name": "Cloud9"})

    assert response.status_code == 409
    assert "Reload and try again" in response.json()["detail"]
    assert len(admin_client.get("/api/teams").json()) == 1


def test_times_are_stored_and_read_in_utc(db: Session):
    kyiv = timezone(timedelta(hours=2))
    db.add(
        SyncRun(started_at=datetime(2027, 1, 6, 1, tzinfo=kyiv), ok=True, message="")
    )
    db.commit()

    assert db.scalar(select(SyncRun.started_at)) == datetime(2027, 1, 5, 23, tzinfo=UTC)
    # Compared with times in any zone, and still in UTC in an aggregate.
    at = SyncRun.started_at == datetime(2027, 1, 6, 1, tzinfo=kyiv)
    newest = db.scalar(select(func.max(SyncRun.started_at)).where(at))
    assert newest is not None and newest.utcoffset() == timedelta(0)


def test_update_item_effects_keeps_same_stat(admin_client: TestClient):
    effect = {"stat": "damage", "multiplier": 1.25, "add_points": 0}
    created = admin_client.post(
        "/api/items", json={"name": "Glass", "effects": [effect]}
    )

    changed = {**effect, "multiplier": 1.5}
    response = admin_client.patch(
        f"/api/items/{created.json()['id']}", json={"effects": [changed]}
    )

    assert response.status_code == 200
    assert response.json()["effects"] == [changed]


def test_deleted_seed_item_stays_deleted(admin_client: TestClient, db: Session):
    _ = seed.seed_default_scoring(db)
    item_id = admin_client.get("/api/items").json()[0]["id"]

    assert admin_client.delete(f"/api/items/{item_id}").status_code == 204
    _ = seed.seed_default_scoring(db)

    assert len(admin_client.get("/api/items").json()) == 28


def test_there_is_always_a_default_scheme(admin_client: TestClient):
    url = "/api/scoring-schemes"
    first, second = (
        admin_client.post(url, json={"name": name, "is_default": True}).json()["id"]
        for name in ("First", "Second")
    )

    def default_ids() -> list[int]:
        return [row["id"] for row in admin_client.get(url).json() if row["is_default"]]

    refused = admin_client.patch(f"{url}/{second}", json={"is_default": False})
    assert refused.status_code == 409 and default_ids() == [second]
    # Nothing to undo for one that isn't the default.
    other = admin_client.patch(f"{url}/{first}", json={"is_default": False})
    assert other.status_code == 200 and default_ids() == [second]
    assert admin_client.patch(f"{url}/{first}", json={"is_default": True}).is_success
    assert default_ids() == [first]


def test_default_scheme_cannot_be_deleted(admin_client: TestClient):
    first = admin_client.post(
        "/api/scoring-schemes", json={"name": "A", "is_default": True}
    )
    second = admin_client.post("/api/scoring-schemes", json={"name": "B"})

    assert (
        admin_client.delete(f"/api/scoring-schemes/{first.json()['id']}").status_code
        == 409
    )
    assert (
        admin_client.delete(f"/api/scoring-schemes/{second.json()['id']}").status_code
        == 204
    )


@pytest.mark.parametrize("path", ["players", "teams", "matches", "tournaments"])
def test_delete_missing_row(admin_client: TestClient, path: str):
    assert admin_client.delete(f"/api/{path}/999").status_code == 404


def test_create_player_from_steam_profile_url(admin_client: TestClient):
    # A steamID64 is the account id plus a fixed offset, so no lookup is needed.
    url = f"https://steamcommunity.com/profiles/{76561197960265728 + 907057613}"
    created = admin_client.post(
        "/api/players", json={"name": "Yoshi", "steam_profile_url": url}
    )
    assert created.status_code == 201
    assert created.json()["account_id"] == 907057613

    again = admin_client.post(
        "/api/players", json={"name": "Copy", "steam_profile_url": url}
    )
    assert again.status_code == 409
    bad = admin_client.post(
        "/api/players", json={"name": "Bad", "steam_profile_url": "nope"}
    )
    assert bad.status_code == 400
    assert len(admin_client.get("/api/players").json()) == 1


def _add_match(
    db: Session, day: int, teams: tuple[Team, Team], winning_side: int | None = None
) -> Match:
    """A match on ``day``; with a winner, also the lobby it was imported from."""
    match = Match(
        valve_match_id=1000 + day,
        date_played=datetime(2026, 12, day, 20, tzinfo=UTC),
        team1=teams[0],
        team2=teams[1],
    )
    db.add(match)
    if winning_side is not None:
        db.add(
            MatchCandidate(
                valve_match_id=1000 + day,
                started_at=match.date_played,
                duration_s=1800,
                winning_side=winning_side,
                data={},
            )
        )
    db.flush()
    return match


def test_match_results(client: TestClient, db: Session):
    teams = (Team(name="Buff Enjoyers"), Team(name="Melee Creeps"))
    tournament = Tournament(name="Night Shift")
    tournament.matches = [_add_match(db, 3, teams, winning_side=0)]
    db.add(tournament)
    _add_match(db, 2, teams, winning_side=1)
    unknown = _add_match(db, 1, teams)
    db.commit()

    rows = client.get("/api/matches").json()

    assert [(r["winner"], r["duration_s"], r["tournament_name"]) for r in rows] == [
        (1, 1800, "Night Shift"),
        (2, 1800, None),
        (None, None, None),
    ]
    detail = client.get(f"/api/matches/{rows[0]['id']}").json()
    assert (detail["winner"], detail["duration_s"]) == (1, 1800)
    assert detail["tournament_name"] == "Night Shift"
    assert client.get(f"/api/matches/{unknown.id}").json()["winner"] is None


def test_match_participants_include_unlinked_accounts(client: TestClient, db: Session):
    match = _add_match(db, 1, (Team(name="Buff Enjoyers"), Team(name="Melee Creeps")))
    db.add(
        MatchParticipant(
            match_id=match.id,
            account_id=100,
            side=1,
            hero_id=1,
            player_damage=20000,
            healing=3000,
        )
    )
    db.commit()

    (row,) = client.get(f"/api/matches/{match.id}").json()["participants"]

    assert (row["player_id"], row["player_name"]) == (None, None)
    assert (row["hero_id"], row["hero"]) == (1, "Infernus")
    assert (row["player_damage"], row["healing"]) == (20000, 3000)


def test_team_matches(client: TestClient, db: Session):
    a, b, c = (Team(name=name) for name in ("Buff Enjoyers", "Melee Creeps", "AUSKR"))
    older = _add_match(db, 1, (a, b), winning_side=0)
    newer = _add_match(db, 2, (c, a))
    _add_match(db, 3, (b, c))
    db.commit()

    rows = client.get(f"/api/teams/{a.id}/matches").json()

    assert [row["id"] for row in rows] == [newer.id, older.id]
    assert (rows[1]["team1_id"], rows[1]["team2_id"]) == (a.id, b.id)
    assert client.get("/api/teams/999/matches").status_code == 404


def test_player_matches(client: TestClient, db: Session):
    a, b = Team(name="Buff Enjoyers"), Team(name="Melee Creeps")
    # Has since moved to the team they played against.
    player = Player(name="Zergyy", team=b)
    db.add(player)
    won = _add_match(db, 3, (b, a), winning_side=1)
    lost = _add_match(db, 2, (a, b), winning_side=1)
    no_result = _add_match(db, 1, (a, b))
    no_participant = _add_match(db, 4, (a, b), winning_side=0)
    for match, side in [(won, 1), (lost, 0), (no_result, 0), (no_participant, None)]:
        db.add(
            PlayerMatchStats(player_id=player.id, match_id=match.id, player_damage=9000)
        )
        if side is not None:
            db.add(
                MatchParticipant(
                    match_id=match.id,
                    account_id=100,
                    side=side,
                    hero_id=1,
                    player_id=player.id,
                )
            )
    db.commit()

    rows = client.get(f"/api/players/{player.id}/matches").json()

    assert [(r["match_id"], r["won"], r["hero"]) for r in rows] == [
        (no_participant.id, None, None),
        (won.id, True, "Infernus"),
        (lost.id, False, "Infernus"),
        (no_result.id, None, "Infernus"),
    ]
    assert rows[0]["team"] is None
    assert [r["team"]["name"] for r in rows[1:]] == ["Buff Enjoyers"] * 3
    assert [r["opponent"]["name"] for r in rows[1:]] == ["Melee Creeps"] * 3
    assert rows[1]["player_damage"] == 9000
    assert client.get("/api/players/999/matches").status_code == 404


def test_without_the_items_file_the_app_starts_with_an_empty_set(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An older Docker volume over seed_data doesn't have it."""
    monkeypatch.setattr(seed, "ITEMS_FILE", tmp_path / "items.json")
    for _ in range(2):
        assert seed.ensure_seed_items(db) == []
    assert db.scalars(select(ItemSet.is_active)).all() == [True]
