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
- **StandIn** (`tracking.py`) — a Player who is missing for a while, and who plays for
  the Team instead. Whoever drafted the missing Player gets the stand-in's stats for
  the matches they missed.
- **TeamDetails** (`tracking.py`) — a Team's region and Deadfrag link.
- **TeamLogo** (`team.py`) — a Team's uploaded logo, image included.
- **EventSchedule** / **TournamentEvent** (`tracking.py`) — a region's weekly slot,
  and the time window of one Tournament.
- **MatchCandidate** (`tracking.py`) — a private lobby found by the sync. Most are
  scrims; it becomes a Match only when an admin approves it.
- **ReviewItem** (`tracking.py`) — a suggested account link or roster change.
- **SyncRun** (`tracking.py`) — the outcome of one search for matches.
- **User** (`user.py`) — someone who signed in, identified by their Steam id. Users
  have a display name (their Steam name) and a role (admin or standard).
- **UserSession** (`session.py`) — a signed-in browser.
- **Week** (`week.py`) — a week people drafted for. Which Night Shifts belong to it
  follows from their dates.
- **DraftSettings** (`week.py`) — the budget, lock and Twitch channel admins set.
- **UserTeam** (`user_team.py`) — the Players a User drafted for one Week, the souls
  they have left and the players on offer. This has nothing to do with a real
  Team, and a Player can be on any number of them.
- **UserTeamPlayer** (`user_team.py`) — a drafted Player on a UserTeam, with the
  `price` they cost and the `items` they came with, so each team can have the same
  Player with different items. While a region's last team is unknown, it can stand
  for a "random qualifying player" instead.
- **ScoringScheme** (`scoring.py`) — an admin-defined set of point values per
  Stat (per unit, or per 1k for those in `HEAVY_STATS`, such as damage). Most stats
  are worth nothing here and only count through items. One scheme is marked default.
- **ItemSet** (`scoring.py`) — a named list of Items. New offers use the active one;
  players keep the Items they were drafted with.
- **Item** / **ItemEffect** (`scoring.py`) — a scorable modifier with
  admin-tunable :class:`ItemEffect` rows (a Stat plus a multiplier and/or
  additive per-unit points, which may be negative, e.g. a per-death penalty).
- **UserScore** (`scoring.py`) — what a UserTeam scored in its Week: the total and
  a `breakdown` JSON snapshot per player. Scoring the week again replaces it.
  Admin *test* scores are never stored.

## How it fits together

- **Real world:** Teams play Matches; Players belong to Teams; each Player who
  participates in a Match gets a PlayerMatchStats record. Matches belong to a
  Tournament.
- **Fantasy:** Users draft one UserTeam per Week from the Players whose Teams play
  in it. Once its Matches are in, scoring the Week gives every UserTeam a UserScore.

## Rules enforced at the data level

- Team names are unique; a User has at most one fantasy team per week; a match's in-game id can't be recorded twice; tournament names are
  unique.
- A team can't play itself — a Match always has two distinct Teams.
- A Match belongs to at most one Tournament; deleting a Tournament leaves its
  Matches intact (they are unassigned, not deleted).
- Times are in UTC, also when SQLite, which stores no time zone, gives them back
  (`UtcDateTime`).
- Deleting a User removes their fantasy teams. Deleting a Team leaves its
  Players teamless, but is blocked if the Team has match history. Deleting a
  Player removes them from every fantasy lineup and match-record they're in.
