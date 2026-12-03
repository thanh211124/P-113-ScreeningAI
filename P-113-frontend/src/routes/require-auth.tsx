import { Navigate, Outlet } from 'react-router'
import { Spinner } from '@/components/ui/spinner'
import ForbiddenPage from '@/pages/forbidden-page'
import { useAuth } from '@/hooks/use-auth'
import { ROUTES } from '@/constants/routes'
import type { UserRole } from '@/constants/roles'

interface RequireAuthProps {
  /** Bỏ trống = chỉ cần đăng nhập. Truyền vào để chỉ cho phép đúng vai trò. */
  role?: UserRole
  /** Tách biệt hoàn toàn Admin khỏi layout HR: nếu là Admin đang vào route HR thì điều hướng sang `/admin`. */
  disallowAdmin?: boolean
}

export default function RequireAuth({ role, disallowAdmin = false }: RequireAuthProps) {
  const { user, isAuthenticated, isInitializing } = useAuth()

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to={ROUTES.login} replace />
  }

  const normalizedRole = user?.role?.toLowerCase()

  if (disallowAdmin && normalizedRole === 'admin') {
    return <Navigate to={ROUTES.admin} replace />
  }

  if (role && normalizedRole !== role.toLowerCase()) {
    return <ForbiddenPage />
  }

  return <Outlet />
}
