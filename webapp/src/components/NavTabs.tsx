import { NavLink } from 'react-router-dom'
import './NavTabs.css'

type Tab = { to: string; label: string; end?: boolean }

export default function NavTabs() {
  const tabs: Tab[] = [
    { to: '/', label: 'Home', end: true },
    { to: '/trade', label: 'Trade Entry' },
    { to: '/instruments', label: 'Instruments' },
    { to: '/admin', label: 'Admin' },
  ]

  return (
    <nav className="nav-tabs" aria-label="Primary">
      {tabs.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          end={t.end}
          className={({ isActive }) => (isActive ? 'tab active' : 'tab')}
        >
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}
