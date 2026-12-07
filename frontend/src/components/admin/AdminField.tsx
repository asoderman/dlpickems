type AdminFieldProps = {
  label: string
  value: string
  onChange: (value: string) => void
  type?: string
  placeholder?: string
  maxLength?: number
}

/** A labelled text/number input used across admin forms. */
export function AdminField({
  label,
  value,
  onChange,
  type = 'text',
  placeholder,
  maxLength,
}: AdminFieldProps) {
  return (
    <label className="admin-field">
      <span>{label}</span>
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        maxLength={maxLength}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  )
}
