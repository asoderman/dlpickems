import { useCallback, useEffect, useState } from 'react'
import { send } from '../api'
import { DraftBoard, DraftHeader, type DraftActions } from '../components/DraftBoard'
import { DraftResult } from '../components/DraftResult'
import { RulesButton } from '../components/Rules'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { MAX_TEAM_SIZE } from '../constants'
import { formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import { useTeamsById } from '../hooks/useTeamsById'
import type {
  DemoScore,
  DemoWeek,
  Draft,
  DraftedPlayer,
  DraftInfo,
  DraftPlayer,
  ScoringScheme,
  TeamWithRegion,
} from '../types'

/** A draft for a week that was already played. It only lives in this page. */
export function DemoPage() {
  const info = useFetch<DraftInfo>('/draft/info')
  const teams = useTeamsById()
  const schemes = useFetch<ScoringScheme[]>('/scoring-schemes')
  // Null for the latest. Another `round` starts the demo over.
  const [chosen, setChosen] = useState<string | null>(null)
  const [round, setRound] = useState(0)

  const error = info.error ?? teams.error ?? schemes.error
  if (error !== null || info.data === null || teams.data === null) {
    return (
      <SitePage error={error} loading>
        {null}
      </SitePage>
    )
  }
  const weeks = info.data.demo_weeks
  const week = weeks.find((row) => row.starts_on === chosen) ?? weeks[0]
  if (week === undefined) {
    return (
      <SitePage>
        <h1>Demo</h1>
        <p>There are no results to try the demo with yet.</p>
      </SitePage>
    )
  }
  return (
    <DemoDraft
      key={round}
      info={info.data}
      week={week}
      teams={teams.data}
      scheme={schemes.data?.find((scheme) => scheme.is_default) ?? null}
      onRestart={(next) => {
        setChosen(next.starts_on)
        setRound(round + 1)
      }}
    />
  )
}

type DemoDraftProps = {
  info: DraftInfo
  week: DemoWeek
  /** Real-world teams by id. */
  teams: Map<number, TeamWithRegion>
  scheme: ScoringScheme | null
  /** Start over, drafting for this week. */
  onRestart: (week: DemoWeek) => void
}

type WeekSelectProps = {
  weeks: DemoWeek[]
  value: DemoWeek
  onChange: (week: DemoWeek) => void
}

function WeekSelect({ weeks, value, onChange }: WeekSelectProps) {
  return (
    <select
      className="week-select"
      aria-label="Week"
      value={value.starts_on}
      onChange={(event) => {
        const week = weeks.find((row) => row.starts_on === event.target.value)
        if (week !== undefined) {
          onChange(week)
        }
      }}
    >
      {weeks.map((week) => (
        <option key={week.starts_on} value={week.starts_on}>
          {week.name}
        </option>
      ))}
    </select>
  )
}

function playerIds(players: DraftedPlayer[]): number[] {
  return players.flatMap((player) => (player.id === null ? [] : [player.id]))
}

function refund(player: DraftedPlayer | undefined): number {
  return Math.floor((player?.price ?? 0) / 2)
}

function fetchOffer(week: string, players: DraftedPlayer[], souls: number) {
  return send<DraftPlayer[]>('POST', '/demo/offer', {
    week,
    player_ids: playerIds(players),
    // Only players they could afford, if need be by selling everyone.
    reach: players.reduce((sum, player) => sum + refund(player), souls),
  })
}

function fetchFill(week: string, players: DraftedPlayer[]) {
  return send<DraftPlayer[]>('POST', '/demo/fill', {
    week,
    player_ids: playerIds(players),
  })
}

/** Follows the same rules as `services/draft/drafting.py`. */
function DemoDraft({ info, week, teams, scheme, onRestart }: DemoDraftProps) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const [error, setError] = useState<string | null>(null)
  const cost = info.reroll_cost
  const { starts_on } = week

  /** The draft after a pick, re-roll or sale. */
  const continueWith = useCallback(
    async (
      players: DraftedPlayer[],
      souls: number,
      offerId: number,
      { fill = souls < cost }: { fill?: boolean } = {},
    ): Promise<Draft> => {
      const nextSlot = Math.max(0, ...players.map((player) => player.slot_id)) + 1
      const full = players.length >= MAX_TEAM_SIZE
      const offer = full || fill ? [] : await fetchOffer(starts_on, players, souls)
      const free =
        full || offer.length > 0 ? [] : await fetchFill(starts_on, players)
      const everyone = [
        ...players,
        ...free.map((player, index) => ({ ...player, slot_id: nextSlot + index })),
      ]
      return {
        team: {
          id: 0,
          name: 'Demo Team',
          user_id: 0,
          players: everyone,
          owner_name: null,
          week_name: null,
          week_starts_on: null,
          hidden: false,
          score: null,
          standing: null,
          other_scores: [],
          final: false,
          breakdown: [],
        },
        souls,
        autofilled: free.length > 0,
        offer_id: offerId,
        offer,
        can_fill: false,
      }
    },
    [cost, starts_on],
  )

  useEffect(() => {
    let live = true
    continueWith([], info.budget, 1, { fill: false }).then(
      (first) => live && setDraft(first),
      (err: unknown) => live && setError(err instanceof Error ? err.message : String(err)),
    )
    return () => {
      live = false
    }
  }, [continueWith, info.budget])

  if (draft === null || draft.team === null) {
    return (
      <SitePage error={error} loading>
        {null}
      </SitePage>
    )
  }

  const { players } = draft.team
  if (players.length >= MAX_TEAM_SIZE) {
    return (
      <DemoResult
        players={players}
        week={week}
        teams={teams}
        onRestart={() => onRestart(week)}
      />
    )
  }

  const next = draft.offer_id + 1
  const actions: DraftActions = {
    pick: (choice) => {
      const player = draft.offer[choice]
      const slot_id = Math.max(0, ...players.map((row) => row.slot_id)) + 1
      const team = [...players, { ...player, slot_id }]
      return continueWith(team, draft.souls - player.price, next)
    },
    reroll: () => continueWith(players, draft.souls - cost, next),
    sell: async (slotId) => {
      const sold = players.find((player) => player.slot_id === slotId)
      const souls = draft.souls + refund(sold)
      const team = players.filter((player) => player !== sold)
      return {
        ...draft,
        souls,
        can_fill: souls < cost,
        team: draft.team && { ...draft.team, players: team },
      }
    },
    fill: () => continueWith(players, draft.souls, next),
  }

  return (
    <main className="page--full-bleed">
      <DraftBoard
        draft={draft}
        info={info}
        actions={actions}
        onChange={(changed) => {
          setError(null)
          setDraft(changed)
        }}
        onError={setError}
        teams={teams}
        scheme={scheme}
        error={error}
        aside={
          <>
            <div className="demo-note">
              <strong>Demo</strong>
              <WeekSelect weeks={info.demo_weeks} value={week} onChange={onRestart} />
            </div>
            <RulesButton info={info} scheme={scheme} />
          </>
        }
      />
    </main>
  )
}

type DemoResultProps = {
  players: DraftedPlayer[]
  week: DemoWeek
  teams: Map<number, TeamWithRegion>
  onRestart: () => void
}

/** What the team scored in the week it was drafted for. */
function DemoResult({ players, week, teams, onRestart }: DemoResultProps) {
  const { user } = useSession()
  const [result, setResult] = useState<DemoScore | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    send<DemoScore>('POST', '/demo/score', {
      week: week.starts_on,
      players: players.map((player) => ({
        player_id: player.id,
        item_ids: player.items.map((item) => item.id),
      })),
    }).then(
      (score) => live && setResult(score),
      (err: unknown) => live && setError(err instanceof Error ? err.message : String(err)),
    )
    return () => {
      live = false
    }
  }, [players, week])

  if (result === null) {
    return (
      <SitePage error={error} loading>
        {null}
      </SitePage>
    )
  }
  return (
    <SitePage>
      <DraftHeader />
      <h2>
        Your demo team in the {week.name.replace('Week', 'week')}
      </h2>
      <DraftResult
        total={result.total}
        own
        players={players}
        teamName={(player) =>
          player.team_id === null ? undefined : teams.get(player.team_id)?.name
        }
        scoreOf={(player) => result.players.find((row) => row.player_id === player.id)}
        scores={result.players}
        week={week.starts_on}
        final
        percentile={result.percentile}
        otherScores={result.other_scores}
        comparedWith={`${formatNumber(result.sample_size)} simulated drafts`}
      />
      <p>
        <button type="button" className="site-button" onClick={onRestart}>
          Draft again
        </button>
      </p>
      {user === null && (
        <SignInPrompt>Sign in to draft a team for this week and compete.</SignInPrompt>
      )}
    </SitePage>
  )
}
