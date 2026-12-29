import type { LeaderboardRow } from './types'

/**
 * Made-up standings, so the leaderboard's look can be built before scoring is.
 * TODO: replace with an API call, and delete this file.
 */
export const SAMPLE_LEADERBOARDS: { name: string; rows: LeaderboardRow[] }[] = [
  {
    name: 'Night Shift A',
    rows: [
      { id: 1, team_name: 'Sample Team 1', username: 'user_1', points: 412.5 },
      { id: 2, team_name: 'Sample Team 2', username: 'user_2', points: 398.25 },
      { id: 3, team_name: 'Sample Team 3', username: 'user_3', points: 371 },
      { id: 4, team_name: 'Sample Team 4', username: 'user_4', points: 340.75 },
      { id: 5, team_name: 'Sample Team 5', username: 'user_5', points: 340.75 },
      { id: 6, team_name: 'Sample Team 6', username: 'user_6', points: 287.5 },
    ],
  },
  {
    name: 'Night Shift B',
    rows: [
      { id: 4, team_name: 'Sample Team 4', username: 'user_4', points: 455 },
      { id: 2, team_name: 'Sample Team 2', username: 'user_2', points: 401.5 },
      { id: 1, team_name: 'Sample Team 1', username: 'user_1', points: 322.25 },
      { id: 6, team_name: 'Sample Team 6', username: 'user_6', points: 305 },
      { id: 3, team_name: 'Sample Team 3', username: 'user_3', points: 264.5 },
      { id: 5, team_name: 'Sample Team 5', username: 'user_5', points: -12.25 },
    ],
  },
]
