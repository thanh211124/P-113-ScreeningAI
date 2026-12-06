import { jwtDecode } from 'jwt-decode'
import type { AuthTokens } from '@/types/auth'
import { STORAGE_KEYS } from '@/constants/storage-keys'

interface TokenPayload {
  userId?: string | number
  sub?: string
  exp?: number
  role?: string
}

export const tokenStorage = {
  getAccessToken: (): string | null => {
    const sessionToken = sessionStorage.getItem(STORAGE_KEYS.accessToken)
    if (sessionToken) return sessionToken
    const localToken = localStorage.getItem(STORAGE_KEYS.accessToken)
    if (localToken) {
      sessionStorage.setItem(STORAGE_KEYS.accessToken, localToken)
      return localToken
    }
    return null
  },

  getUserId: (): string | number | null => {
    try {
      const token = tokenStorage.getAccessToken()
      if (!token) return null
      const payload = jwtDecode<TokenPayload>(token)
      return payload.userId ?? null
    } catch {
      return null
    }
  },

  isTokenExpired: (): boolean => {
    try {
      const token = tokenStorage.getAccessToken()
      if (!token) return true
      const payload = jwtDecode<TokenPayload>(token)
      if (!payload.exp) return false
      return payload.exp * 1000 < Date.now()
    } catch {
      return true
    }
  },

  set({ accessToken }: AuthTokens) {
    sessionStorage.setItem(STORAGE_KEYS.accessToken, accessToken)
    localStorage.setItem(STORAGE_KEYS.accessToken, accessToken)
  },

  clear() {
    const currentSessionToken = sessionStorage.getItem(STORAGE_KEYS.accessToken)
    sessionStorage.removeItem(STORAGE_KEYS.accessToken)
    sessionStorage.removeItem(STORAGE_KEYS.user)
    if (!currentSessionToken || localStorage.getItem(STORAGE_KEYS.accessToken) === currentSessionToken) {
      localStorage.removeItem(STORAGE_KEYS.accessToken)
      localStorage.removeItem(STORAGE_KEYS.user)
    }
  },
}
