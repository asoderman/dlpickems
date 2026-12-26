import { statLabel } from '../../itemEffects'

export const STAT_OPTIONS = [
  'kills',
  'deaths',
  'assists',
  'damage',
  'healing',
  'net_worth',
].map((value) => ({ value, label: statLabel(value) }))
