import { api } from '@/api/client'
import { tokenStorage } from '@/api/token-storage'
import type {
  AuthResponse,
  LoginRequest,
  RegisterRequest,
  ForgotPasswordRequest,
  ResetPasswordRequest,
  ConfirmAccountTokenRequest,
} from '@/types/auth'
import type { CurrentUser } from '@/types/api'

// ----------------------------------------------------------------------------
// Endpoints hiện hữu trong FastAPI backend (src/api/auth.py)
// ----------------------------------------------------------------------------

/**
 * Đăng nhập bằng email & mật khẩu (POST /api/auth/login)
 * FastAPI nhận { email, password }, trả về { accessToken, userId, email, role }
 * và gán refresh_token vào HttpOnly cookie.
 */
export async function loginUser(data: LoginRequest): Promise<AuthResponse> {
  const res = await api.post<AuthResponse>('/auth/login', data, { skipAuth: true })
  tokenStorage.set(res.data)
  return res.data
}

/**
 * Đăng ký tài khoản mới (POST /api/auth/register)
 * FastAPI nhận { fullName, email, password, role }, trả về { accessToken, userId, email, role }
 * và gán refresh_token vào HttpOnly cookie.
 */
export async function registerUser(data: RegisterRequest): Promise<AuthResponse> {
  const res = await api.post<AuthResponse>('/auth/register', data, { skipAuth: true })
  tokenStorage.set(res.data)
  return res.data
}

/**
 * Lấy thông tin tài khoản hiện tại qua Bearer token (GET /api/auth/me)
 * FastAPI trả về { id, fullName, email, avatarUrl, role, department, createdAt, updatedAt }
 */
let currentUserInFlight: Promise<CurrentUser> | null = null

export async function getCurrentUser(): Promise<CurrentUser> {
  currentUserInFlight ??= api
    .get<CurrentUser>('/auth/me')
    .then((res) => res.data)
    .finally(() => {
      currentUserInFlight = null
    })
  return currentUserInFlight
}

/**
 * Đăng xuất phiên hiện tại (POST /api/auth/logout)
 * FastAPI thu hồi refresh token trong DB và xóa cookie refresh_token.
 */
export async function logoutUser(): Promise<void> {
  try {
    await api.post('/auth/logout')
  } finally {
    tokenStorage.clear()
  }
}

/**
 * Đăng xuất toàn bộ phiên trên mọi thiết bị (POST /api/auth/logout-all)
 * FastAPI thu hồi tất cả refresh token của user trong DB.
 */
export async function logoutAllSessions(): Promise<void> {
  try {
    await api.post('/auth/logout-all')
  } finally {
    tokenStorage.clear()
  }
}

// ----------------------------------------------------------------------------
// Legacy / Optional Endpoints (Chưa kích hoạt trên FastAPI backend)
// ----------------------------------------------------------------------------

export async function loginWithGoogle(idToken: string): Promise<AuthResponse> {
  const res = await api.post<AuthResponse>('/auth/google', { idToken }, { skipAuth: true })
  tokenStorage.set(res.data)
  return res.data
}

export async function forgotPassword(data: ForgotPasswordRequest): Promise<void> {
  await api.post<void>('/auth/password/forgot', data, { skipAuth: true })
}

export async function resetPassword(data: ResetPasswordRequest): Promise<void> {
  await api.post<void>('/auth/password/reset', data, { skipAuth: true })
  tokenStorage.clear()
}

export async function requestEmailVerification(): Promise<void> {
  await api.post<void>('/auth/email-verification/request')
}

export async function confirmEmailVerification(data: ConfirmAccountTokenRequest): Promise<void> {
  await api.post<void>('/auth/email-verification/confirm', data, { skipAuth: true })
}
