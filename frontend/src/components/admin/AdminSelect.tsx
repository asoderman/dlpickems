export type AdminSelectOption = {
  value: string
  label: string
}

type AdminSelectProps = {
  label: string
  value: string
  onChange: (value: string) => void
  options: AdminSelectOption[]
  /** Label of a leading option whose value is `""` (e.g. "(no team)"). */
  nullLabel?: string
  placeholder?: string
  disabled?: boolean
}

/**
 * A labelled `<select>` used for every admin dropdown. Options carry string
 * values (`""` represents a null selection, let the parent re-parse numbers).
 */
export function AdminSelect({
  label,
  value,
  onChange,
  options,
  nullLabel,
  placeholder,
  disabled = false,
}: AdminSelectProps) {
  return (
    <label className="admin-field">
      <span>{label}</span>
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {nullLabel !== undefined && <option value="">{nullLabel}</option>}
        {placeholder !== undefined && value === '' && nullLabel === undefined ? (
          <option value="" disabled>
            {placeholder}
          </option>
        ) : null}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}
