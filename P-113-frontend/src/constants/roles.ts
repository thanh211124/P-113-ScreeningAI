export const ROLES = {
  RECRUITER: 'recruiter',
  HR_MANAGER: 'hr_manager',
  ADMIN: 'admin',
  USER: 'user',
} as const

export type UserRole =
  | 'recruiter'
  | 'hr_manager'
  | 'admin'
  | 'user'
  | 'RECRUITER'
  | 'HR_MANAGER'
  | 'ADMIN'
  | 'USER'

export function isRecruiter(role?: string | null): boolean {
  return role?.toLowerCase() === 'recruiter'
}

export function isHRManager(role?: string | null): boolean {
  return role?.toLowerCase() === 'hr_manager'
}

export function isAdmin(role?: string | null): boolean {
  return role?.toLowerCase() === 'admin'
}
