import { STAT_KEYS, statLabel } from '../../itemEffects'

export const STAT_OPTIONS = STAT_KEYS.map((value) => ({
  value,
  label: statLabel(value),
}))
