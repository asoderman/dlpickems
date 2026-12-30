import { useState, type ReactNode } from 'react'
import { MAX_TEAM_SIZE } from '../constants'
import type { Draft, DraftInfo, ScoringScheme } from '../types'
import { DraftedPlayers } from './DraftedPlayers'
import { DraftPicker, type Leaving } from './DraftPicker'
import { HeroTags } from './HeroTags'
import { Souls } from './Souls'

/** How a draft changes. Each resolves to the draft afterwards, or throws. */
export type DraftActions = {
  pick: (choice: number) => Promise<Draft>
  reroll: () => Promise<Draft>
  sell: (slotId: number) => Promise<Draft>
  fill: () => Promise<Draft>
}

type DraftBoardProps = {
  draft: Draft
  info: DraftInfo
  actions: DraftActions
  onChange: (draft: Draft) => void
  /** Called with the reason when a change was refused. */
  onError: (message: string) => void
  /** Real-world team name by id. */
  teamNames: Map<number, string>
  scheme: ScoringScheme | null
  aside: ReactNode
  error: string | null
}

/** How long a picked or dismissed player stays before the next offer. */
const PICK_MS = 700
const REROLL_MS = 150

function pause(ms: number): Promise<void> {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  return new Promise((resolve) => setTimeout(resolve, reduced ? 0 : ms))
}

/** The draft while a team has empty places. */
export function DraftBoard({
  draft,
  info,
  actions,
  onChange,
  onError,
  teamNames,
  scheme,
  aside,
  error,
}: DraftBoardProps) {
  const [busy, setBusy] = useState(false)
  const [leaving, setLeaving] = useState<Leaving | null>(null)
  const players = draft.team?.players ?? []

  async function run(
    change: () => Promise<Draft>,
    going: Leaving | null = null,
    ms = 0,
  ) {
    if (busy) {
      return
    }
    setBusy(true)
    setLeaving(going)
    try {
      const [next] = await Promise.all([change(), pause(ms)])
      onChange(next)
    } catch (err: unknown) {
      onError(err instanceof Error ? err.message : String(err))
    } finally {
      setLeaving(null)
      setBusy(false)
    }
  }

  const teamNameOf = (player: { team_id: number | null }) =>
    player.team_id === null ? undefined : teamNames.get(player.team_id)
  const lastReroll = draft.souls - info.reroll_cost < info.reroll_cost

  return (
    <DraftPicker
      offerId={draft.offer_id}
      players={draft.offer}
      choice={players.length + 1}
      totalChoices={MAX_TEAM_SIZE}
      souls={draft.souls}
      leaving={leaving}
      playerTeamName={teamNameOf}
      scheme={scheme}
      onSelect={(player) =>
        void run(
          () => actions.pick(player.choice),
          { offerId: draft.offer_id, picked: player.choice },
          PICK_MS,
        )
      }
      center={
        <>
          {draft.can_fill ? (
            <button
              type="button"
              className="draft-picker__reroll"
              disabled={busy}
              onClick={() => void run(actions.fill)}
            >
              Fill at random
            </button>
          ) : (
            <button
              type="button"
              className="draft-picker__reroll"
              disabled={busy || draft.souls < info.reroll_cost}
              onClick={() =>
                void run(
                  actions.reroll,
                  { offerId: draft.offer_id, picked: null },
                  REROLL_MS,
                )
              }
            >
              Use Re-Roll <Souls amount={info.reroll_cost} />
            </button>
          )}
          {error !== null ? (
            <p className="draft-picker__note error" role="alert">
              {error}
            </p>
          ) : draft.can_fill ? (
            <p className="draft-picker__note">
              You can&apos;t afford anyone. Sell more players, or fill your empty places
              at random and finish.
            </p>
          ) : (
            lastReroll && (
              <p className="draft-picker__note">
                A re-roll now would fill the rest of your team at random.
              </p>
            )
          )}
        </>
      }
      header={<DraftHeader />}
      aside={aside}
      inventory={
        <DraftedPlayers
          name={draft.team?.name ?? ''}
          players={players}
          teamName={teamNameOf}
          scheme={scheme}
          onSell={(player) => void run(() => actions.sell(player.slot_id))}
        />
      }
    />
  )
}

export function DraftHeader() {
  return (
    <header className="index-header">
      <h1 className="visually-hidden">DLNS Pick&apos;Ems</h1>
      <div aria-hidden="true">
        <HeroTags tags={['DLNS', "Pick'Ems"]} scale={1.75} />
      </div>
    </header>
  )
}
