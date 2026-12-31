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

/** Someone who is out, who plays instead, or both. */
export type StandIn = {
  id: number
  team: TeamSummary
  absent: PlayerSummary | null
  player: PlayerSummary | null
  starts_at: string
  /** Null is until further notice. */
  ends_at: string | null
  status: 'upcoming' | 'current' | 'past'
}

/** Who else played for a team, latest first. */
export type TeamHistory = {
  past_players: {
    player: PlayerSummary
    /** Null when it isn't known. */
    since: string | null
    until: string
  }[]
  stand_ins: StandIn[]
}

/** A time a player was on a team, or stood in for it. */
export type PlayerSpell = {
  team: TeamSummary
  since: string | null
  until: string | null
  stand_in: boolean
  /** Whom they replaced, if anyone. */
  replaced: PlayerSummary | null
}

export type TeamDetails = {
  region: Region | null
  deadfrag_url: string | null
}

export type TeamDetailsRow = TeamDetails & { team_id: number }

export type TeamWithRegion = TeamSummary & { region: Region | null }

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

export type StatKey =
  | 'kills'
  | 'deaths'
  | 'assists'
  | 'damage'
  | 'healing'
  | 'net_worth'
  | 'objective_damage'
  | 'jungle_damage'
  | 'denies'
  | 'melee_kills'
  | 'ability_kills'
  | 'healing_prevented'
  | 'barrier'
  | 'damage_mitigated'
  | 'gun_damage'
  | 'spirit_damage'
  | 'melee_damage'

export type ScoringScheme = {
  id: number
  name: string
  points: Record<StatKey, number>
  is_default: boolean
}

export type TestPlayerScore = {
  player_id: number
  player_name: string
  items: string[]
  /** How many matches the stats add up. */
  games: number
  stats: Record<string, number>
  points: Record<string, number>
  total: number
  /** The points without items. */
  base_total: number
  item_points: ItemPoints[]
  /** Who played some of the matches for them. */
  stand_ins: (PlayerSummary & { games: number })[]
}

/** What an item added to a player's points, or cost them. */
export type ItemPoints = {
  item_id: number
  name: string
  icon: string | null
  points: number
}

export type TestScoreResult = {
  scheme_name: string
  total: number
  players: TestPlayerScore[]
}

export type DemoScore = TestScoreResult & {
  /** Compared with `sample_size` simulated drafts; see `Standing`. */
  percentile: number | null
  sample_size: number
  /** What those drafts got, lowest first. */
  other_scores: number[]
}

/** Where a team ended up among everyone's teams of its week. */
export type Standing = {
  rank: number
  /** How many teams were scored, this one included. */
  drafts: number
  /** Share of the other teams it beat, 0 to 100. Null when it is the only one. */
  percentile: number | null
}

/** One of the user's scored weeks. */
export type UserResult = {
  user_team_id: number
  week_name: string
  points: number
  standing: Standing
  /** False while results can still come in. */
  final: boolean
}

/**
 * How a drafted player's points came about. Weeks scored before items were broken
 * down lack `base_total` and `item_points`, and those scored before games were
 * counted lack `games`. `stand_ins` is newer still.
 */
export type PlayerBreakdown = Pick<TestPlayerScore, 'stats' | 'points' | 'total'> &
  Partial<Pick<TestPlayerScore, 'base_total' | 'item_points' | 'games' | 'stand_ins'>>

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
  /** Who played it for them, among the matches a score is made of. */
  stand_in: PlayerSummary | null
}

/** The matches a player's score of one week is made of, newest first. */
export type PlayerWeek = { week_name: string; matches: PlayerMatch[] }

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

export type UserTeam = {
  id: number
  name: string
  user_id: number
  /** In the order they were drafted. */
  players: DraftedPlayer[]
  owner_name: string | null
  week_name: string | null
  /** Names the week in links to its matches. */
  week_starts_on: string | null
  /** Others can't see the players until the week locks. */
  hidden: boolean
  /** Null until the week is scored. */
  score: number | null
  standing: Standing | null
  /** What the week's other teams got, lowest first. */
  other_scores: number[]
  /** False while results can still come in. */
  final: boolean
  breakdown: (PlayerBreakdown & { slot_id: number })[]
}

/** What someone did in one match. */
export type MatchStats = {
  kills: number
  deaths: number
  assists: number
  player_damage: number
  healing: number
  net_worth: number
  objective_damage: number
  jungle_damage: number
  denies: number
  melee_kills: number
  ability_kills: number
  healing_prevented: number
  barrier: number
  damage_mitigated: number
  gun_damage: number
  spirit_damage: number
  melee_damage: number
}

export type PlayerMatchStats = MatchStats & {
  id: number
  player_id: number
  player_name: string
}

/** One account in a match, with its hero so an admin can recognise it. */
export type MatchParticipant = MatchStats & {
  account_id: number
  side: number
  hero_id: number | null
  hero: string | null
  player_id: number | null
  player_name: string | null
  /** Picked for this match only, rather than through a linked account. */
  manual: boolean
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

export type Region = 'NA' | 'EU' | 'APAC'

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
