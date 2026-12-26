import { type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import '../home.css'

const ICONS: Record<string, string> = {
  Research: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5',
  Home: 'M3 11l9-8 9 8v10H3z',
  Library: 'M4 4h5v16H4zM9 4h5v16H9zM16 5l4-1 2 15-4 1z',
  Completed: 'M4 12l5 5L20 6',
  Settings: 'M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9L7 7M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1M12 5a7 7 0 100 14 7 7 0 000-14z',
}

export default function Shell({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation()
  const here = pathname + (search.includes('completed') ? search : '')
  const item = (to: string, label: string) => (
    // blur after a click so the bar closes again
    <Link to={to} title={label} aria-current={here === to ? 'page' : undefined} onClick={(e) => e.currentTarget.blur()}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[label]} /></svg><span>{label}</span>
    </Link>
  )
  return (
    <div className="shell">
      <nav aria-label="Main">
        {item('/', 'Home')}
        {item('/library', 'Library')}
        {item('/library?view=completed', 'Completed')}
        {item('/research', 'Research')}
        <div className="push">{item('/settings', 'Settings')}</div>
      </nav>
      <div className="content">{children}</div>
    </div>
  )
}
