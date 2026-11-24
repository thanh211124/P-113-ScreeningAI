import {
  BrainCircuit,
  CheckCircle2,
  Database,
  FileCheck2,
  Lock,
  Scale,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { useAuth } from '@/hooks/use-auth'

const SYSTEM_CAPABILITIES = [
  {
    title: 'Bóc tách & Chuẩn hóa',
    value: 'ESCO / O*NET',
    description: 'Khung phân loại kỹ năng nghề nghiệp chuẩn quốc tế',
    icon: BrainCircuit,
    iconBoxClass: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-400',
  },
  {
    title: 'Phê duyệt HITL',
    value: 'Bắt buộc HITL',
    description: 'Recruiter & HR Manager duyệt shortlist & ẩn PII',
    icon: ShieldCheck,
    iconBoxClass: 'bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400',
  },
  {
    title: 'Đối soát số học',
    value: '100% Code Logic',
    description: 'Tính lương, thuế, ngân sách & đối soát 3 chiều xác định',
    icon: Scale,
    iconBoxClass: 'bg-amber-50 text-amber-600 dark:bg-amber-500/15 dark:text-amber-400',
  },
  {
    title: 'Bảo mật & Kiểm toán',
    value: 'Audit Log',
    description: 'Ghi nhật ký kiểm toán, hash BCrypt & JWT an toàn',
    icon: Lock,
    iconBoxClass: 'bg-purple-50 text-purple-600 dark:bg-purple-500/15 dark:text-purple-400',
  },
] as const

const PIPELINE_MODULES = [
  {
    title: 'Tầng Xác thực & Phân quyền (Authentication)',
    status: 'completed' as const,
    statusLabel: 'Hoàn thành',
    description:
      'Đăng ký, Đăng nhập, /me, xoay vòng Refresh Token qua HttpOnly cookie, tương thích BCrypt và JWT chuẩn doanh nghiệp.',
    icon: CheckCircle2,
  },
  {
    title: 'Cơ sở dữ liệu PostgreSQL (Neon DB Foundation)',
    status: 'completed' as const,
    statusLabel: 'Hoàn thành',
    description:
      '16 models SQLAlchemy: Candidate, Resume, Screening, HITLReview, CompensationReconciliation, DocumentReconciliation, AuditLog.',
    icon: Database,
  },
  {
    title: 'Screening Agent & Trích xuất CV/JD',
    status: 'upcoming' as const,
    statusLabel: 'Sắp triển khai',
    description:
      'LangGraph điều phối đọc CV (PDF/ảnh), embedding so khớp kỹ năng ESCO/O*NET, tính điểm và xếp hạng shortlist tự động.',
    icon: Sparkles,
  },
] as const

function formatRoleLabel(role?: string | null): string {
  const normalized = role?.toLowerCase()
  if (normalized === 'hr_manager') return 'HR Manager'
  if (normalized === 'recruiter') return 'Recruiter'
  if (normalized === 'admin') return 'Admin'
  return role || 'Chưa phân quyền'
}

export default function DashboardPage() {
  const { user } = useAuth()
  const normalizedRole = user?.role?.toLowerCase()
  const isHRManager = normalizedRole === 'hr_manager'
  const isRecruiter = normalizedRole === 'recruiter'
  const isAdmin = normalizedRole === 'admin'

  const accountRows = [
    {
      label: 'Họ và tên',
      value: user?.fullName || 'Chưa cập nhật',
      valueClass: 'font-semibold text-slate-900 dark:text-slate-100',
    },
    {
      label: 'Vai trò (Role)',
      value: formatRoleLabel(user?.role),
      valueClass: 'font-semibold text-emerald-700 dark:text-emerald-400',
    },
    {
      label: 'Email công việc',
      value: user?.email || '—',
      valueClass: 'font-mono text-xs text-slate-800 dark:text-slate-200 break-all',
    },
    {
      label: 'Mã người dùng',
      value: user?.id || '—',
      valueClass: 'font-mono text-xs text-slate-600 dark:text-slate-400 break-all',
    },
    {
      label: 'Ngày khởi tạo',
      value: user?.createdAt ? new Date(user.createdAt).toLocaleString('vi-VN') : 'Mới tạo',
      valueClass: 'text-xs font-medium text-slate-700 dark:text-slate-300',
    },
  ]

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <section className="rounded-2xl border border-slate-200/80 dark:border-slate-800 bg-gradient-to-r from-emerald-50/90 via-white to-slate-50/70 dark:from-emerald-950/30 dark:via-slate-950 dark:to-slate-900/60 p-6 shadow-xs">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
                Xin chào, {user?.fullName || 'Người dùng'}!
              </h1>
              {isHRManager && (
                <Badge
                  variant="secondary"
                  className="rounded-full bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300 border border-blue-200/80 dark:border-blue-500/30 px-2.5 py-0.5 text-xs font-medium"
                >
                  HR Manager
                </Badge>
              )}
              {isRecruiter && (
                <Badge
                  variant="secondary"
                  className="rounded-full bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300 border border-emerald-200/80 dark:border-emerald-500/30 px-2.5 py-0.5 text-xs font-medium"
                >
                  Recruiter
                </Badge>
              )}
              {isAdmin && (
                <Badge
                  variant="secondary"
                  className="rounded-full bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300 border border-amber-200/80 dark:border-amber-500/30 px-2.5 py-0.5 text-xs font-medium"
                >
                  Admin
                </Badge>
              )}
            </div>
            <p className="text-sm text-slate-600 dark:text-slate-400">
              Hệ thống AI Agent Sàng lọc &amp; Chấm điểm CV theo JD • Nền tảng Tuyển dụng Thông minh
            </p>
          </div>

          <div className="flex shrink-0 items-center">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200/80 dark:border-emerald-500/30 bg-emerald-50/90 dark:bg-emerald-500/10 px-3.5 py-1.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
              <span className="size-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>FastAPI &amp; Neon DB Connected</span>
            </div>
          </div>
        </div>
      </section>

      {/* Metrics & System Health Grid */}
      <section aria-label="Năng lực hệ thống" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {SYSTEM_CAPABILITIES.map((item) => (
          <Card
            key={item.title}
            className="h-full flex flex-col justify-between border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-950/80 shadow-xs hover:shadow-sm transition-shadow"
          >
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2.5">
              <CardTitle className="text-sm font-medium text-slate-600 dark:text-slate-300">
                {item.title}
              </CardTitle>
              <div className={`size-8 rounded-lg flex items-center justify-center shrink-0 ${item.iconBoxClass}`}>
                <item.icon className="size-4" />
              </div>
            </CardHeader>
            <CardContent className="pt-0">
              <div className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
                {item.value}
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                {item.description}
              </p>
            </CardContent>
          </Card>
        ))}
      </section>

      {/* Two-Column Overview Layout */}
      <section className="grid gap-6 lg:grid-cols-12">
        {/* Left Card: Account Information */}
        <Card className="lg:col-span-4 border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-950/80 shadow-xs flex flex-col">
          <CardHeader className="pb-4 border-b border-slate-100 dark:border-slate-800/80">
            <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <div className="size-7 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 flex items-center justify-center shrink-0">
                <Users className="size-4" />
              </div>
              <span>Thông tin tài khoản</span>
            </CardTitle>
            <CardDescription className="text-xs text-slate-500 dark:text-slate-400">
              Dữ liệu người dùng từ phiên xác thực hiện tại
            </CardDescription>
          </CardHeader>
          <CardContent className="pt-2 flex-1">
            <dl className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {accountRows.map((row) => (
                <div key={row.label} className="py-3 flex flex-col gap-1">
                  <dt className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {row.label}
                  </dt>
                  <dd className={`text-sm ${row.valueClass}`}>{row.value}</dd>
                </div>
              ))}
            </dl>
          </CardContent>
        </Card>

        {/* Right Card: Recruitment Pipeline & System Status */}
        <Card className="lg:col-span-8 border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-950/80 shadow-xs flex flex-col">
          <CardHeader className="pb-4 border-b border-slate-100 dark:border-slate-800/80">
            <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <div className="size-7 rounded-lg bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
                <FileCheck2 className="size-4" />
              </div>
              <span>Tiến trình Xử lý &amp; Hệ thống Tuyển dụng</span>
            </CardTitle>
            <CardDescription className="text-xs text-slate-500 dark:text-slate-400">
              Trạng thái vận hành các phân hệ cốt lõi trong quy trình sàng lọc AI
            </CardDescription>
          </CardHeader>
          <CardContent className="pt-5 space-y-3.5 flex-1">
            {PIPELINE_MODULES.map((mod) => {
              const isCompleted = mod.status === 'completed'
              return (
                <div
                  key={mod.title}
                  className={
                    isCompleted
                      ? 'flex items-start gap-3.5 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-900/50 p-4 transition-colors hover:border-slate-300/80 dark:hover:border-slate-700'
                      : 'flex items-start gap-3.5 rounded-xl border border-dashed border-amber-300/80 dark:border-amber-500/30 bg-amber-50/30 dark:bg-amber-950/10 p-4'
                  }
                >
                  <div
                    className={
                      isCompleted
                        ? 'mt-0.5 size-8 rounded-lg bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0'
                        : 'mt-0.5 size-8 rounded-lg bg-amber-50 dark:bg-amber-500/15 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0'
                    }
                  >
                    <mod.icon className="size-4" />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                        {mod.title}
                      </h3>
                      <span
                        className={
                          isCompleted
                            ? 'inline-flex items-center rounded-full bg-emerald-50 dark:bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300 ring-1 ring-inset ring-emerald-200/80 dark:ring-emerald-500/30 whitespace-nowrap'
                            : 'inline-flex items-center rounded-full bg-amber-50 dark:bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300 ring-1 ring-inset ring-amber-200/80 dark:ring-amber-500/30 whitespace-nowrap'
                        }
                      >
                        {mod.statusLabel}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      {mod.description}
                    </p>
                  </div>
                </div>
              )
            })}
          </CardContent>
        </Card>
      </section>
    </div>
  )
}
