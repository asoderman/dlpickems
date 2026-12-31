"""The app in a real browser, above all the whole game: sign in, draft, see the score.

Runs the app on a temporary database, with a stand-in for Steam. Needs the built
frontend and a browser:

    npm run build --prefix frontend
    uv run playwright install chromium
    uv run pytest tests/e2e
"""

import os

# Before anything imports the app, which would otherwise use the dev database.
os.environ["DATABASE_URL"] = "sqlite://"

import re
import socket
import threading
import time
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from playwright.sync_api import Browser, Page, expect, sync_playwright
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from dl_fantasy.app import FRONTEND_DIST, app
from dl_fantasy.db import enable_sqlite_foreign_keys, get_db, upgrade
from dl_fantasy.models import (
    Match,
    Player,
    PlayerMatchStats,
    Region,
    Team,
    Tournament,
    TournamentEvent,
    TournamentTeam,
    User,
    UserRole,
    UserScore,
    UserTeam,
)
from dl_fantasy.services import avatars, seed, sessions, steam_auth, steam_ids
from dl_fantasy.services.sync import schedule

STEAM_ID = 76561197960265729
KILLS = 10
# What the default scheme gives for a player's only match.
POINTS_PER_PLAYER = 3 * KILLS


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _serve(application: FastAPI, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    config = uvicorn.Config(
        application,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        # The app's start-up seeds its own database, not the temporary one.
        lifespan="off",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "The server did not start"
        time.sleep(0.02)
    return server, thread


def _fake_steam(login_url: str) -> FastAPI:
    """Signs everyone in as STEAM_ID, and confirms it when asked."""
    steam = FastAPI()

    @steam.get("/openid/login")
    def approve(request: Request) -> RedirectResponse:
        return_to = request.query_params["openid.return_to"]
        claimed = f"https://steamcommunity.com/openid/id/{STEAM_ID}"
        fields = {
            "ns": steam_auth.OPENID_NS,
            "mode": "id_res",
            "op_endpoint": login_url,
            "claimed_id": claimed,
            "identity": claimed,
            "return_to": return_to,
            "response_nonce": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}e2e",
            "assoc_handle": "1",
            "signed": ",".join(sorted(steam_auth._REQUIRED_SIGNED)),
            "sig": "x",
        }
        query = urlencode({f"openid.{key}": value for key, value in fields.items()})
        return RedirectResponse(f"{return_to}&{query}")

    @steam.post("/openid/login")
    def confirm() -> PlainTextResponse:
        return PlainTextResponse("ns:x\nis_valid:true\n")

    return steam


def _add_week(db: Session, starts_at: datetime, number: int) -> None:
    """One Night Shift per region, all at once, each with three known teams."""
    for region in Region:
        tournament = Tournament(name=f"#{number} {region}", region=region)
        db.add(tournament)
        db.flush()
        db.add(
            TournamentEvent(
                tournament_id=tournament.id,
                region=region,
                series_number=number,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(minutes=1),
            )
        )
        for i in range(3):
            team = Team(name=f"{region}-{number}-{i}")
            team.players = [Player(name=f"{team.name}-{p}") for p in range(6)]
            db.add(team)
            db.flush()
            db.add(TournamentTeam(tournament_id=tournament.id, team_id=team.id))
    db.commit()


def _post_results(db: Session) -> None:
    """Every player of the week plays one match."""
    for tournament in db.scalars(select(Tournament)).all():
        team_ids = db.scalars(
            select(TournamentTeam.team_id).where(
                TournamentTeam.tournament_id == tournament.id
            )
        ).all()
        for i, team_id in enumerate(team_ids):
            match = Match(
                date_played=datetime.now(UTC),
                team1_id=team_id,
                team2_id=team_ids[i - 1],
                tournament_id=tournament.id,
            )
            db.add(match)
            db.flush()
            for player in db.scalars(select(Player).where(Player.team_id == team_id)):
                db.add(
                    PlayerMatchStats(
                        player_id=player.id, match_id=match.id, kills=KILLS
                    )
                )
    db.commit()


@pytest.fixture()
def database(tmp_path: Path) -> Generator[sessionmaker[Session]]:
    url = f"sqlite:///{tmp_path / 'e2e.db'}"
    upgrade(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", enable_sqlite_foreign_keys)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


@pytest.fixture()
def site(
    database: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Generator[str]:
    """The address of the running app."""
    if not (FRONTEND_DIST / "index.html").is_file():
        pytest.fail("Build the frontend first: npm run build --prefix frontend")
    port, steam_port = _free_port(), _free_port()
    url = f"http://localhost:{port}"
    steam_url = f"http://localhost:{steam_port}/openid/login"
    monkeypatch.setattr(steam_auth, "PUBLIC_URL", url)
    monkeypatch.setattr(steam_auth, "STEAM_OPENID_URL", steam_url)
    monkeypatch.setattr(steam_ids, "fetch_display_name", lambda _: "Yoshi")

    def get_test_db() -> Generator[Session]:
        with database() as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    running = [_serve(app, port), _serve(_fake_steam(steam_url), steam_port)]
    yield url
    for server, _ in running:
        server.should_exit = True
    for _, thread in running:
        thread.join(timeout=10)
    app.dependency_overrides.clear()
    avatars.clear()


@pytest.fixture()
def browser() -> Generator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def _open(browser: Browser, site: str) -> Page:
    # Reduced motion, so the test doesn't wait for the medallions to appear.
    context = browser.new_context(reduced_motion="reduce")
    # Nothing outside this machine, such as the Twitch player.
    context.route(
        re.compile(r"^https?://(?!localhost[:/])"), lambda route: route.abort()
    )
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.goto(site)
    return page


def _souls(page: Page) -> int:
    return int(re.sub(r"\D", "", page.get_by_test_id("souls").inner_text()))


def test_sign_in_draft_and_see_the_score(
    site: str, database: sessionmaker[Session], browser: Browser
):
    with database() as db:
        seed.ensure_default_scheme(db)
        # Without items, so that the score is known. Everything has started, and the
        # lock is an hour away until an admin moves it.
        _add_week(db, datetime.now(UTC) - timedelta(minutes=5), 1)
        admin = User(steam_id="2", display_name="Admin", role=UserRole.ADMIN)
        db.add(admin)
        db.commit()
        admin_cookie = sessions.start(db, admin)

    # Sign in.
    page = _open(browser, site)
    expect(page.get_by_text("How it works")).to_be_visible()
    page.get_by_role("button", name="Menu").click()
    menu = page.get_by_role("navigation", name="Site")
    links = menu.locator("> a:not(.site-menu__contact)")
    expect(links).to_have_text(
        ["Home", "Demo Draft", "Leaderboards", "Players", "Teams", "Matches"]
    )
    page.goto(f"{site}/draft")
    expect(page.get_by_text("Sign in to draft your own team.")).to_be_visible()
    page.goto(site)
    page.get_by_role("link", name="Sign in through Steam").first.click()
    expect(page.get_by_text("Choice 1 of 6")).to_be_visible()
    assert _souls(page) == 24000

    # The home page now leads to the draft instead of to Steam.
    page.get_by_role("button", name="Menu").click()
    expect(links).to_have_text(
        [
            "Home",
            "Draft",
            "Previous results",
            "Leaderboards",
            "Players",
            "Teams",
            "Matches",
            "Demo Draft",
        ]
    )
    menu.get_by_role("link", name="Home", exact=True).click()
    expect(page.get_by_text("How it works")).to_be_visible()
    expect(page.get_by_role("link", name="Sign in through Steam")).to_have_count(0)
    page.get_by_role("link", name="Go to your draft").click()
    expect(page.get_by_text("Choice 1 of 6")).to_be_visible()

    # Draft one, sell them, re-roll, then fill the team.
    offered = page.locator(".medallion__button")
    offered.first.click()
    expect(page.get_by_text("Choice 2 of 6")).to_be_visible()
    assert _souls(page) == 23200
    page.get_by_role("button", name=re.compile("^Sell ")).click()
    expect(page.get_by_text("Choice 1 of 6")).to_be_visible()
    assert _souls(page) == 23600
    page.get_by_role("button", name=re.compile("Use Re-Roll")).click()
    expect(page.get_by_test_id("souls")).to_contain_text("22,800")
    for choice in range(1, 7):
        expect(page.get_by_text(f"Choice {choice} of 6")).to_be_visible()
        offered.first.click()
    expect(page.get_by_role("heading", name="Team complete")).to_be_visible()
    expect(page.locator("iframe[src*='channel=deadlocknightshift']")).to_be_attached()

    # An admin locks the teams, and scores the week once its results are in.
    admin_page = _open(browser, site)
    admin_page.context.add_cookies(
        [{"name": sessions.COOKIE, "value": admin_cookie, "url": site}]
    )
    admin_page.goto(f"{site}/admin?tab=weekly-draft")
    admin_page.get_by_label(re.compile("^Lock")).fill("0")
    admin_page.get_by_role("button", name="Save").click()
    expect(admin_page.get_by_text("Saved the settings")).to_be_visible()
    with database() as db:
        _post_results(db)
    admin_page.reload()
    admin_page.get_by_role("button", name="Score", exact=True).click()
    expect(admin_page.get_by_role("button", name="Score again")).to_be_visible()

    # The user finds their score.
    total = f"{6 * POINTS_PER_PLAYER:.2f}"
    page.goto(f"{site}/leaderboards")
    mine = page.locator(".leaderboard-mine")
    expect(mine).to_contain_text("Yoshi")
    expect(mine).to_contain_text(total)
    page.get_by_label("Week").select_option(index=1)
    mine.get_by_role("link", name="Yoshi").click()
    expect(page.locator(".stat-tiles")).to_contain_text(total)
    expect(page.locator(".drafted-list__points")).to_have_count(6)
    expect(page.locator(".drafted-list__points").first).to_contain_text(
        f"{POINTS_PER_PLAYER:.2f}"
    )
    expect(page.locator(".drafted-list__points").first).to_contain_text("1 game played")
    # Which links to that game.
    page.get_by_role("link", name="1 game played").first.click()
    expect(page.get_by_role("heading", name=re.compile("^Week of"))).to_be_visible()
    expect(page.locator(".stats-table__row-link")).to_have_count(1)
    page.go_back()
    expect(page.locator(".stat-tiles")).to_contain_text("1st of 1")
    # Nobody else to compare with.
    expect(page.get_by_text("Better than")).to_have_count(0)

    # And finds it again among their results.
    page.get_by_role("button", name="Menu").click()
    page.get_by_role("link", name="Previous results").click()
    expect(page.get_by_role("cell", name="1st of 1")).to_be_visible()
    page.locator(".stats-table__row-link").click()
    expect(page.locator(".stat-tiles")).to_contain_text(total)

    with database() as db:
        assert db.scalars(select(UserScore.total)).all() == [6 * POINTS_PER_PLAYER]
        assert len(db.scalars(select(UserTeam)).all()) == 1


def test_demo_result_is_compared_with_simulated_drafts(
    site: str, database: sessionmaker[Session], browser: Browser
):
    with database() as db:
        seed.ensure_default_scheme(db)
        _add_week(db, datetime.now(UTC) - timedelta(days=7), 1)
        _post_results(db)

    page = _open(browser, f"{site}/demo")
    for choice in range(1, 7):
        expect(page.get_by_text(f"Choice {choice} of 6")).to_be_visible()
        page.locator(".medallion__button").first.click()
    # Everyone scores the same, and ties count half.
    expect(
        page.get_by_role("heading", name="Better than 50% of 500 simulated drafts")
    ).to_be_visible()
    expect(page.locator(".drafted-list__points")).to_have_count(6)
    # So there is nothing to draw a curve of.
    expect(page.locator(".score-curve")).to_have_count(0)

    # Now that players differ, there is.
    with database() as db:
        for stats in db.scalars(select(PlayerMatchStats)):
            stats.kills = stats.player_id
        db.commit()
    page.get_by_role("button", name="Draft again").click()
    for choice in range(1, 7):
        expect(page.get_by_text(f"Choice {choice} of 6")).to_be_visible()
        page.locator(".medallion__button").first.click()
    curve = page.get_by_role("slider", name="Scores of 500 simulated drafts")
    expect(curve).to_be_visible()
    expect(page.locator(".score-curve__own")).to_contain_text("You")
    curve.press("ArrowRight")
    expect(page.locator(".score-curve__tooltip")).to_contain_text("Better than")

    page.goto(f"{site}/results")
    expect(page.get_by_text("Sign in to see how your drafts did.")).to_be_visible()


def _sign_in_as_admin(page: Page, site: str, database: sessionmaker[Session]) -> None:
    with database() as db:
        admin = User(steam_id="2", display_name="Admin", role=UserRole.ADMIN)
        db.add(admin)
        db.commit()
        cookie = sessions.start(db, admin)
    page.context.add_cookies([{"name": sessions.COOKIE, "value": cookie, "url": site}])


def test_only_admins_download_the_admin_page(
    site: str, database: sessionmaker[Session], browser: Browser
):
    page = _open(browser, site)
    files: list[str] = []
    page.on("request", lambda request: files.append(request.url))

    page.goto(f"{site}/admin")
    expect(page.get_by_text("Sign in with an admin account")).to_be_visible()
    assert not any("AdminTabs" in url for url in files)

    _sign_in_as_admin(page, site, database)
    page.goto(f"{site}/admin")
    expect(page.get_by_role("link", name="Weekly draft")).to_be_visible()
    assert any("AdminTabs" in url for url in files)


def test_admin_adds_the_week_before_a_tournament(
    site: str, browser: Browser, database: sessionmaker[Session]
) -> None:
    starts_at = datetime(2026, 12, 30, 21, tzinfo=UTC)
    name = "Deadlock Night Shift #{} - Europe"
    with database() as db:
        schedule.ensure_schedules(db)
        tournament = Tournament(name=name.format(69), region=Region.EU)
        db.add(tournament)
        db.flush()
        db.add(
            TournamentEvent(
                tournament_id=tournament.id,
                region=Region.EU,
                series_number=69,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(hours=5),
            )
        )
        db.commit()

    page = _open(browser, site)
    _sign_in_as_admin(page, site, database)
    page.goto(f"{site}/admin")
    page.get_by_role("link", name="Tournaments", exact=True).click()
    page.get_by_role("searchbox", name="Search tournaments").fill("#69")
    page.get_by_text("New tournament", exact=True).click()
    expect(page.get_by_role("button", name="APAC", exact=True)).to_be_disabled()
    page.get_by_role("button", name="EU #68", exact=True).click()
    expect(page.get_by_label("Name", exact=True)).to_have_value(name.format(68))
    page.get_by_role("button", name="Create", exact=True).click()

    # The new row opens for its teams, and both places offer the week before it.
    expect(page.get_by_role("heading", name="Participants")).to_be_in_viewport()
    expect(page.get_by_role("button", name="EU #67", exact=True)).to_be_visible()
    page.get_by_role("button", name="Add the week before (#67)").click()
    expect(page.get_by_label("Name", exact=True)).to_have_value(name.format(67))
    with database() as db:
        added = db.scalars(
            select(TournamentEvent).where(TournamentEvent.series_number == 68)
        ).one()
        assert added.region is Region.EU
        assert added.starts_at == starts_at - timedelta(days=7)
        assert added.tournament.name == name.format(68)


def test_pages_that_cannot_be_shown_say_so(
    site: str, database: sessionmaker[Session], browser: Browser
):
    page = _open(browser, f"{site}/nothing/here")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()

    # As when the site was updated since this tab was opened.
    page.context.route("**/AdminTabs-*.js", lambda route: route.fulfill(status=404))
    _sign_in_as_admin(page, site, database)
    page.goto(site)
    page.get_by_role("button", name="Menu").click()
    page.get_by_role("link", name="Admin").click()
    expect(page.get_by_role("heading", name="Something went wrong")).to_be_visible()

    # Another page works again without reloading.
    page.go_back()
    expect(page.get_by_role("heading", name="Something went wrong")).to_be_hidden()
    expect(page.get_by_text("How it works")).to_be_visible()

    # Nor is there anything to draft yet.
    page.goto(f"{site}/draft")
    expect(page.get_by_text("No Night Shift is planned yet")).to_be_visible()
