import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, getToken, setToken } from './api'
import type { Me, RoleKey } from './types'

interface AuthState {
  user: Me | null
  loading: boolean
  login: (email: string, password: string) => Promise<Me>
  demoLogin: (email: string) => Promise<Me>
  logout: () => void
  refresh: () => Promise<void>
  can: (perm: string) => boolean
}

const AuthContext = createContext<AuthState | null>(null)

export function homeFor(role: RoleKey): string {
  switch (role) {
    case 'citizen':
      return '/citizen'
    case 'field_employee':
      return '/field'
    case 'dept_supervisor':
    case 'dept_admin':
      return '/dept'
    case 'contractor':
      return '/contractor'
    case 'command_operator':
    case 'municipal_admin':
      return '/command'
    case 'system_admin':
      return '/admin'
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const qc = useQueryClient()

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      setUser(await api.get<Me>('/api/auth/me'))
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const onLogout = () => setUser(null)
    window.addEventListener('samanvaya:logout', onLogout)
    return () => window.removeEventListener('samanvaya:logout', onLogout)
  }, [refresh])

  const finish = (data: { access_token: string; user: Me }) => {
    qc.clear()
    setToken(data.access_token)
    setUser(data.user)
    return data.user
  }

  const value: AuthState = {
    user,
    loading,
    login: async (email, password) => finish(await api.post('/api/auth/login', { email, password })),
    demoLogin: async (email) => finish(await api.post('/api/auth/demo-login', { email })),
    logout: () => {
      setToken(null)
      qc.clear()
      setUser(null)
    },
    refresh,
    can: (perm) => !!user?.permissions.includes(perm),
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}
