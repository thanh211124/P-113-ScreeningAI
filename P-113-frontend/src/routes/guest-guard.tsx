import { Navigate, Outlet } from 'react-router'
import { useAuth } from '@/hooks/use-auth'
import { ROUTES } from '@/constants/routes'
import { Skeleton } from '@/components/ui/skeleton'

/**
 * Chỉ cho phép user chưa đăng nhập truy cập.
 * Nếu đã đăng nhập:
 * - Admin → chuyển thẳng sang cổng Admin riêng biệt (`/admin`).
 * - Recruiter / HR Manager → chuyển về không gian tuyển dụng (`/dashboard`).
 */
export default function GuestGuard() {
  const { user, isAuthenticated, isInitializing } = useAuth()

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <div className="w-full max-w-md space-y-4 rounded-2xl border p-6">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      </div>
    )
  }

  if (isAuthenticated) {
    const isAdminUser = user?.role?.toLowerCase() === 'admin'
    return <Navigate to={isAdminUser ? ROUTES.admin : ROUTES.home} replace />
  }

  return <Outlet />
}
