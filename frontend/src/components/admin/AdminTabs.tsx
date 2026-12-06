export type AdminTab = {
  id: string
  label: string
}

type AdminTabsProps = {
  tabs: AdminTab[]
  active: string
  onChange: (id: string) => void
}

/** Horizontal tab bar switching between the admin sections. */
export function AdminTabs({ tabs, active, onChange }: AdminTabsProps) {
  return (
    <nav className="admin-tabs">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          className={
            tab.id === active
              ? 'admin-tabs__tab admin-tabs__tab--active'
              : 'admin-tabs__tab'
          }
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </button>
      ))}
    </nav>
  )
}
