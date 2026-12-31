import { Outlet, NavLink, useNavigate } from 'react-router-dom'
import { useState } from 'react'
import { useAuth } from '../context/AuthContext'
import ChatPanel from './ChatPanel'

const navItems = [
  { to: '/dashboard', label: '📊 Dashboard' },
  { to: '/lanes', label: '🗺 Lane Analytics' },
  { to: '/approvals', label: '✅ Approvals', leadOnly: true },
]

export default function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [chatOpen, setChatOpen] = useState(false)

  const handleLogout = () => { logout(); navigate('/login') }

  return (
    <div className="app-shell">
      {/* Sidebar */}
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--accent)' }}>⚓ ShipRisk</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {user?.username} · <span style={{ textTransform: 'capitalize' }}>{user?.role}</span>
          </div>
        </div>

        <nav className="sidebar-nav">
          {navItems.map(item => (
            (item.leadOnly && user?.role !== 'lead') ? null : (
              <NavLink key={item.to} to={item.to} style={({ isActive }) => ({
                display: 'block', padding: '0.6rem 0.75rem', borderRadius: 'var(--radius)',
                marginBottom: 4, fontSize: '0.875rem', fontWeight: 500,
                color: isActive ? 'white' : 'var(--text-secondary)',
                background: isActive ? 'var(--accent)' : 'transparent',
                transition: 'all 0.15s',
              })}>
                {item.label}
              </NavLink>
            )
          ))}
        </nav>

        <div className="sidebar-actions">
          <button
            onClick={() => setChatOpen(o => !o)}
            className="btn-primary"
          >
            💬 AI Assistant
          </button>
          <button onClick={handleLogout} className="btn-secondary">
            Logout
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="main-content">
        <Outlet />
      </main>

      {/* Sliding chat panel */}
      {chatOpen && <ChatPanel onClose={() => setChatOpen(false)} />}
    </div>
  )
}
