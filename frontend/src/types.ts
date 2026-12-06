export type PlayerSummary = {
  id: number
  name: string
}

export type TeamSummary = {
  id: number
  name: string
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
  account_id?: number | null
  steam_profile_url?: string
}

export type TeamPatch = {
  name: string
}

export type DraftPlayer = {
  id: number
  name: string
  team_id: number | null
  price: number
  modifiers: number[]
}

export type DraftOffer = {
  id: number
  players: DraftPlayer[]
  modifiers: number[]
}

export type DraftAccept = {
  offer_id: number
  player_id: number
}

export type Team = {
  id: number
  name: string
  players: PlayerSummary[]
}

export type UserTeam = {
  id: number
  name: string
  user_id: number
  players: PlayerSummary[]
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
}

export type Match = {
  id: number
  valve_match_id: number | null
  date_played: string
  team1_id: number
  team2_id: number
  team1_name: string
  team2_name: string
  tournament_id: number | null
  player_stats: PlayerMatchStats[]
}

export type MatchSummary = {
  id: number
  valve_match_id: number | null
  date_played: string
  team1_name: string
  team2_name: string
  tournament_id: number | null
}

export type MatchImport = {
  match_id: number
  refresh?: boolean
}

export type Region = 'NA' | 'EU' | 'OCE'

export type TournamentCreate = {
  name: string
  region?: Region | null
}

export type TournamentPatch = {
  name?: string
  region?: Region | null
}

export type TournamentSummary = {
  id: number
  name: string
  region: Region | null
}

export type Tournament = {
  id: number
  name: string
  region: Region | null
  matches: MatchSummary[]
}
