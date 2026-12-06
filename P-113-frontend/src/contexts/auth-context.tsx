import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { getCurrentUser, loginUser, loginWithGoogle, logoutUser, registerUser } from '@/api/auth'
import { AUTH_EXPIRED_EVENT } from '@/api/client'
import { tokenStorage } from '@/api/token-storage'
import { STORAGE_KEYS } from '@/constants/storage-keys'
import { queryClient } from '@/contexts/query-client'
import { AuthContext } from '@/contexts/auth-context-def'
import type { AuthContextValue, AuthResponse, LoginRequest, RegisterRequest } from '@/types/auth'
import type { CurrentUser } from '@/types/api'

const USER_CACHE_TTL_MS = 60_000

interface CachedUserEnvelope {
  user: CurrentUser
  cachedAt: number
}

function readCachedUserEnvelope(): CachedUserEnvelope | null {
  try {
    const tokenUserId = tokenStorage.getUserId()
    if (!tokenUserId) return null
    const raw = sessionStorage.getItem(STORAGE_KEYS.user)
    if (!raw) return null
    const parsed = JSON.parse(raw) as CachedUserEnvelope | CurrentUser
    const userObj = 'user' in parsed ? parsed.user : parsed
    const cachedAt = 'cachedAt' in parsed && typeof parsed.cachedAt === 'number' ? parsed.cachedAt : 0
    if (!userObj || String(userObj.id) !== String(tokenUserId)) return null
    return { user: userObj, cachedAt }
  } catch {
    return null
  }
}

function writeCachedUser(user: CurrentUser | null) {
  try {
    if (user) {
      const payload: CachedUserEnvelope = { user, cachedAt: Date.now() }
      sessionStorage.setItem(STORAGE_KEYS.user, JSON.stringify(payload))
    } else {
      sessionStorage.removeItem(STORAGE_KEYS.user)
    }
  } catch {
    // ignore storage quota errors
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [initialEnvelope] = useState<CachedUserEnvelope | null>(() => readCachedUserEnvelope())
  const [user, setUser] = useState<CurrentUser | null>(() => initialEnvelope?.user ?? null)
  const [isInitializing, setIsInitializing] = useState(
    () => !initialEnvelope?.user && Boolean(tokenStorage.getAccessToken()),
  )

  useEffect(() => {
    let cancelled = false

    async function hydrateUser() {
      if (!tokenStorage.getAccessToken()) {
        writeCachedUser(null)
        if (!cancelled) setIsInitializing(false)
        return
      }

      // Skip redundant /auth/me call when user was verified recently in this session
      if (initialEnvelope && Date.now() - initialEnvelope.cachedAt < USER_CACHE_TTL_MS) {
        if (!cancelled) setIsInitializing(false)
        return
      }

      try {
        const currentUser = await getCurrentUser()
        writeCachedUser(currentUser)
        if (!cancelled) setUser(currentUser)
      } catch {
        const hadAccessToken = Boolean(tokenStorage.getAccessToken())
        tokenStorage.clear()
        queryClient.clear()
        if (hadAccessToken) window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT))
        if (!cancelled) setUser(null)
      } finally {
        if (!cancelled) setIsInitializing(false)
      }
    }

    void hydrateUser()

    return () => {
      cancelled = true
    }
  }, [initialEnvelope])

  useEffect(() => {
    function handleExpired() {
      queryClient.clear()
      setUser(null)
      setIsInitializing(false)
    }

    async function syncIfTokenChanged() {
      const tokenUserId = tokenStorage.getUserId()
      if (!tokenUserId) {
        if (user !== null) {
          queryClient.clear()
          setUser(null)
        }
        return
      }
      if (user && String(user.id) !== String(tokenUserId)) {
        try {
          const currentUser = await getCurrentUser()
          setUser(currentUser)
          void queryClient.invalidateQueries()
        } catch {
          // ignore transient error
        }
      }
    }

    window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired)
    window.addEventListener('focus', syncIfTokenChanged)
    return () => {
      window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired)
      window.removeEventListener('focus', syncIfTokenChanged)
    }
  }, [user])

  const completeLogin = useCallback(async (response: AuthResponse): Promise<AuthResponse> => {
    try {
      queryClient.clear()
      const currentUser = await getCurrentUser()
      writeCachedUser(currentUser)
      setUser(currentUser)
      return response
    } catch (error) {
      tokenStorage.clear()
      queryClient.clear()
      setUser(null)
      throw error
    }
  }, [])

  const login = useCallback(
    async (data: LoginRequest) => completeLogin(await loginUser(data)),
    [completeLogin],
  )

  const register = useCallback(
    async (data: RegisterRequest) => completeLogin(await registerUser(data)),
    [completeLogin],
  )

  const loginWithGoogleAccount = useCallback(
    async (idToken: string) => completeLogin(await loginWithGoogle(idToken)),
    [completeLogin],
  )

  const logout = useCallback(async () => {
    try {
      await logoutUser()
    } finally {
      queryClient.clear()
      setUser(null)
      tokenStorage.clear()
    }
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: user !== null,
      isInitializing,
      login,
      register,
      loginWithGoogle: loginWithGoogleAccount,
      logout,
    }),
    [user, isInitializing, login, register, loginWithGoogleAccount, logout],
  )

  return <AuthContext value={value}>{children}</AuthContext>
}
