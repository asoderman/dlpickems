export type PlayerSummary = {
  id: number
  name: string
}

export type TeamSummary = {
  id: number
  name: string
  /** Null without a logo. */
  logo_url: string | null
}

export type Player = {
  id: number
  name: string
  team_id: number | null
  account_id: number | null
}

export type PlayerPatch = {
  name?: string
  team_id?: number | null
  /** When they joined the team; defaults to now. */
  team_since?: string
  account_id?: number | null
  steam_profile_url?: string
}

export type PlayerAccounts = {
  /** The primary account comes first. */
  account_ids: number[]
}

export type TeamDetails = {
  region: Region | null
  deadfrag_url: string | null
}

export type TeamDetailsRow = TeamDetails & { team_id: number }

export type TeamWithRegion = TeamSummary & { region: Region | null }

export type TeamPatch = {
  name: string
}

export type StatEffect = {
  stat: string
  multiplier: number
  add_points: number
}

export type Item = {
  id: number
  name: string
  description: string
  /** In-game icon key, e.g. `weapon/glass_cannon` (see itemIcons.ts). */
  icon: string | null
  /** In souls: 800, 1600, 3200 or 6400, as in the game's shop. */
  price: number
  effects: StatEffect[]
}

export type ItemCreate = {
  name: string
  description?: string
  icon?: string | null
  price?: number
  effects?: StatEffect[]
}

export type StatKey =
  | 'kills'
  | 'deaths'
  | 'assists'
  | 'damage'
  | 'healing'
  | 'net_worth'

export type ScoringScheme = {
  id: number
  name: string
  points: Record<StatKey, number>
  is_default: boolean
}

export type ScoringSchemeCreate = {
  name: string
  points?: Partial<Record<StatKey, number>>
  is_default?: boolean
}

export type TestPlayer = {
  player_id: number
  item_ids: number[]
}

export type TestScoreRequest = {
  scheme_id?: number | null
  tournament_id?: number | null
  match_ids?: number[]
  players: TestPlayer[]
}

export type TestPlayerScore = {
  player_id: number
  player_name: string
  items: string[]
  stats: Record<string, number>
  points: Record<string, number>
  total: number
}

export type TestScoreResult = {
  scheme_name: string
  total: number
  players: TestPlayerScore[]
}

/** How a player did in one match. */
export type RecentMatch = {
  match_id: number
  date_played: string
  hero_id: number | null
  hero: string | null
  kills: number
  deaths: number
  assists: number
}

/** One match in a player's history, from their side. */
export type PlayerMatch = RecentMatch & {
  player_damage: number
  healing: number
  net_worth: number
  /** Null when it is unknown which side they played on. */
  team: TeamSummary | null
  opponent: TeamSummary | null
  won: boolean | null
  tournament_name: string | null
}

/** Someone who can be drafted. */
type Draftable = {
  /** Null for a random qualifying player whose team is not known yet. */
  id: number | null
  name: string
  team_id: number | null
  /** Set for random qualifying players, also once it is known who they are. */
  qualifier_region: Region | null
  /** Null for players that were not added through the draft. */
  price: number | null
  items: Item[]
}

/** A player on a user's team, with what they were drafted with. */
export type DraftedPlayer = Draftable & {
  /** Their place on the team; what to name when selling them. */
  slot_id: number
}

/** A player on offer. */
export type DraftPlayer = Draftable & {
  /** Their position in the offer; what to name when drafting them. */
  choice: number
  /** Includes the items. */
  price: number
  /** What the price is made up of; `item_id` is set for the items' prices. */
  price_parts: { label: string; item_id: number | null; price: number }[]
  /** Up to three, newest first. */
  recent_matches: RecentMatch[]
}

export type Draft = {
  /** Null when the draft isn't open, or they missed it. */
  team: UserTeam | null
  souls: number
  /** Filled at random, so it can't be changed any more. */
  autofilled: boolean
  offer_id: number
  /** Empty when the team is full. */
  offer: DraftPlayer[]
  /** They can't afford anyone; the empty places can be filled at random. */
  can_fill: boolean
}

/** A week to try the demo with; `starts_on` names it in requests. */
export type DemoWeek = { starts_on: string; name: string }

export type DraftInfo = {
  week: {
    name: string
    /** When the first region starts to play. */
    starts_at: string
    /** When teams can no longer be changed. */
    locks_at: string
    /** Waiting until every region's teams are known. */
    status: 'waiting' | 'open' | 'locked'
  } | null
  budget: number
  lock_minutes: number
  reroll_cost: number
  price_per_game: number
  twitch_channel: string
  demo_weeks: DemoWeek[]
}

export type DraftSettings = {
  budget: number
  lock_minutes: number
  twitch_channel: string
}

export type Team = {
  id: number
  name: string
  /** Null without a logo. */
  logo_url: string | null
  players: PlayerSummary[]
}

export type SignedInUser = {
  id: number
  /** Their Steam name; null if Steam did not give one. */
  display_name: string | null
  is_admin: boolean
}

/** An account as admins see it. */
export type UserSummary = {
  id: number
  steam_id: string
  /** Null until Steam has given their name. */
  display_name: string | null
  role: 'admin' | 'standard'
}

export type UserTeam = {
  id: number
  name: string
  user_id: number
  /** In the order they were drafted. */
  players: DraftedPlayer[]
  owner_name: string | null
  week_name: string | null
  /** Others can't see the players until the week locks. */
  hidden: boolean
  /** Null until the week is scored. */
  score: number | null
  breakdown: (Omit<TestPlayerScore, 'player_id'> & {
    slot_id: number
    player_id: number | null
  })[]
}

export type PlayerMatchStats = {
  id: number
  player_id: number
  player_name: string
  kills: number
  deaths: number
  assists: number
  player_damage: number
  healing: number
  net_worth: number
}

/** One account in a match, with its hero so an admin can recognise it. */
export type MatchParticipant = {
  account_id: number
  side: number
  hero_id: number | null
  hero: string | null
  player_id: number | null
  player_name: string | null
  /** Picked for this match only, rather than through a linked account. */
  manual: boolean
  kills: number
  deaths: number
  assists: number
  player_damage: number
  healing: number
  net_worth: number
}

export type ParticipantAssign = {
  player_id: number | null
  link?: boolean
}

export type Match = {
  id: number
  valve_match_id: number | null
  date_played: string
  team1_id: number
  team2_id: number
  team1_name: string
  team2_name: string
  team1_logo_url: string | null
  team2_logo_url: string | null
  tournament_id: number | null
  tournament_name: string | null
  /** As in MatchSummary. */
  winner: 1 | 2 | null
  duration_s: number | null
  player_stats: PlayerMatchStats[]
  participants: MatchParticipant[]
}

export type MatchSummary = {
  id: number
  valve_match_id: number | null
  date_played: string
  team1_id: number
  team2_id: number
  team1_name: string
  team2_name: string
  team1_logo_url: string | null
  team2_logo_url: string | null
  tournament_id: number | null
  tournament_name: string | null
  /** Which of team1 and team2 won. Both are null when the result is unknown. */
  winner: 1 | 2 | null
  duration_s: number | null
  /** Accounts without a player; above zero, the stats are incomplete. */
  unmatched_accounts: number
}

export type MatchImport = {
  match_id: number
  refresh?: boolean
}

export type Region = 'NA' | 'EU' | 'APAC'

export type TournamentCreate = {
  name: string
  region?: Region | null
  starts_at?: string | null
}

export type TournamentPatch = {
  name?: string
  region?: Region | null
  /** Moves the end too, keeping the length. */
  starts_at?: string
  add_team_ids?: number[]
  remove_team_ids?: number[]
}

export type TournamentSummary = {
  id: number
  name: string
  region: Region | null
  /** Set once the tournament has a start time; its matches are reviewed there. */
  event_id: number | null
  starts_at: string | null
  ends_at: string | null
  /** The teams taking part. */
  team_ids: number[]
}

export type Tournament = {
  id: number
  name: string
  region: Region | null
  matches: MatchSummary[]
}

export type LeaderboardRow = {
  rank: number
  user_id: number
  user_name: string | null
  /** Null when adding up several weeks. */
  user_team_id: number | null
  points: number
}

export type Leaderboard = {
  /** Scored weeks, newest first. */
  weeks: { id: number; name: string }[]
  /** How many are ranked; `rows` has only the best. */
  total: number
  rows: LeaderboardRow[]
  mine: LeaderboardRow | null
}

/** A week people drafted for, as admins see it. */
/** What a user drafted for a week, for admins to correct. */
export type AdminDraft = {
  id: number
  user_id: number
  user_name: string | null
  souls: number
  autofilled: boolean
  players: DraftedPlayer[]
  /** Null until the week is scored. */
  score: number | null
}

export type WeekSummary = {
  /** Null when nobody has started a draft. */
  id: number | null
  /** Names the week when scoring it. */
  starts_on: string
  name: string
  status: 'waiting' | 'open' | 'locked'
  ends_at: string
  budget: number
  teams: number
  matches: number
  /** The regions whose matches are not all imported. */
  missing: Region[]
  scored_at: string | null
  /** Scoring it again could change the scores. */
  outdated: boolean
  /** Done, so the next draft can open. */
  closed: boolean
}

/** Averages over every match, for judging prices and items. */
export type Balance = {
  games: number
  average_stats: Record<StatKey, number>
  points: Record<StatKey, number>
  players: PlayerValue[]
}

export type PlayerValue = {
  id: number
  name: string
  team_id: number | null
  games: number
  points_per_game: number
  /** In the latest week with results. */
  last_games: number
  price: number
}

export type SyncStatus = {
  started_at: string | null
  ok: boolean
  message: string
}

export type EventSchedule = {
  region: Region
  start_time: string
  duration_minutes: number
  timezone: string
  next_date: string
  next_number: number
  active: boolean
  deadfrag_url: string | null
}

export type EventSummary = {
  id: number
  tournament_id: number
  name: string
  region: Region
  /** Null for tournaments outside the weekly Night Shifts. */
  series_number: number | null
  starts_at: string
  ends_at: string
  last_synced_at: string | null
  deadfrag_url: string | null
}

export type CandidateState =
  | 'ready'
  | 'check'
  | 'needs_linking'
  | 'imported'
  | 'removed'
  | 'rejected'

export type CandidateSide = {
  team_id: number | null
  team_name: string | null
  deadfrag_url: string | null
  known_players: number
  won: boolean
  participants: MatchParticipant[]
}

export type Candidate = {
  valve_match_id: number
  started_at: string
  duration_s: number
  state: CandidateState
  notes: string[]
  series: number
  sides: CandidateSide[]
}

export type EventDetail = EventSummary & {
  /** When there are any, only matches between these teams are offered. */
  team_names: string[]
  candidates: Candidate[]
}

export type Suggestion = {
  id: number
  kind: 'account' | 'roster'
  team_id: number | null
  team_name: string | null
  account_id: number | null
  steam_name: string | null
  games: number | null
  player_id: number | null
  player_name: string | null
  similarity: number | null
  to_team_id: number | null
  to_team_name: string | null
  effective_at: string | null
  reason: string | null
}
