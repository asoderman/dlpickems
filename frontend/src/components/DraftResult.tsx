import {
  formatChange,
  formatNumber,
  formatPercentile,
  formatRank,
} from '../format'
import type { DraftedPlayer, PlayerBreakdown, Standing } from '../types'
import { DraftedList } from './DraftedList'
import { ScoreCurve } from './ScoreCurve'
import { StatTiles } from './StatTiles'

type DraftResultProps = {
  total: number
  /** Whether it is the reader's own draft. */
  own: boolean
  players: DraftedPlayer[]
  teamName: (player: DraftedPlayer) => string | undefined
  scoreOf: (player: DraftedPlayer) => PlayerBreakdown | undefined
  /** All that `total` is made of, also of players taken off the team since. */
  scores: PlayerBreakdown[]
  /** The day the week starts on, to link to its matches. */
  week: string | null
  /** Whether all results are in. */
  final: boolean
  /** Null without anyone to compare with. */
  percentile: number | null
  /** What the percentile and the curve compare with. */
  otherScores: number[]
  /** Who the percentile is about, e.g. "drafts". */
  comparedWith: string
  /** Left out for a demo, which has no place among real drafts. */
  standing?: Standing | null
}

/** How a scored draft did: against others, and where its points came from. */
export function DraftResult({
  total,
  own,
  players,
  teamName,
  scoreOf,
  scores,
  week,
  final,
  percentile,
  otherScores,
  comparedWith,
  standing = null,
}: DraftResultProps) {
  const tiles = [{ label: 'Points', value: formatNumber(total, 2) }]
  if (standing !== null) {
    tiles.push({
      label: 'Rank',
      value: `${formatRank(standing.rank)} of ${formatNumber(standing.drafts)}`,
    })
  }
  // Unknown for weeks scored before items were broken down.
  if (scores.length > 0 && scores.every((score) => score.item_points !== undefined)) {
    const items = scores
      .flatMap((score) => score.item_points ?? [])
      .reduce((sum, item) => sum + item.points, 0)
    tiles.push(
      { label: 'From players', value: formatNumber(total - items, 2) },
      { label: 'From items', value: formatChange(items, 2) },
    )
  }
  return (
    <>
      {percentile !== null && (
        <h2>
          Better than {formatPercentile(percentile)} of {comparedWith}
        </h2>
      )}
      <ScoreCurve
        score={total}
        name={own ? 'You' : 'This draft'}
        others={otherScores}
        comparedWith={comparedWith}
      />
      <StatTiles stats={tiles} />
      <DraftedList
        players={players}
        teamName={teamName}
        scoreOf={scoreOf}
        week={week}
        final={final}
      />
    </>
  )
}
