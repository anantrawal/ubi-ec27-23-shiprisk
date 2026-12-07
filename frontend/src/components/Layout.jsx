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
    <div style={{ display: 'flex', minHeight: '100vh' }}>
      {/* Sidebar */}
      <aside style={{
        width: 220, background: 'var(--bg-secondary)', borderRight: '1px solid var(--border)',
        display: 'flex', flexDirection: 'column', padding: '1.5rem 0',
      }}>
        <div style={{ padding: '0 1.25rem 1.5rem', borderBottom: '1px solid var(--border)' }}>
          <div style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--accent)' }}>⚓ ShipRisk</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            {user?.username} · <span style={{ textTransform: 'capitalize' }}>{user?.role}</span>
          </div>
        </div>

        <nav style={{ flex: 1, padding: '1rem 0.75rem' }}>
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

        <div style={{ padding: '1rem 1.25rem', borderTop: '1px solid var(--border)' }}>
          <button
            onClick={() => setChatOpen(o => !o)}
            className="btn-primary"
            style={{ width: '100%', marginBottom: 8 }}
          >
            💬 AI Assistant
          </button>
          <button onClick={handleLogout} className="btn-secondary" style={{ width: '100%' }}>
            Logout
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main style={{ flex: 1, padding: '2rem', overflowY: 'auto' }}>
        <Outlet />
      </main>

      {/* Sliding chat panel */}
      {chatOpen && <ChatPanel onClose={() => setChatOpen(false)} />}
    </div>
  )
}
