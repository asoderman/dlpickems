import { Link } from 'react-router-dom'
import screenshot from '../assets/draft-screenshot.webp'
import { Countdown } from '../components/Countdown'
import { DraftHeader } from '../components/DraftBoard'
import { Rules } from '../components/Rules'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { MAX_TEAM_SIZE } from '../constants'
import { useListFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import type { DraftInfo, ScoringScheme } from '../types'

/** What this site is, and the way to the draft. */
export function HomePage() {
  const { user, loading, error } = useSession()
  const { data: info, error: infoError, reload } = useListFetch<DraftInfo>('/draft/info')
  // Only for the rules, which do without if this fails.
  const schemes = useListFetch<ScoringScheme[]>('/scoring-schemes')
  const scheme = schemes.data?.find((row) => row.is_default) ?? null

  const problem = error ?? infoError
  if (problem !== null || loading || info === null) {
    return (
      <SitePage error={problem} loading>
        {null}
      </SitePage>
    )
  }
  return (
    <SitePage>
      <DraftHeader />
      <p className="landing__intro">
        Fantasy drafts for Deadlock Night Shift. Every week, spend your souls on a team
        of {MAX_TEAM_SIZE} pros, equip them with items, and climb the leaderboard with
        what they do in their real matches.
      </p>
      {info.week !== null && <Countdown week={info.week} onLocked={() => void reload()} />}
      {user === null ? (
        <SignInPrompt>Sign in to draft your own team.</SignInPrompt>
      ) : (
        <div className="sign-in-prompt">
          <Link to="/draft" className="sign-in-link">
            Go to your draft
          </Link>
        </div>
      )}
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
