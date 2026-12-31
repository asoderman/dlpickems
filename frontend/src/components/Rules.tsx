import { formatDateTime, formatNumber } from '../format'
import { statUnit } from '../itemEffects'
import type { DraftInfo, ScoringScheme } from '../types'
import { MAX_TEAM_SIZE } from '../constants'
import { EasternTime } from './EasternTime'
import './Rules.css'

type RulesProps = {
  info: DraftInfo
  /** How points are given; left out until it is loaded. */
  scheme: ScoringScheme | null
}

/** The rules, the same wherever they are shown. */
export function Rules({ info, scheme }: RulesProps) {
  const reroll = formatNumber(info.reroll_cost)
  const points = Object.entries(scheme?.points ?? {}).filter(([, value]) => value !== 0)
  return (
    <>
      <ul className="rules">
        <li>
          Draft {MAX_TEAM_SIZE} players from the teams playing this week in Europe, North
          America and Asia-Pacific. You get one team per week.
        </li>
        <li>
          You start with {formatNumber(info.budget)} souls. A player costs{' '}
          {formatNumber(info.price_per_game)} for every game they played last week, and at
          least {reroll}, plus the price of their items.
        </li>
        <li>
          Players who played one game or none last week are more likely to come with
          expensive items. The more games they played, the cheaper their items tend to
          be.
        </li>
        <li>
          A re-roll costs {reroll} souls. Until your team is complete, you can click a
          player on it to sell them for half their price. You are only offered players
          you could afford, if need be by selling your whole team.
        </li>
        <li>
          With fewer than {reroll} souls left after a pick or re-roll, your empty places
          are filled with random players without items, and your team is final.
        </li>
        <li>
          The last team of each region comes from a qualifier. Until it is played you may
          be offered a random qualifying player: {reroll} souls, one item included. You
          find out who it is once the team is known.
        </li>
        <li>
          Teams lock {info.lock_minutes} minutes after the week&apos;s first Night Shift starts
          {info.week !== null && (
            <>
              {' '}
              (
              <EasternTime iso={info.week.locks_at}>
                {formatDateTime(info.week.locks_at)} your time
              </EasternTime>
              )
            </>
          )}
          .
          Until then, nobody else can see your players.
        </li>
      </ul>
      <h3 className="rules-heading">Scoring</h3>
      <ul className="rules">
        {points.length > 0 && (
          <li>
            Every game your players play that week counts:{' '}
            {points
              .map(
                ([stat, value]) =>
                  `${value} ${Math.abs(value) === 1 ? 'point' : 'points'} per ${statUnit(stat).toLowerCase()}`,
              )
              .join(', ')}
            .
          </li>
        )}
        <li>
          If a player is out, you get the points of whoever stands in for them. If
          you have that player too, those games count once.
        </li>
        <li>
          Items change how a player scores. Hover over one to see what it does.
        </li>
      </ul>
    </>
  )
}

/** A button that opens the rules over the page. */
export function RulesButton(props: RulesProps) {
  return (
    <>
      <button type="button" className="rules-button" popoverTarget="rules">
        <span aria-hidden="true">i</span> Rules
      </button>
      <div id="rules" popover="auto" className="rules-popover">
        <h2>How it works</h2>
        <Rules {...props} />
      </div>
    </>
  )
}
