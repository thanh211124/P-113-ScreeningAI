import { Navigate, Outlet } from 'react-router'
import { useAuth } from '@/hooks/use-auth'
import { ROUTES } from '@/constants/routes'
import { Spinner } from '@/components/ui/spinner'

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
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    )
  }

  if (isAuthenticated) {
    const isAdminUser = user?.role?.toLowerCase() === 'admin'
    return <Navigate to={isAdminUser ? ROUTES.admin : ROUTES.home} replace />
  }

  return <Outlet />
}
