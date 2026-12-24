import {
  ChartColumn,
  FileText,
  LogOut,
  Menu,
  MessagesSquare,
  Monitor,
  Moon,
  Search,
  Sparkles,
  Sun,
  Upload,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { api } from '../api'
import { isAdmin, useAuth } from '../auth/auth-context'
import { roleLabels } from '../format'
import { useTheme } from '../theme'
import type { Conversation } from '../types'

const RECENT_COUNT = 6

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join('')
}

// The app shell: a sidebar with navigation and recent chats, and the page on the right.
// On small screens the sidebar slides in from the left (☰ button).
export function Layout() {
  const { user, logout } = useAuth()
  const { theme, next: nextTheme } = useTheme()
  const location = useLocation()
  const navigate = useNavigate()
  const [recent, setRecent] = useState<Conversation[]>([])
  const [menuOpen, setMenuOpen] = useState(false)

  // Refresh recent chats when the page changes (a new question adds one).
  // Cheap: one small request per navigation.
  // Also refresh when a chat page says its list changed (an answer renamed a new chat).
  useEffect(() => {
    let ignore = false
    const load = () =>
      api
        .listConversations()
        .then((list) => {
          if (!ignore) setRecent(list.slice(0, RECENT_COUNT))
        })
        .catch(() => {}) // the sidebar list is optional; pages show their own errors
    void load()
    window.addEventListener('conversations-changed', load)
    return () => {
      ignore = true
      window.removeEventListener('conversations-changed', load)
    }
  }, [location.pathname])

  // Ctrl+K (⌘K on Mac) anywhere: jump to the Ask box.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (location.pathname === '/') window.dispatchEvent(new Event('focus-ask'))
        else navigate('/')
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [location.pathname, navigate])

  const ThemeIcon = theme === 'light' ? Sun : theme === 'dark' ? Moon : Monitor
  const closeMenu = () => setMenuOpen(false)

  return (
    <div className="app-shell">
      <header className="mobile-bar">
        <button
          type="button"
          className="ghost icon-only"
          aria-label="Open menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(true)}
        >
          <Menu size={20} />
        </button>
        <Link to="/" className="brand">
          <Sparkles size={18} aria-hidden="true" /> Knowledge AI
        </Link>
      </header>

      {menuOpen && <div className="backdrop" onClick={closeMenu} aria-hidden="true" />}

      <aside className={`sidebar${menuOpen ? ' open' : ''}`} aria-label="Main navigation">
        <div className="sidebar-top">
          <Link to="/" className="brand" onClick={closeMenu}>
            <Sparkles size={18} aria-hidden="true" /> Knowledge AI
          </Link>
          <button
            type="button"
            className="ghost icon-only sidebar-close"
            aria-label="Close menu"
            onClick={closeMenu}
          >
            <X size={18} />
          </button>
        </div>

        <nav className="nav" onClick={closeMenu}>
          <NavLink to="/" end>
            <Search size={17} aria-hidden="true" /> Ask
            <kbd>Ctrl K</kbd>
          </NavLink>
          <NavLink to="/documents">
            <FileText size={17} aria-hidden="true" /> Documents
          </NavLink>
          <NavLink to="/chats" end>
            <MessagesSquare size={17} aria-hidden="true" /> Chats
          </NavLink>
          {isAdmin(user) && (
            <NavLink to="/upload">
              <Upload size={17} aria-hidden="true" /> Upload
            </NavLink>
          )}
          {user?.role === 'org_admin' && (
            <NavLink to="/insights">
              <ChartColumn size={17} aria-hidden="true" /> Insights
            </NavLink>
          )}
        </nav>

        {recent.length > 0 && (
          <div className="recent" onClick={closeMenu}>
            <span className="sidebar-label">Recent</span>
            {recent.map((conversation) => (
              <NavLink key={conversation.id} to={`/chats/${conversation.id}`} title={conversation.title}>
                {conversation.title}
              </NavLink>
            ))}
          </div>
        )}

        <div className="sidebar-user">
          <div className="avatar" aria-hidden="true">
            {user ? initials(user.full_name) : '?'}
          </div>
          <div className="sidebar-user-text">
            <strong>{user?.full_name}</strong>
            <span>{user && roleLabels[user.role]}</span>
          </div>
          <button
            type="button"
            className="ghost icon-only"
            aria-label={`Theme: ${theme}. Change theme`}
            title={`Theme: ${theme}`}
            onClick={nextTheme}
          >
            <ThemeIcon size={17} />
          </button>
          <button type="button" className="ghost icon-only" aria-label="Log out" title="Log out" onClick={logout}>
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <main className="page">
        <Outlet />
      </main>
    </div>
  )
}
