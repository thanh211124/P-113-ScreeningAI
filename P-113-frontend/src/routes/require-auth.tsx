import { Navigate, Outlet } from 'react-router'
import { Skeleton } from '@/components/ui/skeleton'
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
      <div className="min-h-screen bg-background">
        <div className="h-16 border-b px-6 flex items-center justify-between">
          <Skeleton className="h-6 w-32" />
          <div className="hidden md:flex gap-3">
            <Skeleton className="h-8 w-24" />
            <Skeleton className="h-8 w-28" />
            <Skeleton className="h-8 w-24" />
          </div>
          <Skeleton className="h-8 w-36 rounded-full" />
        </div>
        <div className="mx-auto max-w-7xl space-y-5 px-4 py-8 sm:px-6 lg:px-8">
          <Skeleton className="h-10 w-72" />
          <Skeleton className="h-36 w-full rounded-xl" />
          <Skeleton className="h-72 w-full rounded-xl" />
        </div>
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
