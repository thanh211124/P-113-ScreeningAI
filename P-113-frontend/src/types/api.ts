import type { UserRole } from '@/constants/roles'

export interface ApiError {
  status: number
  code: string
  message: string
  fieldErrors?: Record<string, string>
}

export interface ApiErrorResponse {
  code?: string
  message?: string
  fieldErrors?: Record<string, string>
  fields?: Record<string, string>
}

export interface CurrentUser {
  id: string | number
  fullName: string
  email: string
  avatarUrl?: string | null
  role: UserRole
  department?: string | null
  createdAt: string
  updatedAt?: string
}
