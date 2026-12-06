import { useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { Layers, LogOut, Shield, UserCheck } from 'lucide-react'
import { toast } from 'sonner'
import { getCampaigns } from '@/api/campaigns'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import ModeToggle from '@/components/mode-toggle'
import { useAuth } from '@/hooks/use-auth'
import { NAV_ITEMS } from '@/constants/nav'
import { QUERY_KEYS } from '@/constants/query-keys'
import { ROUTES } from '@/constants/routes'
import { cn } from '@/lib/utils'

function getInitials(fullName?: string | null, email?: string | null): string {
  const source = (fullName || email || 'U').trim()
  const parts = source.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
  }
  return source.charAt(0).toUpperCase()
}

export default function Header() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [loggingOut, setLoggingOut] = useState(false)

  function prefetchNavRoute(to: string) {
    if (to === ROUTES.campaigns) {
      const params = { page: 1, size: 10 }
      void queryClient.prefetchQuery({
        queryKey: QUERY_KEYS.campaignList(params),
        queryFn: () => getCampaigns(params),
      })
      return
    }
    if (to === ROUTES.home || to === ROUTES.screening || to === ROUTES.interviews) {
      const params = { page: 1, size: 100 }
      void queryClient.prefetchQuery({
        queryKey: QUERY_KEYS.campaignList(params),
        queryFn: () => getCampaigns(params),
      })
    }
  }

  const userRole = user?.role?.toLowerCase()
  const isHRManager = userRole === 'hr_manager'
  const isRecruiter = userRole === 'recruiter'

  const visibleNavItems = NAV_ITEMS.filter(
    (item) => !item.roles || (userRole ? item.roles.includes(userRole as 'hr_manager' | 'admin' | 'recruiter') : false),
  )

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
    <header className="sticky top-0 z-30 shrink-0 border-b border-slate-200/80 dark:border-slate-800/80 bg-white/90 dark:bg-slate-950/90 backdrop-blur-md">
      <nav
        aria-label="Điều hướng chính"
        className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4"
      >
        {/* Left: Brand Identity (đồng bộ icon Layers + ScreeningAI với cổng Admin) */}
        <Link
          to={ROUTES.home}
          className="flex flex-shrink-0 items-center gap-2.5 text-base tracking-tight hover:opacity-90 transition-opacity"
        >
          <Layers className="size-6.5 shrink-0 text-[#b66dff]" />
          <span className="bg-gradient-to-r from-[#da8cff] to-[#9a55ff] bg-clip-text text-[20px] font-extrabold tracking-tight text-transparent whitespace-nowrap">
            ScreeningAI
          </span>
        </Link>

        {/* Center: Primary Navigation Links */}
        {isAuthenticated && (
          <ul className="hidden lg:flex flex-1 items-center justify-center gap-1 sm:gap-2">
            {visibleNavItems.map((item) => (
              <li key={item.to} className="flex-shrink-0">
                <NavLink
                  to={item.to}
                  end={item.end}
                  onMouseEnter={() => prefetchNavRoute(item.to)}
                  onFocus={() => prefetchNavRoute(item.to)}
                  className={({ isActive }) =>
                    cn(
                      'inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm font-medium whitespace-nowrap transition-colors',
                      isActive
                        ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300 ring-1 ring-inset ring-emerald-200/80 dark:ring-emerald-500/30 font-semibold'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100/80 dark:hover:bg-slate-800/70',
                    )
                  }
                >
                  <item.icon className="size-4 flex-shrink-0" />
                  <span>{isRecruiter && item.recruiterLabel ? item.recruiterLabel : item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        )}

        {/* Right: User Profile & Actions */}
        <div className="flex flex-shrink-0 items-center gap-2">
          {isAuthenticated ? (
            <>
              <div className="hidden sm:flex items-center gap-2 rounded-full border border-slate-200/90 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/80 pl-1.5 pr-2.5 py-1 shadow-2xs">
                <div className="size-6 flex-shrink-0 rounded-full bg-emerald-600/10 dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 flex items-center justify-center font-semibold text-[11px]">
                  {getInitials(user?.fullName, user?.email)}
                </div>
                <span className="text-sm font-medium text-slate-800 dark:text-slate-100 whitespace-nowrap">
                  {user?.fullName || user?.email}
                </span>

                {isHRManager && (
                  <span className="inline-flex flex-shrink-0 items-center gap-1 rounded-full bg-blue-50 dark:bg-blue-500/15 px-2 py-0.5 text-[11px] font-medium text-blue-700 dark:text-blue-300 ring-1 ring-inset ring-blue-200/80 dark:ring-blue-500/30 whitespace-nowrap">
                    <Shield className="size-3 flex-shrink-0" />
                    HR Manager
                  </span>
                )}
                {isRecruiter && (
                  <span className="inline-flex flex-shrink-0 items-center gap-1 rounded-full bg-emerald-50 dark:bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300 ring-1 ring-inset ring-emerald-200/80 dark:ring-emerald-500/30 whitespace-nowrap">
                    <UserCheck className="size-3 flex-shrink-0" />
                    Recruiter
                  </span>
                )}
              </div>

              <Button
                variant="ghost"
                size="sm"
                disabled={loggingOut}
                onClick={() => void handleLogout()}
                className="h-9 px-2.5 gap-1.5 text-slate-600 dark:text-slate-300 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-50/80 dark:hover:bg-rose-500/10 whitespace-nowrap"
                title="Đăng xuất"
              >
                {loggingOut ? <Spinner className="size-4" /> : <LogOut className="size-4 flex-shrink-0" />}
                <span className="hidden md:inline text-sm font-medium">Đăng xuất</span>
              </Button>
            </>
          ) : (
            <Button size="sm" asChild>
              <Link to={ROUTES.login}>Đăng nhập</Link>
            </Button>
          )}
          <ModeToggle />
        </div>
      </nav>

      {/* Secondary Horizontal Nav Row for Mobile / Tablet Viewports */}
      {isAuthenticated && (
        <div className="lg:hidden border-t border-slate-200/70 dark:border-slate-800/70 bg-slate-50/70 dark:bg-slate-900/50">
          <ul className="w-full max-w-7xl mx-auto px-4 sm:px-6 py-1.5 flex items-center gap-1.5 overflow-x-auto no-scrollbar">
            {visibleNavItems.map((item) => (
              <li key={item.to} className="flex-shrink-0">
                <NavLink
                  to={item.to}
                  end={item.end}
                  onMouseEnter={() => prefetchNavRoute(item.to)}
                  onFocus={() => prefetchNavRoute(item.to)}
                  className={({ isActive }) =>
                    cn(
                      'inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium whitespace-nowrap transition-colors',
                      isActive
                        ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300 ring-1 ring-inset ring-emerald-200/80 dark:ring-emerald-500/30 font-semibold'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100/80 dark:hover:bg-slate-800/70',
                    )
                  }
                >
                  <item.icon className="size-4 flex-shrink-0" />
                  <span>{isRecruiter && item.recruiterLabel ? item.recruiterLabel : item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      )}
    </header>
  )
}
