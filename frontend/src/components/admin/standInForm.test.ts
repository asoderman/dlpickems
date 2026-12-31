import { expect, test } from 'vitest'
import type { StandIn } from '../../types'
import {
  accountOf,
  accountsFor,
  EMPTY_FORM,
  formOf,
  isComplete,
  lacksAccount,
  NEW_PLAYER,
  toChanges,
  toPayload,
} from './standInForm'
import { toInputTime } from './time'
import type { UnknownAccounts } from './types'

const START = '2026-12-16T21:00:00Z'
const END = '2026-12-17T02:00:00Z'
const FORM = {
  ...EMPTY_FORM,
  teamId: '4',
  absentId: '21',
  startsAt: toInputTime(START),
  endsAt: toInputTime(END),
}
const ROWS: UnknownAccounts[] = [
  {
    team_id: 4,
    starts_at: START,
    unknown: [{ account_id: 777, match_ids: [18, 19] }],
    played: [20],
  },
  // Another team, and when the period is over.
  { team_id: 5, starts_at: START, unknown: [{ account_id: 1, match_ids: [1] }], played: [] },
  { team_id: 4, starts_at: END, unknown: [{ account_id: 777, match_ids: [2] }], played: [] },
]

const entry = (id: number): StandIn => ({
  id: 1,
  team: { id: 4, name: 'Leviathan', logo_url: null },
  absent: { id: 21, name: 'Dimov' },
  player: { id, name: 'saintmxsm' },
  starts_at: START,
  ends_at: END,
  status: 'past',
})

test('a new player needs a name', () => {
  const form = { ...FORM, playerId: NEW_PLAYER }
  expect(isComplete(form)).toBe(false)
  expect(isComplete({ ...form, newName: 'saintmxsm' })).toBe(true)
  expect(toPayload({ ...form, newName: ' saintmxsm ', account: '777' }, ROWS)).toMatchObject({
    player_id: null,
    new_player_name: 'saintmxsm',
    account_id: 777,
  })
})

test('an account is only sent with a stand-in', () => {
  expect(toPayload({ ...FORM, account: '777' }, ROWS)).not.toHaveProperty('account_id')
  const existing = toPayload({ ...FORM, playerId: '61', account: '777' }, ROWS)
  expect(existing).toMatchObject({ player_id: 61, account_id: 777 })
  expect(existing).not.toHaveProperty('new_player_name')
})

test('offers the accounts of the team and period', () => {
  expect(accountsFor(FORM, ROWS)).toEqual([{ accountId: 777, matches: 2 }])
  expect(accountsFor({ ...FORM, endsAt: '' }, ROWS)).toEqual([
    { accountId: 777, matches: 3 },
  ])
  expect(accountsFor(EMPTY_FORM, ROWS)).toEqual([])
})

test('a stand-in without stats lacks an account', () => {
  expect(lacksAccount(entry(61), ROWS)).toBe(true)
  expect(lacksAccount(entry(20), ROWS)).toBe(false)
  expect(lacksAccount({ ...entry(61), player: null }, ROWS)).toBe(false)
})

test('a picked account only counts for its team and dates', () => {
  const picked = { ...FORM, playerId: '61', account: '777', accountPicked: true }
  expect(accountOf(picked, ROWS)).toBe('777')
  expect(accountOf({ ...picked, teamId: '5' }, ROWS)).toBe('')
  expect(toPayload({ ...picked, teamId: '5' }, ROWS)).not.toHaveProperty('account_id')
  // Typed, so meant for the player.
  expect(accountOf({ ...picked, teamId: '5', accountPicked: false }, ROWS)).toBe('777')
})

test('times that were not edited are not sent', () => {
  const saved = { ...entry(61), ends_at: '2026-12-16T21:00:20Z' }
  const form = { ...formOf(saved), account: '777' }
  const changes = toChanges(form, saved, ROWS)
  expect(changes).toMatchObject({ player_id: 61, account_id: 777 })
  expect(changes).not.toHaveProperty('starts_at')
  expect(changes).not.toHaveProperty('ends_at')
  expect(toChanges({ ...form, endsAt: '' }, saved, ROWS)).toMatchObject({ ends_at: null })
})
