import { Navigate, Outlet } from 'react-router'
import { isAdmin, useAuth } from './auth-context'

// Wrap routes that need a logged-in user. Not logged in → go to /login.
export function RequireAuth() {
  const { user, loading } = useAuth()
  if (loading) return <p className="center muted">Loading…</p>
  if (!user) return <Navigate to="/login" replace />
  return <Outlet />
}

// Wrap admin-only routes. The backend checks roles too; this only hides pages.
export function RequireAdmin() {
  const { user } = useAuth()
  if (!isAdmin(user)) return <Navigate to="/" replace />
  return <Outlet />
}

// Org admins only (Insights). The backend checks the role too.
export function RequireOrgAdmin() {
  const { user } = useAuth()
  if (user?.role !== 'org_admin') return <Navigate to="/" replace />
  return <Outlet />
}
