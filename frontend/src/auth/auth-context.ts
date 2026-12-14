import { createContext, useContext } from 'react'
import type { User } from '../types'

export interface AuthState {
  user: User | null
  loading: boolean // true while checking a saved token on page load
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

export const AuthContext = createContext<AuthState | null>(null)

// Any component can call useAuth() to get the logged-in user, login and logout.
export function useAuth(): AuthState {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside <AuthProvider>')
  return auth
}

export function isAdmin(user: User | null): boolean {
  return user?.role === 'org_admin' || user?.role === 'department_admin'
}
