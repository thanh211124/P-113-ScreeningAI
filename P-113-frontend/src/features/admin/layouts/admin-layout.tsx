import { useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'
import {
  BadgeCheck,
  ChevronRight,
  Coins,
  Database,
  Home,
  Layers,
  Menu,
  Power,
  Search,
  Users,
  X,
  type LucideIcon,
} from 'lucide-react'
import { toast } from 'sonner'
import ModeToggle from '@/components/mode-toggle'
import { Spinner } from '@/components/ui/spinner'
import { ROUTES } from '@/constants/routes'
import { useAuth } from '@/hooks/use-auth'
import { cn } from '@/lib/utils'

interface AdminSidebarItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  hasSubIndicator?: boolean
}

const ADMIN_SIDEBAR_ITEMS: AdminSidebarItem[] = [
  {
    to: ROUTES.admin,
    label: 'Dashboard',
    icon: Home,
    end: true,
  },
  {
    to: ROUTES.adminUsers,
    label: 'Quản lý User',
    icon: Users,
    hasSubIndicator: true,
  },
  {
    to: ROUTES.adminRag,
    label: 'RAG & Tài liệu',
    icon: Database,
    hasSubIndicator: true,
  },
  {
    to: ROUTES.adminAiCosts,
    label: 'Chi phí gọi AI',
    icon: Coins,
    hasSubIndicator: true,
  },
]

function getInitials(name?: string | null, email?: string | null): string {
  const src = (name || email || 'AD').trim()
  const parts = src.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
  return src.slice(0, 2).toUpperCase()
}

export default function AdminLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [desktopCollapsed, setDesktopCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [quickSearch, setQuickSearch] = useState('')
  const [loggingOut, setLoggingOut] = useState(false)

  async function handleLogout() {
    setLoggingOut(true)
    try {
      await logout()
      toast.success('Đã đăng xuất khỏi cổng Quản trị')
      void navigate(ROUTES.login, { replace: true })
    } catch {
      toast.error('Đăng xuất thất bại')
    } finally {
      setLoggingOut(false)
    }
  }

  function handleQuickSearchSubmit(e: React.FormEvent) {
    e.preventDefault()
    const q = quickSearch.trim().toLowerCase()
    if (!q) return
    if (q.includes('rag') || q.includes('jd') || q.includes('vector') || q.includes('tài liệu')) {
      void navigate(ROUTES.adminRag)
    } else if (q.includes('cost') || q.includes('token') || q.includes('ai') || q.includes('gpt')) {
      void navigate(ROUTES.adminAiCosts)
    } else {
      void navigate(ROUTES.adminUsers)
    }
  }

  const displayName = user?.fullName || 'System Admin'
  const initials = getInitials(user?.fullName, user?.email)

  const renderSidebarBody = (collapsed: boolean, isMobile = false) => (
    <div className="flex h-full flex-col bg-white text-[#3e4b5b] dark:bg-[#191c24] dark:text-slate-200">
      {/* Mobile Header inside Drawer */}
      {isMobile && (
        <div className="flex h-[70px] items-center justify-between border-b border-slate-100 px-5 dark:border-slate-800">
          <Link
            to={ROUTES.admin}
            onClick={() => setMobileOpen(false)}
            className="flex items-center gap-2.5"
          >
            <Layers className="size-6 text-[#b66dff]" />
            <span className="bg-gradient-to-r from-[#da8cff] to-[#9a55ff] bg-clip-text text-xl font-extrabold tracking-tight text-transparent">
              ScreeningAI
            </span>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            aria-label="Đóng menu"
          >
            <X className="size-5" />
          </button>
        </div>
      )}

      {/* Profile Summary Block (Exact Purple Admin style) */}
      <div
        className={cn(
          'flex items-center gap-3 px-6 py-6 transition-all',
          collapsed && !isMobile && 'justify-center px-2',
        )}
      >
        <div className="relative flex size-11 shrink-0 items-center justify-center rounded-full bg-gradient-to-tr from-[#da8cff] to-[#9a55ff] text-sm font-bold text-white shadow-sm">
          {initials}
          <span className="absolute bottom-0 right-0 size-2.5 rounded-full bg-[#1bcfb4] ring-2 ring-white dark:ring-[#191c24]" />
        </div>

        {(!collapsed || isMobile) && (
          <>
            <div className="min-w-0 flex-1">
              <div className="truncate text-[14px] font-bold text-[#343a40] dark:text-slate-100">
                {displayName}
              </div>
              <div className="truncate text-[12px] text-[#8e94a9] dark:text-slate-400">
                System Administrator
              </div>
            </div>
            <BadgeCheck className="size-4.5 shrink-0 text-[#1bcfb4]" />
          </>
        )}
      </div>

      {/* Navigation List (Label on Left, Icon on Right — Signature Purple Admin) */}
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-2">
        {ADMIN_SIDEBAR_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={() => setMobileOpen(false)}
            title={collapsed && !isMobile ? item.label : undefined}
            className={({ isActive }) =>
              cn(
                'group flex items-center rounded-lg px-4 py-3.5 text-[14px] transition-colors',
                collapsed && !isMobile ? 'justify-center px-2' : 'justify-between',
                isActive
                  ? 'bg-[#f8f5fb] font-bold text-[#9a55ff] dark:bg-[#b66dff]/10 dark:text-[#da8cff]'
                  : 'font-medium text-[#3e4b5b] hover:bg-[#fcfafd] hover:text-[#9a55ff] dark:text-slate-300 dark:hover:bg-slate-800/60',
              )
            }
          >
            {({ isActive }) =>
              collapsed && !isMobile ? (
                <item.icon
                  className={cn(
                    'size-5 transition-colors',
                    isActive ? 'text-[#b66dff]' : 'text-[#bba8bff5] group-hover:text-[#b66dff]',
                  )}
                />
              ) : (
                <>
                  <span className="truncate">{item.label}</span>
                  <div className="flex items-center gap-1.5">
                    {item.hasSubIndicator && (
                      <ChevronRight
                        className={cn(
                          'size-3.5 transition-transform',
                          isActive
                            ? 'rotate-90 text-[#b66dff]'
                            : 'text-[#c3bdbd] group-hover:text-[#b66dff]',
                        )}
                      />
                    )}
                    <item.icon
                      className={cn(
                        'size-4.5 transition-colors',
                        isActive
                          ? 'text-[#b66dff]'
                          : 'text-[#bba8bff5] group-hover:text-[#b66dff] dark:text-slate-400',
                      )}
                    />
                  </div>
                </>
              )
            }
          </NavLink>
        ))}
      </nav>
    </div>
  )

  return (
    <div className="flex min-h-screen flex-col bg-[#f2edf3] text-[#343a40] dark:bg-[#12151e] dark:text-slate-100">
      {/* Full-Width Top Navbar (Exact Purple Admin Header) */}
      <header className="sticky top-0 z-30 flex h-[70px] w-full shrink-0 items-center bg-white shadow-[0_2px_10px_rgba(0,0,0,0.03)] dark:bg-[#191c24] dark:border-b dark:border-slate-800">
        {/* Top-Left Brand Column aligned with Sidebar */}
        <div
          className={cn(
            'hidden h-full shrink-0 items-center px-6 transition-all lg:flex',
            desktopCollapsed ? 'w-[76px] justify-center px-0' : 'w-[260px]',
          )}
        >
          <Link to={ROUTES.admin} className="flex items-center gap-2.5">
            <Layers className="size-7 shrink-0 text-[#b66dff]" />
            {!desktopCollapsed && (
              <span className="bg-gradient-to-r from-[#da8cff] to-[#9a55ff] bg-clip-text text-[22px] font-extrabold tracking-tight text-transparent">
                ScreeningAI
              </span>
            )}
          </Link>
        </div>

        {/* Main Topbar Controls */}
        <div className="flex flex-1 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex flex-1 items-center gap-4">
            {/* Desktop collapse button */}
            <button
              type="button"
              onClick={() => setDesktopCollapsed((v) => !v)}
              className="hidden rounded-lg p-2 text-[#9c9fa6] hover:bg-[#f2edf3]/70 hover:text-[#9a55ff] lg:inline-flex dark:hover:bg-slate-800"
              aria-label="Thu gọn thanh bên"
            >
              <Menu className="size-5" />
            </button>

            {/* Mobile drawer button */}
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="inline-flex rounded-lg p-2 text-[#9c9fa6] hover:bg-[#f2edf3]/70 hover:text-[#9a55ff] lg:hidden dark:hover:bg-slate-800"
              aria-label="Mở menu quản trị"
            >
              <Menu className="size-5" />
            </button>

            {/* Borderless Search Input */}
            <form onSubmit={handleQuickSearchSubmit} className="hidden max-w-md flex-1 items-center gap-2.5 sm:flex">
              <Search className="size-4 shrink-0 text-[#9c9fa6]" />
              <input
                type="text"
                value={quickSearch}
                onChange={(e) => setQuickSearch(e.target.value)}
                placeholder="Tìm nhanh phân hệ (users, rag, ai cost)..."
                className="w-full bg-transparent text-[13px] text-[#495057] placeholder:text-[#9c9fa6] focus:outline-none dark:text-slate-200"
              />
            </form>
          </div>

          {/* Right Profile & Utility Icons */}
          <div className="flex items-center gap-3 sm:gap-5">
            <div className="flex items-center gap-2.5">
              <div className="flex size-8 items-center justify-center rounded-full bg-gradient-to-tr from-[#da8cff] to-[#9a55ff] text-xs font-bold text-white">
                {initials}
              </div>
              <span className="hidden text-[13px] font-semibold text-[#343a40] md:inline dark:text-slate-200">
                {displayName}
              </span>
            </div>

            <ModeToggle />

            <button
              type="button"
              disabled={loggingOut}
              onClick={() => void handleLogout()}
              title="Đăng xuất"
              className="inline-flex items-center gap-1.5 rounded-lg p-2 text-[#9c9fa6] transition-colors hover:bg-rose-50 hover:text-[#fe7096] dark:hover:bg-rose-500/10"
            >
              {loggingOut ? <Spinner className="size-4" /> : <Power className="size-4.5" />}
            </button>
          </div>
        </div>
      </header>

      {/* Body Row: Left Sidebar + Lavender Canvas */}
      <div className="flex flex-1">
        {/* Desktop Sidebar */}
        <aside
          className={cn(
            'hidden shrink-0 transition-all lg:block',
            desktopCollapsed ? 'w-[76px]' : 'w-[260px]',
          )}
        >
          <div className="sticky top-[70px] h-[calc(100vh-70px)]">
            {renderSidebarBody(desktopCollapsed, false)}
          </div>
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-slate-950/50 backdrop-blur-xs"
              onClick={() => setMobileOpen(false)}
            />
            <div className="relative z-10 w-[260px] max-w-[85vw]">
              {renderSidebarBody(false, true)}
            </div>
          </div>
        )}

        {/* Main Workspace Canvas (#f2edf3) */}
        <main className="min-w-0 flex-1 px-4 py-7 sm:px-7 lg:px-9">
          <div className="mx-auto w-full max-w-7xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
