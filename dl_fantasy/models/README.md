# Models

The data layer of the application.

## What's here

- **Team** (`team.py`) — a real competitive team. Team names are unique.
- **Player** (`player.py`) — a real player. A player may belong to a Team or be
  teamless, and can move between teams over time.
- **Match** (`match.py`) — a record of a real match between two Teams: when it
  was played and the in-game match id from the Valve/Deadlock API. Some matches
  (test or synthetic ones) don't have a real id. A Match belongs to at most one
  Tournament.
- **Tournament** (`tournament.py`) — a competitive tournament that Matches are
  grouped under. It only has a name and an optional region (NA, EU, OCE; "no
  region" is stored as NULL).
- **PlayerMatchStats** (`player_match_stats.py`) — a per-player, per-match
  record. When a match is entered, each Player who participated gets one of
  these. It doubles as the snapshot of who played in that match (useful because
  players move teams), and will later hold how each player performed. A Player
  gets at most one of these per match.
- **User** (`user.py`) — someone using the website. Users have a username and a
  role (admin or standard).
- **UserTeam** (`user_team.py`) — a user's fantasy/draft lineup: a collection
  of Players the user picks. This has nothing to do with a real Team — it's
  just the user's own selection, and a Player can be picked into several of
  them.

## How it fits together

- **Real world:** Teams play Matches; Players belong to Teams; each Player who
  participates in a Match gets a PlayerMatchStats record. Matches belong to a
  Tournament.
- **Fantasy:** Users create UserTeams and draft Players into them — regardless
  of which real Team those Players are currently on.

## Rules enforced at the data level

- Team names are unique; a User can't have two fantasy teams with the same
  name; a match's in-game id can't be recorded twice; tournament names are
  unique.
- A team can't play itself — a Match always has two distinct Teams.
- A Match belongs to at most one Tournament; deleting a Tournament leaves its
  Matches intact (they are unassigned, not deleted).
- Deleting a User removes their fantasy teams. Deleting a Team leaves its
  Players teamless, but is blocked if the Team has match history. Deleting a
  Player removes them from every fantasy lineup and match-record they're in.
