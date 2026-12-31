/** What only the admin page sends and receives. The rest is in `src/types.ts`. */

import type {
  DraftedPlayer,
  Item,
  MatchParticipant,
  MatchSummary,
  PlayerSummary,
  Region,
  StatEffect,
  StatKey,
  TeamSummary,
} from '../../types'

export type PlayerPatch = {
  name?: string
  team_id?: number | null
  /** When they joined the team; defaults to now. */
  team_since?: string
  account_id?: number | null
  steam_profile_url?: string
}

/** Players who missed an event their team played, without an entry saying so. */
export type Absence = {
  tournament_id: number
  tournament_name: string
  starts_at: string
  ends_at: string
  team: TeamSummary
  missing: PlayerSummary[]
  /** Played for the team without being on it. */
  extra: PlayerSummary[]
  unknown: { account_id: number; match_ids: number[] }[]
}

/** Accounts without a player that played for a team in one event. */
export type UnknownAccounts = {
  team_id: number
  /** When the event started, which is what an entry has to cover. */
  starts_at: string
  unknown: { account_id: number; match_ids: number[] }[]
  /** The players who are known to have played for the team there. */
  played: number[]
}

export type RosterMove = {
  id: number
  player: PlayerSummary
  /** Null for no team. */
  from_team: TeamSummary | null
  to_team: TeamSummary | null
  from_deleted_team: boolean
  effective_at: string
  /** Only a player's latest move, unless its old team was deleted. */
  can_undo: boolean
}

export type PlayerAccounts = {
  /** The primary account comes first. */
  account_ids: number[]
}

export type ItemCreate = {
  name: string
  description?: string
  icon?: string | null
  price?: number
  effects?: StatEffect[]
  item_set_id?: number
}

/** A set of items. The draft offers items from the active one. */
export type ItemSet = {
  id: number
  name: string
  is_active: boolean
  /** How many items it has. */
  size: number
}

/** An exported set; see `ItemSetFile` in the backend. */
export type ItemSetFile = {
  format: 'dl-fantasy-items'
  version: 1
  name: string
  items: Omit<Item, 'id'>[]
}

export type MatchReimport = {
  updated: number
  /** Valve ids of matches that could not be fetched, which are unchanged. */
  failed: number[]
}

export type DraftSettings = {
  budget: number
  lock_minutes: number
  twitch_channel: string
}

/** An account as admins see it. */
export type UserSummary = {
  id: number
  steam_id: string
  /** Null until Steam has given their name. */
  display_name: string | null
  role: 'admin' | 'standard'
}

export type ParticipantAssign = {
  player_id: number | null
  link?: boolean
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
  /** The Night Shift a week earlier, when it was not added. */
  missing_before: { number: number; name: string; starts_at: string } | null
}

export type Tournament = {
  id: number
  name: string
  region: Region | null
  matches: MatchSummary[]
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
