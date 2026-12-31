import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { send } from '../api'
import { Countdown } from '../components/Countdown'
import { DraftBoard, DraftHeader, type DraftActions } from '../components/DraftBoard'
import { DraftedPlayers } from '../components/DraftedPlayers'
import { RulesButton } from '../components/Rules'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { TwitchEmbed } from '../components/TwitchEmbed'
import { MAX_TEAM_SIZE } from '../constants'
import { useFetch, useListFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import { useTeamsById } from '../hooks/useTeamsById'
import type { Draft, DraftInfo, ScoringScheme, UserResult } from '../types'

/** The signed-in user's draft for the coming week. */
export function DraftPage() {
  const { user, loading, error } = useSession()
  const info = useListFetch<DraftInfo>('/draft/info')
  // Only for tooltips and the rules, which do without if this fails.
  const schemes = useListFetch<ScoringScheme[]>('/scoring-schemes')
  const scheme = schemes.data?.find((row) => row.is_default) ?? null

  const problem = error ?? info.error
  if (problem !== null || loading || info.data === null) {
    return (
      <SitePage error={problem} loading>
        {null}
      </SitePage>
    )
  }
  if (user === null) {
    return (
      <SitePage>
        <DraftHeader />
        <SignInPrompt>Sign in to draft your own team.</SignInPrompt>
      </SitePage>
    )
  }
  return <UserDraft info={info.data} scheme={scheme} reloadInfo={info.reload} />
}

type UserDraftProps = {
  info: DraftInfo
  scheme: ScoringScheme | null
  reloadInfo: () => Promise<void>
}

function post(action: string, body?: unknown): Promise<Draft> {
  return send<Draft>('POST', `/draft/${action}`, body)
}

function UserDraft({ info, scheme, reloadInfo }: UserDraftProps) {
  const saved = useListFetch<Draft>('/draft')
  // The latest answer to a change; reloading replaces it.
  const [changed, setChanged] = useState<Draft | null>(null)
  const [refused, setRefused] = useState<string | null>(null)
  const teams = useTeamsById()
  // Only for a link, which is left out if this fails.
  const results = useFetch<UserResult[]>('/user-teams/mine')
  const draft = changed ?? saved.data
  const reloadDraft = saved.reload

  const reload = useCallback(async () => {
    await Promise.all([reloadInfo(), reloadDraft()])
    setChanged(null)
  }, [reloadInfo, reloadDraft])

  const error = saved.error ?? teams.error
  if (error !== null || draft === null || teams.data === null) {
    return (
      <SitePage error={error} loading>
        {null}
      </SitePage>
    )
  }

  const teamsById = teams.data
  const { week } = info
  const offer_id = draft.offer_id
  const actions: DraftActions = {
    pick: (choice) => post('accept', { offer_id, choice }),
    reroll: () => post('reroll', { offer_id }),
    sell: (slot_id) => post('sell', { slot_id }),
    fill: () => post('fill'),
  }
  const onChange = (next: Draft) => {
    setRefused(null)
    setChanged(next)
  }
  const onError = (message: string) => {
    setRefused(message)
    // It may be locked by now, or changed in another tab.
    void reload()
  }

  const latest = results.data?.[0]
  // Until the next draft opens, the team shown here has its own link.
  const lastResult = latest !== undefined &&
    latest.user_team_id !== draft.team?.id && (
      <Link to={`/user-teams/${latest.user_team_id}`} className="last-result">
        Your last result
      </Link>
    )

  const players = draft.team?.players ?? []
  const full = draft.autofilled || players.length >= MAX_TEAM_SIZE
  if (week?.status === 'open' && draft.team !== null && !full) {
    return (
      <main className="page--full-bleed">
        <DraftBoard
          draft={draft}
          info={info}
          actions={actions}
          onChange={onChange}
          onError={onError}
          teams={teamsById}
          scheme={scheme}
          error={refused}
          aside={
            <>
              <Countdown week={week} onLocked={() => void reload()} scale={0.8} />
              <RulesButton info={info} scheme={scheme} />
              {lastResult}
            </>
          }
        />
      </main>
    )
  }

  return (
    <SitePage>
      <DraftHeader />
      <div className="draft-done">
        <TwitchEmbed channel={info.twitch_channel} />
        <div className="draft-done__side">
          <DraftStatus info={info} full={full} drafted={players.length > 0} />
          {refused !== null && (
            <p className="error" role="alert">
              {refused}
            </p>
          )}
          {draft.team !== null && players.length > 0 && (
            <>
              <DraftedPlayers
                name={draft.team.name}
                players={players}
                playerTeam={(player) =>
                  player.team_id === null ? undefined : teamsById.get(player.team_id)
                }
                scheme={scheme}
              />
              <Link to={`/user-teams/${draft.team.id}`}>Team details and points</Link>
            </>
          )}
          {week !== null && <Countdown week={week} onLocked={() => void reload()} />}
          <RulesButton info={info} scheme={scheme} />
          {lastResult}
        </div>
      </div>
    </SitePage>
  )
}

type DraftStatusProps = { info: DraftInfo; full: boolean; drafted: boolean }

/** Where the user stands when there is nothing to pick. */
function DraftStatus({ info, full, drafted }: DraftStatusProps) {
  if (info.week === null) {
    return <p>No Night Shift is planned yet. Check back soon.</p>
  }
  if (info.week.status === 'waiting') {
    return (
      <p>
        The draft for the {info.week.name.replace('Week', 'week')} opens once the teams
        are known.
      </p>
    )
  }
  if (info.week.status === 'locked' && !drafted) {
    return (
      <p>
        Teams are locked for this week. The next draft opens once its results are in.
      </p>
    )
  }
  return <h2 className="draft-done__title">{full ? 'Team complete' : 'Teams locked'}</h2>
}
