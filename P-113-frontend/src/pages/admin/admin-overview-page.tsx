import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  ArrowRight,
  Bookmark,
  Coins,
  Database,
  Gem,
  Home,
  RefreshCw,
  TrendingUp,
  Users,
} from 'lucide-react'
import { getAICostSummary, getAdminOverview } from '@/api/admin'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ROUTES } from '@/constants/routes'
import {
  PurpleDonutChart,
  PurpleGradientCard,
  PurplePageHeader,
  PurpleSurfaceCard,
} from '@/features/admin/components/purple-admin-ui'

function formatNumber(n?: number | null): string {
  const v = Number(n ?? 0)
  return new Intl.NumberFormat('vi-VN').format(Number.isFinite(v) ? v : 0)
}

function formatUsd(n?: number | null): string {
  const v = Number(n ?? 0)
  if (!Number.isFinite(v) || v === 0) return '$ 0.0000'
  if (v < 0.01) return `$ ${v.toFixed(5)}`
  return `$ ${v.toFixed(4)}`
}

export default function AdminOverviewPage() {
  const overviewQuery = useQuery({
    queryKey: ['admin', 'overview'],
    queryFn: getAdminOverview,
  })

  const costQuery = useQuery({
    queryKey: ['admin', 'ai-costs', 'summary', 30],
    queryFn: () => getAICostSummary(30),
  })

  const data = overviewQuery.data
  const costSummary = costQuery.data

  const ragPct =
    data && data.totalRagTemplates > 0
      ? Math.round((data.embeddedRagTemplates / data.totalRagTemplates) * 100)
      : 0

  // Sample last 8 buckets from dailySeries for the Purple 3-bar grouped chart
  const rawSeries = costSummary?.dailySeries ?? []
  const chartPoints = rawSeries.slice(-8)
  const maxTokens = Math.max(...chartPoints.map((d) => d.tokens), 1)
  const maxCost = Math.max(...chartPoints.map((d) => d.costUsd), 0.0001)
  const maxCalls = Math.max(...chartPoints.map((d) => d.calls), 1)

  const roleSegments = [
    {
      label: 'Recruiter (Tuyển dụng)',
      value: data?.usersByRole?.recruiter ?? 0,
      color: '#07cdae',
      dotClass: 'bg-gradient-to-r from-[#84d9d2] to-[#07cdae]',
    },
    {
      label: 'HR Manager (Duyệt)',
      value: data?.usersByRole?.hr_manager ?? 0,
      color: '#3da5f4',
      dotClass: 'bg-gradient-to-r from-[#90caf9] to-[#047edf]',
    },
    {
      label: 'System Admin',
      value: data?.usersByRole?.admin ?? 0,
      color: '#fe7096',
      dotClass: 'bg-gradient-to-r from-[#ffbf96] to-[#fe7096]',
    },
  ]

  return (
    <div className="space-y-7">
      <PurplePageHeader
        icon={Home}
        title="Dashboard"
        breadcrumb="Overview"
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              void overviewQuery.refetch()
              void costQuery.refetch()
            }}
            disabled={overviewQuery.isFetching}
            className="h-8 border-purple-200 bg-white text-xs text-[#9a55ff] hover:bg-purple-50 dark:border-slate-700 dark:bg-slate-900 dark:text-[#da8cff]"
          >
            <RefreshCw className={`mr-1.5 size-3.5 ${overviewQuery.isFetching ? 'animate-spin' : ''}`} />
            Làm mới
          </Button>
        }
      />

      {/* Row 1: 3 Signature Purple-Template Gradient Hero Cards */}
      {overviewQuery.isLoading ? (
        <div className="grid gap-6 md:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : data ? (
        <div className="grid gap-6 md:grid-cols-3">
          <PurpleGradientCard
            variant="coral"
            title={
              data.openaiAdminSynced
                ? `Chi phí OpenAI (${data.trackedApiKeyName?.split(' ')[0] || 'P-113'})`
                : 'Chi phí gọi AI (30 ngày)'
            }
            value={formatUsd(data.openaiAdminSynced ? data.aiCostAllTimeUsd : data.aiCost30dUsd)}
            subtitle={
              data.openaiAdminSynced
                ? `30 ngày: ${formatUsd(data.aiCost30dUsd)} · ${data.trackedApiKeyName || 'OpenAI Live'}`
                : `Đã dùng ${data.budgetUsagePct}% ngân sách ($${data.monthlyBudgetUsd}/tháng)`
            }
            icon={TrendingUp}
          />
          <PurpleGradientCard
            variant="blue"
            title="Kho tài liệu RAG chuẩn"
            value={`${formatNumber(data.totalRagTemplates)} tài liệu`}
            subtitle={`Đã vector hóa ${data.embeddedRagTemplates}/${data.totalRagTemplates} (${ragPct}%)`}
            icon={Bookmark}
          />
          <PurpleGradientCard
            variant="teal"
            title="Người dùng nội bộ"
            value={`${formatNumber(data.totalUsers)} tài khoản`}
            subtitle={`${data.activeUsers} hoạt động · Đăng ký công khai: Đã tắt`}
            icon={Gem}
          />
        </div>
      ) : null}

      {/* Row 2: Left 2/3 Grouped Bar Chart + Right 1/3 Donut Chart */}
      <div className="grid gap-6 lg:grid-cols-3">
        <PurpleSurfaceCard
          className="lg:col-span-2"
          title="Thống kê Lưu lượng & Chi phí AI"
          subtitle={
            data
              ? `Tổng cộng ${formatNumber(data.totalCampaigns)} chiến dịch · ${formatNumber(data.totalResumes)} CV · ${formatNumber(data.totalScreenings)} lượt sàng lọc`
              : undefined
          }
          headerRight={
            <div className="flex flex-wrap items-center gap-4 text-xs text-[#6c7293] dark:text-slate-400">
              <span className="flex items-center gap-1.5">
                <span className="size-3 rounded-full bg-[#b66dff]" /> Tokens
              </span>
              <span className="flex items-center gap-1.5">
                <span className="size-3 rounded-full bg-[#fe7096]" /> Chi phí USD
              </span>
              <span className="flex items-center gap-1.5">
                <span className="size-3 rounded-full bg-[#3da5f4]" /> Lượt gọi AI
              </span>
            </div>
          }
        >
          <div className="mt-4 flex h-60 items-end justify-between gap-3 px-2 pt-6">
            {(chartPoints.length > 0
              ? chartPoints
              : Array.from({ length: 8 }).map((_, i) => ({
                  date: `D-${8 - i}`,
                  tokens: 0,
                  costUsd: 0,
                  calls: 0,
                }))
            ).map((pt) => {
              const hTok = pt.tokens > 0 ? Math.max(12, Math.round((pt.tokens / maxTokens) * 100)) : 8
              const hCost = pt.costUsd > 0 ? Math.max(12, Math.round((pt.costUsd / maxCost) * 100)) : 6
              const hCall = pt.calls > 0 ? Math.max(12, Math.round((pt.calls / maxCalls) * 100)) : 10
              return (
                <div
                  key={pt.date}
                  className="group relative flex h-full flex-1 flex-col items-center justify-end"
                >
                  <div className="pointer-events-none absolute -top-7 z-10 hidden whitespace-nowrap rounded-md bg-[#343a40] px-2 py-1 text-[10px] font-medium text-white shadow-md group-hover:block">
                    {pt.date}: {formatUsd(pt.costUsd)} · {formatNumber(pt.tokens)} tok · {pt.calls} calls
                  </div>
                  <div className="flex h-full items-end gap-1.5">
                    <div
                      className="w-2 rounded-t-full bg-gradient-to-t from-[#9a55ff] to-[#da8cff] transition-all"
                      style={{ height: `${hTok}%` }}
                    />
                    <div
                      className="w-2 rounded-t-full bg-gradient-to-t from-[#3da5f4] to-[#90caf9] transition-all"
                      style={{ height: `${hCall}%` }}
                    />
                    <div
                      className="w-2 rounded-t-full bg-gradient-to-t from-[#fe7096] to-[#ffbf96] transition-all"
                      style={{ height: `${hCost}%` }}
                    />
                  </div>
                  <span className="mt-3 text-[11px] font-medium uppercase text-[#9c9fa6]">
                    {pt.date.slice(5)}
                  </span>
                </div>
              )
            })}
          </div>
        </PurpleSurfaceCard>

        <PurpleSurfaceCard title="Phân bổ Vai trò Tài khoản" subtitle="Cơ cấu phân quyền RBAC nội bộ">
          <PurpleDonutChart segments={roleSegments} />
        </PurpleSurfaceCard>
      </div>

      {/* Row 3: Quick Governance Modules */}
      <div className="grid gap-6 md:grid-cols-3">
        <PurpleSurfaceCard>
          <div className="flex items-start justify-between">
            <div>
              <h3 className="text-[15px] font-bold text-[#343a40] dark:text-slate-100">
                Quản lý Người dùng
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#8e94a9] dark:text-slate-400">
                Cấp tài khoản mới thay cho đăng ký công khai, gán quyền Recruiter / HR Manager / Admin và khóa truy cập.
              </p>
            </div>
            <span className="rounded-lg bg-[#f6effb] p-2.5 text-[#9a55ff] dark:bg-[#b66dff]/15">
              <Users className="size-5" />
            </span>
          </div>
          <Link
            to={ROUTES.adminUsers}
            className="mt-5 inline-flex items-center gap-1.5 text-xs font-bold text-[#9a55ff] hover:text-[#7b3fe4]"
          >
            Đi tới Quản lý User <ArrowRight className="size-3.5" />
          </Link>
        </PurpleSurfaceCard>

        <PurpleSurfaceCard>
          <div className="flex items-start justify-between">
            <div>
              <h3 className="text-[15px] font-bold text-[#343a40] dark:text-slate-100">
                Kho RAG & Tài liệu
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#8e94a9] dark:text-slate-400">
                Tải file PDF/DOCX/MD chuẩn năng lực, tự động sinh vector embedding và kiểm thử truy xuất trực tiếp.
              </p>
            </div>
            <span className="rounded-lg bg-[#e8f6fe] p-2.5 text-[#047edf] dark:bg-blue-500/15">
              <Database className="size-5" />
            </span>
          </div>
          <Link
            to={ROUTES.adminRag}
            className="mt-5 inline-flex items-center gap-1.5 text-xs font-bold text-[#047edf] hover:underline"
          >
            Đi tới Kho RAG <ArrowRight className="size-3.5" />
          </Link>
        </PurpleSurfaceCard>

        <PurpleSurfaceCard>
          <div className="flex items-start justify-between">
            <div>
              <h3 className="text-[15px] font-bold text-[#343a40] dark:text-slate-100">
                Chi phí & Token AI
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#8e94a9] dark:text-slate-400">
                Giám sát ngân sách OpenAI, đối chiếu token theo từng tính năng / mô hình và tra cứu audit log.
              </p>
            </div>
            <span className="rounded-lg bg-[#fff0f4] p-2.5 text-[#fe7096] dark:bg-rose-500/15">
              <Coins className="size-5" />
            </span>
          </div>
          <Link
            to={ROUTES.adminAiCosts}
            className="mt-5 inline-flex items-center gap-1.5 text-xs font-bold text-[#fe7096] hover:underline"
          >
            Đi tới Chi phí AI <ArrowRight className="size-3.5" />
          </Link>
        </PurpleSurfaceCard>
      </div>
    </div>
  )
}
