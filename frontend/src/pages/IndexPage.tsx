import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from '../api'
import { DraftedPlayers } from '../components/DraftedPlayers'
import { DraftPicker } from '../components/DraftPicker'
import { HeroTags } from '../components/HeroTags'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { TeamDisplay } from '../components/TeamDisplay'
import { MAX_TEAM_SIZE } from '../constants'
import { useFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import type {
  DraftAccept,
  DraftedPlayer,
  DraftOffer,
  ScoringScheme,
  TeamSummary,
  UserTeam,
} from '../types'

export function IndexPage() {
  const { user, loading, error } = useSession()
  if (user === null) {
    return (
      <SitePage error={error} loading={loading}>
        <h1>DLNS Pick&apos;Ems</h1>
        <SignInPrompt>Sign in to draft your own team.</SignInPrompt>
      </SitePage>
    )
  }
  return <DraftPage isAdmin={user.is_admin} />
}

function DraftPage({ isAdmin }: { isAdmin: boolean }) {
  const [offer, setOffer] = useState<DraftOffer | null>(null)
  const [offerError, setOfferError] = useState<string | null>(null)
  const [myTeam, setMyTeam] = useState<UserTeam | null>(null)
  const [myTeamError, setMyTeamError] = useState<string | null>(null)
  const teamsFetch = useFetch<TeamSummary[]>('/teams')
  // Item tooltips show point values under the default scheme. Optional: if
  // this fails the tooltips fall back to showing only the modifiers.
  const schemesFetch = useFetch<ScoringScheme[]>('/scoring-schemes')
  const defaultScheme =
    schemesFetch.data?.find((scheme) => scheme.is_default) ?? null

  const loadOffer = useCallback(async () => {
    try {
      const response = await apiFetch('/draft/offer')
      if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`)
      }
      setOffer((await response.json()) as DraftOffer)
    } catch (err: unknown) {
      setOfferError(err instanceof Error ? err.message : String(err))
    }
  }, [])

  const loadMyTeam = useCallback(async () => {
    try {
      const response = await apiFetch('/draft/team')
      if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`)
      }
      setMyTeam((await response.json()) as UserTeam)
    } catch (err: unknown) {
      setMyTeamError(err instanceof Error ? err.message : String(err))
    }
  }, [])

  // Load the initial offer and team on mount.
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- fetch-on-mount; state is set after await.
    void loadOffer()
    // oxlint-disable-next-line react/set-state-in-effect -- fetch-on-mount; state is set after await.
    void loadMyTeam()
  }, [loadOffer, loadMyTeam])

  const removePlayer = useCallback(
    async (playerId: number) => {
      if (myTeam === null) {
        return
      }
      setMyTeamError(null)
      try {
        const response = await apiFetch(
          `/user-teams/${myTeam.id}/players/${playerId}`,
          { method: 'DELETE' },
        )
        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as
            | { detail?: string }
            | null
          throw new Error(body?.detail ?? `Request failed: ${response.status}`)
        }
        setMyTeam((await response.json()) as UserTeam)
      } catch (err: unknown) {
        setMyTeamError(err instanceof Error ? err.message : String(err))
      }
    },
    [myTeam],
  )

  const acceptPlayer = useCallback(
    async (playerId: number) => {
      if (offer === null) {
        return
      }
      setOfferError(null)
      const payload: DraftAccept = { offer_id: offer.id, player_id: playerId }
      try {
        const response = await apiFetch('/draft/accept', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as
            | { detail?: string }
            | null
          throw new Error(body?.detail ?? `Request failed: ${response.status}`)
        }
        setOffer((await response.json()) as DraftOffer)
        await loadMyTeam()
      } catch (err: unknown) {
        setOfferError(err instanceof Error ? err.message : String(err))
      }
    },
    [offer, loadMyTeam],
  )

  const error = offerError ?? teamsFetch.error ?? myTeamError
  if (error !== null) {
    return (
      <main>
        <p className="error">{error}</p>
      </main>
    )
  }
  if (offer === null || teamsFetch.data === null || myTeam === null) {
    return (
      <main>
        <p>Loading…</p>
      </main>
    )
  }

  const players = offer.players
  const teamNamesById = new Map(
    teamsFetch.data.map((team) => [team.id, team.name]),
  )
  const teamNameOf = (player: DraftedPlayer) =>
    player.team_id !== null ? teamNamesById.get(player.team_id) : undefined

  const teamFull = myTeam.players.length >= MAX_TEAM_SIZE
  const header = (
    <header className="index-header">
      <h1 className="visually-hidden">DLNS Pick'Ems</h1>
      <div aria-hidden="true">
        <HeroTags tags={['DLNS', "Pick'Ems"]} scale={1.75} />
      </div>
    </header>
  )

  const inventory = (
    <DraftedPlayers
      name={myTeam.name}
      players={myTeam.players}
      teamName={teamNameOf}
      scheme={defaultScheme}
    />
  )

  return (
    <main className="page--full-bleed">
      {teamFull ? (
        <div>
          {header}
          <h2 className="index-complete">Team complete</h2>
          {inventory}
        </div>
      ) : (
        <DraftPicker
          offerId={offer.id}
          players={players}
          choice={myTeam.players.length + 1}
          totalChoices={MAX_TEAM_SIZE}
          playerTeamName={teamNameOf}
          scheme={defaultScheme}
          onSelect={(player) => void acceptPlayer(player.id)}
          // Rerolling is not implemented yet.
          onReroll={() => {}}
          header={header}
          inventory={inventory}
        />
      )}
      <TeamDisplay
        id={myTeam.id}
        name={myTeam.name}
        players={myTeam.players}
        kind="userteam"
        linkTitle={false}
        // TODO: admins only for now, as a development tool. Replace this once
        // users have a proper way to remove players from their own teams.
        playerExtra={
          isAdmin
            ? (player) => (
                <button
                  type="button"
                  className="team-display__remove"
                  onClick={() => void removePlayer(player.id)}
                >
                  Remove (DEMO ONLY)
                </button>
              )
            : undefined
        }
      />
    </main>
  )
}