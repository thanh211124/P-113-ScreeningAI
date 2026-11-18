import { useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router'
import {
  FileCheck2,
  LogOut,
  Settings,
  Shield,
  UserCheck,
} from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import ModeToggle from '@/components/mode-toggle'
import { useAuth } from '@/hooks/use-auth'
import { NAV_ITEMS } from '@/constants/nav'
import { ROUTES } from '@/constants/routes'
import { cn } from '@/lib/utils'

export default function Header() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const [loggingOut, setLoggingOut] = useState(false)

  const userRole = user?.role?.toLowerCase()
  const isAdminUser = userRole === 'admin'
  const isHRManager = userRole === 'hr_manager'
  const isRecruiter = userRole === 'recruiter'

  async function handleLogout() {
    setLoggingOut(true)
    try {
      await logout()
      toast.success('Đã đăng xuất thành công')
      void navigate(ROUTES.login, { replace: true })
    } catch {
      toast.error('Đăng xuất thất bại')
    } finally {
      setLoggingOut(false)
    }
  }

  return (
    <header className="shrink-0 border-b border-border/80 bg-background/85 backdrop-blur-md sticky top-0 z-30">
      <nav className="mx-auto flex h-14 max-w-7xl items-center gap-4 sm:gap-6 px-4">
        <Link
          to={ROUTES.home}
          className="flex items-center gap-2.5 font-semibold text-base tracking-tight hover:opacity-90 transition-opacity"
        >
          <div className="size-8 rounded-lg bg-emerald-600 flex items-center justify-center text-white shadow-sm shadow-emerald-600/30">
            <FileCheck2 className="size-4.5" />
          </div>
          <span className="font-bold tracking-tight">
            Screening<span className="text-emerald-600 dark:text-emerald-400 font-extrabold">AI</span>
          </span>
          <span className="hidden sm:inline-block text-[10px] font-mono font-medium px-1.5 py-0.5 rounded bg-muted text-muted-foreground border border-border">
            BO-01
          </span>
        </Link>

        {isAuthenticated && (
          <ul className="hidden md:flex items-center gap-1.5 text-sm">
            {NAV_ITEMS.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-all',
                      isActive
                        ? 'bg-secondary text-secondary-foreground shadow-xs font-semibold'
                        : 'text-muted-foreground hover:text-foreground hover:bg-muted/50',
                    )
                  }
                >
                  <item.icon className="size-4" />
                  <span>{item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        )}

        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          {isAuthenticated ? (
            <>
              {/* Settings Link */}
              <NavLink
                to={ROUTES.settings}
                className={({ isActive }) =>
                  cn(
                    'flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:text-foreground',
                    isActive && 'bg-secondary text-secondary-foreground font-semibold',
                  )
                }
                title="Cài đặt tài khoản"
              >
                <Settings className="size-4" />
              </NavLink>

              {/* User badge with role representation */}
              <div className="hidden lg:flex items-center gap-2 text-xs bg-muted/40 px-2.5 py-1 rounded-full border border-border/50">
                <div className="size-5 rounded-full bg-primary/10 text-primary flex items-center justify-center font-bold text-[10px]">
                  {user?.fullName?.charAt(0) || user?.email?.charAt(0) || 'U'}
                </div>
                <span className="max-w-[140px] truncate font-medium text-foreground">
                  {user?.fullName || user?.email}
                </span>

                {isHRManager && (
                  <span className="flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/30">
                    <Shield className="size-3" /> HR Manager
                  </span>
                )}
                {isRecruiter && (
                  <span className="flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/30">
                    <UserCheck className="size-3" /> Recruiter
                  </span>
                )}
                {isAdminUser && (
                  <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-600 dark:text-amber-400 border border-amber-500/30">
                    ADMIN
                  </span>
                )}
              </div>

              {/* Logout Button */}
              <Button
                variant="ghost"
                size="sm"
                disabled={loggingOut}
                onClick={() => void handleLogout()}
                className="text-muted-foreground hover:text-destructive size-8 sm:w-auto sm:px-2.5 sm:gap-1.5"
                title="Đăng xuất"
              >
                {loggingOut ? <Spinner className="size-4" /> : <LogOut className="size-4" />}
                <span className="hidden sm:inline text-xs">Đăng xuất</span>
              </Button>
            </>
          ) : (
            <>
              <Button variant="ghost" size="sm" asChild>
                <Link to={ROUTES.login}>Đăng nhập</Link>
              </Button>
              <Button size="sm" asChild>
                <Link to={ROUTES.register}>Đăng ký</Link>
              </Button>
            </>
          )}
          <ModeToggle />
        </div>
      </nav>
    </header>
  )
}
