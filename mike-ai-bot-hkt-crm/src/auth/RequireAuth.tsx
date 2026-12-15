import { useEffect, useState } from 'react'
import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { Icon } from '../shell/icons'
import { apiFetch, authApi, SESSION_EVENT } from './authApi'

export type DeskContext = { email: string; role: string }

const LINKS = [
  { to: '/', label: 'Сделки', icon: 'funnel', end: true },
  { to: '/tasks', label: 'Задачи', icon: 'calendar', end: false },
  { to: '/dashboard', label: 'Показатели', icon: 'chart', end: false },
  { to: '/packages', label: 'Тарифы', icon: 'tag', end: false },
] as const

export function RequireAuth() {
  const navigate = useNavigate()
  const [session, setSession] = useState(() => authApi.getSession())
  const [role, setRole] = useState<string | null>(null)

  useEffect(() => {
    const sync = () => setSession(authApi.getSession())
    window.addEventListener(SESSION_EVENT, sync)
    return () => window.removeEventListener(SESSION_EVENT, sync)
  }, [])

  useEffect(() => {
    if (!session) return
    void apiFetch('/api/crm/me')
      .then((response) => (response.ok ? response.json() : null))
      .then((body: { role?: string } | null) => setRole(body?.role ?? 'manager'))
  }, [session])

  if (!session) return <Navigate to="/login" replace />
  if (!role) return null

  const name = session.email.split('@')[0] || session.email

  return (
    <div className="desk">
      <aside className="desk-rail">
        <div className="desk-brand">
          <span className="desk-mark">
            <Icon name="spark" />
          </span>
          CRM
        </div>
        <nav className="desk-nav flex-col" aria-label="Разделы">
          {LINKS.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.end}
              className={({ isActive }) => `desk-link${isActive ? ' is-active' : ''}`}
            >
              <Icon name={link.icon} />
              {link.label}
            </NavLink>
          ))}
          {role === 'admin' ? (
            <NavLink
              to="/users"
              className={({ isActive }) => `desk-link${isActive ? ' is-active' : ''}`}
            >
              <Icon name="idcard" />
              Пользователи
            </NavLink>
          ) : null}
        </nav>
        <div className="desk-user">
          <span className="desk-avatar" aria-hidden="true">
            {name.slice(0, 1).toUpperCase()}
          </span>
          <p title={session.email}>{name}</p>
          <button
            type="button"
            className="desk-logout"
            onClick={() => {
              authApi.logout()
              navigate('/login', { replace: true })
            }}
          >
            Выйти
          </button>
        </div>
      </aside>
      <div className="desk-main">
        <div className="desk-stage">
          <Outlet context={{ email: session.email, role } satisfies DeskContext} />
        </div>
      </div>
    </div>
  )
}
