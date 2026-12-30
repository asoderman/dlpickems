import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import screenshot from '../assets/draft-screenshot.webp'
import { apiFetch } from '../api'
import { Countdown } from '../components/Countdown'
import { DraftBoard, DraftHeader, type DraftActions } from '../components/DraftBoard'
import { DraftedPlayers } from '../components/DraftedPlayers'
import { Rules, RulesButton } from '../components/Rules'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { TwitchEmbed } from '../components/TwitchEmbed'
import { readError } from '../components/admin/error'
import { MAX_TEAM_SIZE } from '../constants'
import { useListFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import type { Draft, DraftInfo, ScoringScheme, TeamSummary } from '../types'

export function IndexPage() {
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
  return user === null ? (
    <Landing info={info.data} scheme={scheme} reload={info.reload} />
  ) : (
    <DraftPage info={info.data} scheme={scheme} reloadInfo={info.reload} />
  )
}

type LandingProps = {
  info: DraftInfo
  scheme: ScoringScheme | null
  reload: () => Promise<void>
}

/** What this site is, for visitors who aren't signed in. */
function Landing({ info, scheme, reload }: LandingProps) {
  return (
    <SitePage>
      <DraftHeader />
      <p className="landing__intro">
        Fantasy drafts for Deadlock Night Shift. Every week, spend your souls on a team
        of {MAX_TEAM_SIZE} pros, equip them with items, and climb the leaderboard with
        what they do in their real matches.
      </p>
      {info.week !== null && <Countdown week={info.week} onLocked={() => void reload()} />}
      <SignInPrompt>Sign in to draft your own team.</SignInPrompt>
      {info.demo_weeks.length > 0 && (
        <div className="landing__demo">
          <span>Or</span>
          <Link to="/demo" className="landing__demo-button">
            Try a demo draft
          </Link>
        </div>
      )}
      <img
        className="landing__screenshot"
        src={screenshot}
        alt="Drafting a team: three players to choose from, each with a price in souls and their items"
      />
      <h2>How it works</h2>
      <Rules info={info} scheme={scheme} />
    </SitePage>
  )
}

type DraftPageProps = {
  info: DraftInfo
  scheme: ScoringScheme | null
  reloadInfo: () => Promise<void>
}

async function post(action: string, body?: unknown): Promise<Draft> {
  const response = await apiFetch(`/draft/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(await readError(response))
  }
  return (await response.json()) as Draft
}

function DraftPage({ info, scheme, reloadInfo }: DraftPageProps) {
  const saved = useListFetch<Draft>('/draft')
  // The latest answer to a change; reloading replaces it.
  const [changed, setChanged] = useState<Draft | null>(null)
  const [refused, setRefused] = useState<string | null>(null)
  const teams = useListFetch<TeamSummary[]>('/teams')
  const teamNames = useMemo(
    () => new Map((teams.data ?? []).map((team) => [team.id, team.name])),
    [teams.data],
  )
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
          teamNames={teamNames}
          scheme={scheme}
          error={refused}
          aside={
            <>
              <Countdown week={week} onLocked={() => void reload()} scale={0.8} />
              <RulesButton info={info} scheme={scheme} />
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
                teamName={(player) =>
                  player.team_id === null ? undefined : teamNames.get(player.team_id)
                }
                scheme={scheme}
              />
              <Link to={`/user-teams/${draft.team.id}`}>Team details and points</Link>
            </>
          )}
          {week !== null && <Countdown week={week} onLocked={() => void reload()} />}
          <RulesButton info={info} scheme={scheme} />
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
