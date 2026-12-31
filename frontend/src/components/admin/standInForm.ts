import type { StandIn } from '../../types'
import { steamAccountFields } from './steamAccount'
import { fromInputTime, toInputTime } from './time'
import type { UnknownAccounts } from './types'

/** As `playerId`: someone who has to be added first. */
export const NEW_PLAYER = 'new'

/** A stand-in entry as its form has it: `''` is nobody, or no time. */
export type StandInForm = {
  teamId: string
  absentId: string
  playerId: string
  /** For `NEW_PLAYER`. */
  newName: string
  /** A Steam account to link to the stand-in, as typed. */
  account: string
  /** Picked from the unknown accounts, so only right for their team and dates. */
  accountPicked: boolean
  startsAt: string
  endsAt: string
}

export const EMPTY_FORM: StandInForm = {
  teamId: '',
  absentId: '',
  playerId: '',
  newName: '',
  account: '',
  accountPicked: false,
  startsAt: '',
  endsAt: '',
}

export function formOf(entry: StandIn): StandInForm {
  return {
    teamId: String(entry.team.id),
    absentId: String(entry.absent?.id ?? ''),
    playerId: String(entry.player?.id ?? ''),
    newName: '',
    account: '',
    accountPicked: false,
    startsAt: toInputTime(entry.starts_at),
    endsAt: entry.ends_at === null ? '' : toInputTime(entry.ends_at),
  }
}

export function isComplete(form: StandInForm): boolean {
  return (
    form.teamId !== '' &&
    form.startsAt !== '' &&
    (form.absentId !== '' || form.playerId !== '') &&
    (form.playerId !== NEW_PLAYER || form.newName.trim() !== '')
  )
}

/** What to send, without the team, which can't change afterwards. */
export function toPayload(form: StandInForm, rows: UnknownAccounts[]) {
  const account = accountOf(form, rows).trim()
  const isNew = form.playerId === NEW_PLAYER
  return {
    absent_id: form.absentId === '' ? null : Number(form.absentId),
    player_id: form.playerId === '' || isNew ? null : Number(form.playerId),
    ...(isNew && { new_player_name: form.newName.trim() }),
    ...(form.playerId !== '' &&
      account !== '' &&
      steamAccountFields(account)),
    starts_at: fromInputTime(form.startsAt),
    ends_at: form.endsAt === '' ? null : fromInputTime(form.endsAt),
  }
}

/** What to send for an entry that exists. */
export function toChanges(form: StandInForm, entry: StandIn, rows: UnknownAccounts[]) {
  const { starts_at, ends_at, ...rest } = toPayload(form, rows)
  const saved = formOf(entry)
  // The form has no seconds, so sending a time that wasn't edited would change it.
  return {
    ...rest,
    ...(form.startsAt !== saved.startsAt && { starts_at }),
    ...(form.endsAt !== saved.endsAt && { ends_at }),
  }
}

type Period = { teamId: number; from: number; until: number }

function covered({ teamId, from, until }: Period, rows: UnknownAccounts[]) {
  return rows.filter((row) => {
    const start = Date.parse(row.starts_at)
    return row.team_id === teamId && from <= start && start < until
  })
}

/** Unknown accounts that played for the team in this period, and how many matches. */
export function accountsFor(
  form: StandInForm,
  rows: UnknownAccounts[],
): { accountId: number; matches: number }[] {
  if (form.teamId === '' || form.startsAt === '') {
    return []
  }
  const period = {
    teamId: Number(form.teamId),
    from: Date.parse(form.startsAt),
    until: form.endsAt === '' ? Infinity : Date.parse(form.endsAt),
  }
  const matches = new Map<number, number>()
  for (const { account_id, match_ids } of covered(period, rows).flatMap(
    (row) => row.unknown,
  )) {
    matches.set(account_id, (matches.get(account_id) ?? 0) + match_ids.length)
  }
  return [...matches].map(([accountId, count]) => ({ accountId, matches: count }))
}

/** The account to link. One picked for another team or other dates doesn't count. */
export function accountOf(form: StandInForm, rows: UnknownAccounts[]): string {
  const applies =
    !form.accountPicked ||
    accountsFor(form, rows).some(({ accountId }) => String(accountId) === form.account)
  return applies ? form.account : ''
}

/** Whether the stand-in got no stats while someone unknown played for the team. */
export function lacksAccount(entry: StandIn, rows: UnknownAccounts[]): boolean {
  const { player } = entry
  const period = {
    teamId: entry.team.id,
    from: Date.parse(entry.starts_at),
    until: entry.ends_at === null ? Infinity : Date.parse(entry.ends_at),
  }
  return (
    player !== null && covered(period, rows).some((row) => !row.played.includes(player.id))
  )
}
