"""Extract a Deadlock team's active roster from a saved Liquipedia HTML file.

Usage:
    python scripts/fetch_liquipedia.py <path-to-html-file>

Workflow:
1. Open the team's page on Liquipedia yourself (this script makes NO network
   requests).
2. In your browser, inspect the page, select the <body> element, and copy its
   inner HTML.
3. Paste it into a local file (e.g. `team_page.html`) and pass that path
   here.

Extracts the team name and the active player roster, then appends the result to
a JSON file. The JSON file is an array of team records so that multiple teams
accumulate across runs:

    [
      {"team": "Buff Enjoyers", "players": ["cosmetical", "Hoot", ...]},
      {"team": "Cloud9", "players": ["...", "..."]}
    ]

If a team with the same name already exists, its record is replaced in place
(rather than duplicated) so re-processing a team keeps its roster current.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

# The JSON output file lives in the seed_data directory (repo root / seed_data).
OUTPUT_FILE = (
    Path(__file__).resolve().parent.parent / "seed_data" / "liquipedia_teams.json"
)


def _load_html(path: str) -> str:
    """Read HTML from a local file path."""
    file_path = Path(path)
    if not file_path.is_file():
        raise SystemExit(f"File not found: {path}")
    return file_path.read_text(encoding="utf-8")


def parse_team(html: str) -> dict[str, Any]:
    """Extract the team name and active roster from a team page's HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # The cleanest team-name source. (The page's infobox uses
    # `fo-nttax-infobox` / `infobox-header`; there is no `info_box` class.)
    title_span = soup.select_one("span.mw-page-title-main")
    if title_span is None:
        raise SystemExit("Could not find the team name (span.mw-page-title-main).")
    team_name = title_span.get_text(strip=True)
    if not team_name:
        raise SystemExit("Could not find the team name (span.mw-page-title-main).")

    # Find the "Active" heading under Player Roster. The Organization section
    # has its own Active heading (id="Active_2"), so match exactly.
    active_heading = soup.find("h3", id="Active")
    if active_heading is None:
        raise SystemExit("Could not find the Active player roster heading.")
    container = active_heading.find_next(class_="table2__container")
    if container is None:
        raise SystemExit("Could not find the active roster table (table2__container).")

    players: list[str] = []
    for row in container.select("tr.table2__row--body"):
        first_cell = row.find("td")
        if first_cell is None:
            continue
        link = first_cell.find("a")
        # The player's ID (used as the name) lives in the first cell, usually
        # as a link; fall back to the cell's text if no link is present.
        name = (
            link.get_text(strip=True)
            if link is not None
            else first_cell.get_text(strip=True)
        )
        if name:
            players.append(name)

    return {"team": team_name, "players": players}


def _load_existing() -> list[dict[str, Any]]:
    if not OUTPUT_FILE.is_file():
        return []
    try:
        data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError, OSError:
        return []
    if not isinstance(data, list):
        return []
    return data


def append_team(record: dict[str, Any]) -> None:
    """Append a team record to the JSON file, replacing a same-named team."""
    records = _load_existing()
    team_name = str(record["team"])
    records = [r for r in records if str(r.get("team")) != team_name]
    records.append(record)
    OUTPUT_FILE.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html_file", help="Path to a saved Liquipedia HTML file.")
    args = parser.parse_args(argv)

    html = _load_html(args.html_file)
    record = parse_team(html)
    append_team(record)

    print(f"Parsed {len(record['players'])} players for {record['team']}.")
    print(f"Wrote {OUTPUT_FILE}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
