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
  grouped under. It only has a name and an optional region (NA, EU, APAC; "no
  region" is stored as NULL).
- **PlayerMatchStats** (`player_match_stats.py`) — a per-player, per-match
  record. When a match is entered, each Player who participated gets one of
  these. It doubles as the snapshot of who played in that match (useful because
  players move teams), and will later hold how each player performed. A Player
  gets at most one of these per match.
- **PlayerAccount** (`tracking.py`) — a Steam account a Player uses. A Player can
  have several, and stats from any of them count.
- **MatchParticipant** (`tracking.py`) — one of the accounts in an imported match,
  with its hero and stats, whether or not we know the Player. PlayerMatchStats is
  derived from these.
- **RosterChange** (`tracking.py`) — a dated move between Teams, so matches from
  before a move keep their original Teams.
- **TeamDetails** (`tracking.py`) — a Team's region and Deadfrag link.
- **TeamLogo** (`team.py`) — a Team's uploaded logo, image included.
- **EventSchedule** / **TournamentEvent** (`tracking.py`) — a region's weekly slot,
  and the time window of one Tournament.
- **MatchCandidate** (`tracking.py`) — a private lobby found by the sync. Most are
  scrims; it becomes a Match only when an admin approves it.
- **ReviewItem** (`tracking.py`) — a suggested account link or roster change.
- **SyncRun** (`tracking.py`) — the outcome of one search for matches.
- **User** (`user.py`) — someone using the website. Users have a username and a
  role (admin or standard).
- **UserTeam** (`user_team.py`) — a user's fantasy/draft lineup: a collection
  of Players the user picks. This has nothing to do with a real Team — it's
  just the user's own selection, and a Player can be picked into several of
  them.
- **UserTeamPlayer** (`user_team.py`) — the association object backing a
  Player on a UserTeam. It records the `price` they were drafted at (null if
  added another way) and owns the player's per-draft `items` (modifiers), so
  a drafted player keeps whatever items they were offered and each team can
  give the same Player a different loadout.
- **ScoringScheme** (`scoring.py`) — an admin-defined set of point values per
  Stat (kills/deaths/assists per unit; damage/healing/net worth per 1k). One
  scheme is marked default.
- **Item** / **ItemEffect** (`scoring.py`) — a scorable modifier with
  admin-tunable :class:`ItemEffect` rows (a Stat plus a multiplier and/or
  additive per-unit points, which may be negative, e.g. a per-death penalty).
- **UserScore** (`scoring.py`) — a UserTeam's computed total plus an immutable
  `breakdown` JSON snapshot for a (tournament, scoring scheme), produced by the
  scoring engine. Admin *test* scores are never stored.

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
