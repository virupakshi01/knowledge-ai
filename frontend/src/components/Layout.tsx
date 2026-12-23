import { NavLink, Outlet } from 'react-router'
import { isAdmin, useAuth } from '../auth/auth-context'
import { roleLabels } from '../format'

export function Layout() {
  const { user, logout } = useAuth()

  return (
    <>
      <header className="topbar">
        <span className="brand">Knowledge AI</span>
        <nav>
          <NavLink to="/" end>
            Documents
          </NavLink>
          <NavLink to="/ask">Ask</NavLink>
          <NavLink to="/chats">Chats</NavLink>
          {isAdmin(user) && <NavLink to="/upload">Upload</NavLink>}
        </nav>
        <div className="user">
          <span>
            {user?.full_name} <small className="muted">· {user && roleLabels[user.role]}</small>
          </span>
          <button type="button" className="secondary" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  )
}
