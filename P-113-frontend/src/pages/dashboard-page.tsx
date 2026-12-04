import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  ArrowRight,
  BrainCircuit,
  BriefcaseBusiness,
  CheckCircle2,
  FileCheck2,
  FileSearch,
  Layers,
  Lock,
  MailCheck,
  MessageSquareText,
  Plus,
  ScanText,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { getCampaigns } from '@/api/campaigns'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ROUTES } from '@/constants/routes'
import { useAuth } from '@/hooks/use-auth'

const WORKFLOW_STEPS = [
  {
    step: '01',
    title: 'Khởi tạo Đợt tuyển dụng & JD chuẩn',
    description:
      'Tải lên JD (PDF, DOCX hoặc văn bản). AI tự động bóc tách kỹ năng cốt lõi, kinh nghiệm, học vấn và đối chiếu với thư viện JD chuẩn (RAG).',
    icon: BriefcaseBusiness,
    accent: 'from-[#da8cff] to-[#9a55ff]',
    to: ROUTES.campaignNew,
    cta: 'Tạo đợt mới',
  },
  {
    step: '02',
    title: 'Tải CV hàng loạt & Hybrid OCR',
    description:
      'Hỗ trợ đồng thời PDF chuẩn, DOCX, PDF scan và ảnh chụp. Hệ thống tự động chạy OCR, phát hiện trùng lặp và ẩn danh PII (Blind Mode).',
    icon: ScanText,
    accent: 'from-[#3da5f4] to-[#047edf]',
    to: ROUTES.campaigns,
    cta: 'Quản lý đợt',
  },
  {
    step: '03',
    title: 'Chấm điểm AI + XAI & Duyệt HITL',
    description:
      'Agent chấm điểm 4 chiều kèm trích dẫn bằng chứng nguyên văn từ CV. Quy trình Maker-Checker đảm bảo HR Manager kiểm duyệt shortlist minh bạch.',
    icon: FileCheck2,
    accent: 'from-[#43d3c0] to-[#07cdae]',
    to: ROUTES.screening,
    cta: 'Xem sàng lọc',
  },
  {
    step: '04',
    title: 'Phỏng vấn cá nhân hóa & Email lịch .ics',
    description:
      'Ghi nhớ tiêu chí ưu tiên của từng HR Manager, sinh bộ câu hỏi phỏng vấn riêng cho từng ứng viên và gửi thư mời kèm file lịch .ics.',
    icon: MailCheck,
    accent: 'from-[#ffbf96] to-[#fe7096]',
    to: ROUTES.interviews,
    cta: 'Vào phỏng vấn',
  },
] as const

const PLATFORM_PILLARS = [
  {
    title: 'Blind Mode & Bảo mật PII',
    description:
      'Tự động che tên, email, số điện thoại và link cá nhân trong bản CV chấm điểm để loại bỏ thiên vị; chỉ giải mã thông tin liên hệ khi ứng viên vào vòng phỏng vấn và có audit log.',
    icon: Lock,
    iconBg: 'bg-purple-50 text-[#9a55ff] dark:bg-purple-500/15 dark:text-[#da8cff]',
  },
  {
    title: 'RAG & Giải thích minh bạch (XAI)',
    description:
      'Đối chiếu tiêu chuẩn vị trí qua Vector DB (pgvector), chấm điểm kèm trích dẫn nguyên văn từ CV và tự kiểm chứng chống bịa đặt thông tin.',
    icon: BrainCircuit,
    iconBg: 'bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400',
  },
  {
    title: 'Phân quyền Maker – Checker (HITL)',
    description:
      'Tách bạch vai trò Recruiter đề xuất và HR Manager chốt shortlist, lưu lại toàn bộ lịch sử chỉnh sửa điểm và lý do quyết định.',
    icon: ShieldCheck,
    iconBg: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-400',
  },
  {
    title: 'Tách biệt AI & Logic xác định',
    description:
      '100% phép tính lương Gross/Net, thuế TNCN, bảo hiểm, đối soát thời hạn chứng chỉ và kiểm tra trùng lịch phỏng vấn thực hiện bằng code xác định.',
    icon: FileSearch,
    iconBg: 'bg-rose-50 text-rose-600 dark:bg-rose-500/15 dark:text-rose-400',
  },
] as const

export default function DashboardPage() {
  const { user } = useAuth()
  const normalizedRole = user?.role?.toLowerCase()
  const isHRManager = normalizedRole === 'hr_manager'
  const isRecruiter = normalizedRole === 'recruiter'

  const campaignsQuery = useQuery({
    queryKey: ['campaigns', 'overview-summary'],
    queryFn: () => getCampaigns({ page: 1, size: 50 }),
  })

  const items = campaignsQuery.data?.items ?? []
  const totalCampaigns = campaignsQuery.data?.total ?? items.length
  const publishedCount = items.filter((c) => c.status === 'published').length
  const draftCount = items.filter((c) => c.status === 'draft').length
  const closedCount = items.filter((c) => c.status === 'closed').length

  return (
    <div className="space-y-8">
      {/* Hero Banner Giới thiệu & Thao tác nhanh */}
      <section className="relative overflow-hidden rounded-3xl border border-purple-200/70 bg-gradient-to-br from-[#16112b] via-[#211642] to-[#111827] p-7 text-white shadow-lg sm:p-9 dark:border-purple-500/20">
        {/* Decorative Glows */}
        <div className="pointer-events-none absolute -right-16 -top-16 size-64 rounded-full bg-[#b66dff]/25 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-20 left-1/3 size-60 rounded-full bg-[#07cdae]/15 blur-3xl" />

        <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl space-y-3.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-purple-200 ring-1 ring-white/15 backdrop-blur-xs">
                <Layers className="size-3.5 text-[#da8cff]" />
                ScreeningAI Platform
              </span>
              {isHRManager && (
                <Badge className="border-0 bg-blue-500/25 text-blue-200 hover:bg-blue-500/25">
                  HR Manager (Checker)
                </Badge>
              )}
              {isRecruiter && (
                <Badge className="border-0 bg-emerald-500/25 text-emerald-200 hover:bg-emerald-500/25">
                  Recruiter (Maker)
                </Badge>
              )}
            </div>

            <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
              Chào mừng trở lại, {user?.fullName || 'bạn'}!
            </h1>

            <p className="text-sm leading-relaxed text-slate-300 sm:text-[15px]">
              Nền tảng trợ lý AI tuyển dụng toàn diện — tự động đọc &amp; ẩn danh hàng loạt CV (PDF, DOCX, ảnh scan),
              chấm điểm minh bạch theo JD chuẩn, hỗ trợ duyệt Shortlist (HITL), sinh bộ câu hỏi phỏng vấn cá nhân hóa
              và gửi email mời kèm lịch <code className="rounded bg-white/10 px-1.5 py-0.5 text-xs">.ics</code>.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button
                asChild
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white shadow-md shadow-purple-600/30 hover:opacity-95"
              >
                <Link to={ROUTES.campaignNew}>
                  <Plus className="mr-1.5 size-4" />
                  Tạo đợt tuyển dụng
                </Link>
              </Button>
              <Button
                asChild
                variant="outline"
                className="border-white/20 bg-white/10 text-white hover:bg-white/20 hover:text-white"
              >
                <Link to={ROUTES.screening}>
                  <FileCheck2 className="mr-1.5 size-4" />
                  {isRecruiter ? 'Sàng lọc CV' : 'Duyệt Shortlist'}
                </Link>
              </Button>
              {isHRManager && (
                <Button
                  asChild
                  variant="ghost"
                  className="text-purple-200 hover:bg-white/10 hover:text-white"
                >
                  <Link to={ROUTES.interviews}>
                    <MessageSquareText className="mr-1.5 size-4" />
                    Không gian Phỏng vấn
                  </Link>
                </Button>
              )}
            </div>
          </div>

          {/* Mini Live Stats Summary */}
          <div className="grid shrink-0 grid-cols-2 gap-3 sm:grid-cols-4 lg:w-[320px] lg:grid-cols-2">
            <Link
              to={ROUTES.campaigns}
              className="rounded-2xl border border-white/10 bg-white/8 p-4 backdrop-blur-xs transition-colors hover:bg-white/12"
            >
              <div className="text-xs font-medium text-slate-300">Tổng đợt tuyển</div>
              <div className="mt-1.5 text-2xl font-extrabold text-white">{totalCampaigns}</div>
            </Link>
            <Link
              to={ROUTES.campaigns}
              className="rounded-2xl border border-emerald-400/20 bg-emerald-500/12 p-4 backdrop-blur-xs transition-colors hover:bg-emerald-500/20"
            >
              <div className="text-xs font-medium text-emerald-200">Đang hoạt động</div>
              <div className="mt-1.5 text-2xl font-extrabold text-emerald-300">{publishedCount}</div>
            </Link>
            <Link
              to={ROUTES.campaigns}
              className="rounded-2xl border border-amber-400/20 bg-amber-500/12 p-4 backdrop-blur-xs transition-colors hover:bg-amber-500/20"
            >
              <div className="text-xs font-medium text-amber-200">Bản nháp</div>
              <div className="mt-1.5 text-2xl font-extrabold text-amber-300">{draftCount}</div>
            </Link>
            <Link
              to={ROUTES.campaigns}
              className="rounded-2xl border border-white/10 bg-white/8 p-4 backdrop-blur-xs transition-colors hover:bg-white/12"
            >
              <div className="text-xs font-medium text-slate-300">Đã đóng</div>
              <div className="mt-1.5 text-2xl font-extrabold text-slate-200">{closedCount}</div>
            </Link>
          </div>
        </div>
      </section>

      {/* Quy trình 4 bước Tuyển dụng thông minh */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#9a55ff] dark:text-[#da8cff]">
              <Sparkles className="size-3.5" />
              Quy trình làm việc chuẩn hóa
            </div>
            <h2 className="mt-1 text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
              4 bước vận hành trên ScreeningAI
            </h2>
          </div>
          <Link
            to={ROUTES.campaigns}
            className="inline-flex items-center gap-1 text-xs font-semibold text-[#9a55ff] hover:underline dark:text-[#da8cff]"
          >
            Xem tất cả đợt tuyển dụng <ArrowRight className="size-3.5" />
          </Link>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {WORKFLOW_STEPS.map((item) => {
            const canOpenStep = !(item.to === ROUTES.interviews && isRecruiter)
            return (
              <Card
                key={item.step}
                className="group flex h-full flex-col justify-between border-slate-200/80 bg-white transition-all hover:-translate-y-0.5 hover:border-purple-300/80 hover:shadow-md dark:border-slate-800 dark:bg-slate-950/80 dark:hover:border-purple-500/40"
              >
                <CardHeader className="space-y-3 pb-3">
                  <div className="flex items-center justify-between">
                    <span
                      className={`flex size-10 items-center justify-center rounded-xl bg-gradient-to-br ${item.accent} text-white shadow-sm`}
                    >
                      <item.icon className="size-5" />
                    </span>
                    <span className="font-mono text-xs font-bold text-slate-400 dark:text-slate-500">
                      BƯỚC {item.step}
                    </span>
                  </div>
                  <CardTitle className="text-[15px] font-bold leading-snug text-slate-900 dark:text-slate-100">
                    {item.title}
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-1 flex-col justify-between gap-4 pt-0">
                  <CardDescription className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                    {item.description}
                  </CardDescription>
                  {canOpenStep ? (
                    <Link
                      to={item.to}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#9a55ff] group-hover:translate-x-0.5 transition-transform dark:text-[#da8cff]"
                    >
                      {item.cta} <ArrowRight className="size-3.5" />
                    </Link>
                  ) : (
                    <span className="text-[11px] font-medium text-slate-400">
                      Dành cho HR Manager sau khi chốt shortlist
                    </span>
                  )}
                </CardContent>
              </Card>
            )
          })}
        </div>
      </section>

      {/* Giá trị cốt lõi & Kiến trúc an toàn */}
      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
            Điểm nổi bật của nền tảng
          </h2>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Thiết kế tối ưu cho độ chính xác trích xuất, chống thiên vị và kiểm soát minh bạch trong doanh nghiệp
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {PLATFORM_PILLARS.map((pillar) => (
            <Card
              key={pillar.title}
              className="border-slate-200/80 bg-white shadow-2xs dark:border-slate-800 dark:bg-slate-950/80"
            >
              <CardContent className="flex items-start gap-4 p-5">
                <div className={`flex size-11 shrink-0 items-center justify-center rounded-xl ${pillar.iconBg}`}>
                  <pillar.icon className="size-5" />
                </div>
                <div className="space-y-1.5">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-slate-100">
                    {pillar.title}
                    <CheckCircle2 className="size-3.5 text-emerald-500" />
                  </h3>
                  <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                    {pillar.description}
                  </p>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>
    </div>
  )
}
