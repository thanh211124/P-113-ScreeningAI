import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Coins,
  Cpu,
  KeyRound,
  RefreshCw,
  TrendingUp,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  getAICostSummary,
  listAIUsageLogs,
  listOpenAIProjectKeys,
  saveOpenAIBillingConfig,
} from '@/api/admin'
import { getErrorMessage } from '@/api/api-error'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  PurpleDonutChart,
  PurpleGradientCard,
  PurplePageHeader,
  PurpleSurfaceCard,
} from '@/features/admin/components/purple-admin-ui'

function formatNum(n?: number | null): string {
  const v = Number(n ?? 0)
  return new Intl.NumberFormat('vi-VN').format(Number.isFinite(v) ? v : 0)
}

function formatUsd(n?: number | null): string {
  const v = Number(n ?? 0)
  if (!Number.isFinite(v) || v === 0) return '$ 0.0000'
  if (v < 0.01) return `$ ${v.toFixed(5)}`
  return `$ ${v.toFixed(4)}`
}

const FEATURE_PALETTE = [
  { color: '#b66dff', dotClass: 'bg-gradient-to-r from-[#da8cff] to-[#9a55ff]' },
  { color: '#fe7096', dotClass: 'bg-gradient-to-r from-[#ffbf96] to-[#fe7096]' },
  { color: '#07cdae', dotClass: 'bg-gradient-to-r from-[#84d9d2] to-[#07cdae]' },
  { color: '#3da5f4', dotClass: 'bg-gradient-to-r from-[#90caf9] to-[#047edf]' },
]

export default function AdminAICostsPage() {
  const queryClient = useQueryClient()
  const [days, setDays] = useState<number>(30)
  const [featureFilter, setFeatureFilter] = useState<string>('all')
  const [logPage, setLogPage] = useState<number>(1)

  const [keyModalOpen, setKeyModalOpen] = useState(false)
  const [adminKeyInput, setAdminKeyInput] = useState('')
  const [projectIdInput, setProjectIdInput] = useState('')
  const [apiKeyIdInput, setApiKeyIdInput] = useState('auto')
  const [syncingLive, setSyncingLive] = useState(false)

  const summaryQuery = useQuery({
    queryKey: ['admin', 'ai-costs', 'summary', days],
    queryFn: () => getAICostSummary(days, false),
  })

  const openaiKeysQuery = useQuery({
    queryKey: ['admin', 'ai-costs', 'openai-keys'],
    queryFn: listOpenAIProjectKeys,
    enabled: keyModalOpen,
  })

  const billingKeyMutation = useMutation({
    mutationFn: saveOpenAIBillingConfig,
    onSuccess: (res) => {
      if (res.synced) {
        toast.success(
          `Đã kết nối OpenAI Billing! Total spend: $${res.allTimeCostUsd.toFixed(4)}`,
        )
        setKeyModalOpen(false)
        setAdminKeyInput('')
      } else if (!res.configured) {
        toast.success('Đã ngắt kết nối OpenAI Admin Key, chuyển về bộ đếm nội bộ.')
        setKeyModalOpen(false)
      } else {
        toast.error(res.errorMessage || 'Không thể đồng bộ từ OpenAI Billing API')
      }
      void queryClient.invalidateQueries({ queryKey: ['admin', 'ai-costs'] })
      void queryClient.invalidateQueries({ queryKey: ['admin', 'overview'] })
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Lưu OpenAI Admin Key thất bại')),
  })

  async function handleForceRefresh() {
    setSyncingLive(true)
    try {
      const fresh = await getAICostSummary(days, true)
      queryClient.setQueryData(['admin', 'ai-costs', 'summary', days], fresh)
      void logsQuery.refetch()
      void queryClient.invalidateQueries({ queryKey: ['admin', 'overview'] })
      toast.success('Đã làm mới số liệu chi phí AI')
    } catch (err) {
      toast.error(getErrorMessage(err, 'Không thể làm mới số liệu'))
    } finally {
      setSyncingLive(false)
    }
  }

  const logsQuery = useQuery({
    queryKey: ['admin', 'ai-costs', 'logs', days, featureFilter, logPage],
    queryFn: () =>
      listAIUsageLogs({
        days,
        feature: featureFilter === 'all' ? undefined : featureFilter,
        page: logPage,
        size: 15,
      }),
  })

  const summary = summaryQuery.data
  const maxDailyCost = Math.max(...(summary?.dailySeries.map((d) => d.costUsd) ?? [0]), 0.0001)
  const budgetPct = Math.min(100, summary?.budgetUsagePct ?? 0)

  const totalLogPages = logsQuery.data
    ? Math.max(1, Math.ceil(logsQuery.data.total / logsQuery.data.size))
    : 1

  const featureDonutSegments =
    summary && summary.byFeature.length > 0
      ? summary.byFeature.slice(0, 4).map((f, i) => ({
          label: f.label,
          value: Math.max(f.tokens, 1),
          color: FEATURE_PALETTE[i % FEATURE_PALETTE.length].color,
          dotClass: FEATURE_PALETTE[i % FEATURE_PALETTE.length].dotClass,
        }))
      : [
          {
            label: 'Sàng lọc CV',
            value: summary?.historicalResumeTokens || 1,
            color: '#b66dff',
            dotClass: 'bg-gradient-to-r from-[#da8cff] to-[#9a55ff]',
          },
        ]

  return (
    <div className="space-y-6">
      <PurplePageHeader
        icon={Coins}
        title="Chi phí & Token AI"
        breadcrumb="AI Cost Analytics"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {summary?.openaiAdminSynced ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setApiKeyIdInput(summary.trackedApiKeyId || 'auto')
                  setKeyModalOpen(true)
                }}
                className="h-8 border-emerald-200 bg-emerald-50/70 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300"
              >
                <CheckCircle2 className="mr-1.5 size-3.5" />
                OpenAI Live · {summary.trackedApiKeyName || summary.openaiKeyHint}
              </Button>
            ) : (
              <Button
                size="sm"
                onClick={() => setKeyModalOpen(true)}
                className="h-8 border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-xs text-white shadow-sm"
              >
                <KeyRound className="mr-1.5 size-3.5" />
                Kết nối OpenAI Billing (sk-admin)
              </Button>
            )}

            <Select
              value={String(days)}
              onValueChange={(v) => {
                setDays(Number(v))
                setLogPage(1)
              }}
            >
              <SelectTrigger className="h-8 w-[145px] bg-white text-xs dark:bg-slate-900">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">7 ngày gần nhất</SelectItem>
                <SelectItem value="30">30 ngày gần nhất</SelectItem>
                <SelectItem value="90">90 ngày gần nhất</SelectItem>
              </SelectContent>
            </Select>

            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleForceRefresh()}
              disabled={summaryQuery.isFetching || syncingLive}
              className="h-8 border-purple-200 bg-white text-xs text-[#9a55ff] hover:bg-purple-50 dark:border-slate-700 dark:bg-slate-900"
            >
              <RefreshCw className={`mr-1.5 size-3.5 ${summaryQuery.isFetching || syncingLive ? 'animate-spin' : ''}`} />
              Đồng bộ
            </Button>
          </div>
        }
      />

      {summary?.openaiSyncError && (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
          <div className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" />
            <span>
              <strong>Lỗi đồng bộ OpenAI Billing:</strong> {summary.openaiSyncError}
            </span>
          </div>
          <Button variant="outline" size="sm" className="h-7 text-xs" onClick={() => setKeyModalOpen(true)}>
            Cập nhật Key
          </Button>
        </div>
      )}

      {/* 3 Signature Gradient Hero Cards */}
      {summaryQuery.isLoading ? (
        <div className="grid gap-6 md:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : summary ? (
        <div className="grid gap-6 md:grid-cols-3">
          <PurpleGradientCard
            variant="coral"
            title={
              summary.openaiAdminSynced
                ? `Chi phí OpenAI (${summary.trackedApiKeyName?.split(' ')[0] || 'P-113'})`
                : `Tổng chi phí (${days} ngày)`
            }
            value={formatUsd(summary.openaiAdminSynced ? summary.totalCostUsd : summary.totalCostUsd)}
            subtitle={
              summary.openaiAdminSynced
                ? `Tháng này: ${formatUsd(summary.currentMonthCostUsd)} · Tổng lũy kế: ${formatUsd(summary.allTimeCostUsd)}`
                : `Đã dùng ${summary.budgetUsagePct}% ngân sách $${summary.monthlyBudgetUsd}/tháng`
            }
            icon={TrendingUp}
          />
          <PurpleGradientCard
            variant="blue"
            title="Tổng Token tiêu thụ"
            value={formatNum(summary.totalTokens)}
            subtitle={`Input: ${formatNum(summary.promptTokens)} · Output: ${formatNum(summary.completionTokens)}`}
            icon={Cpu}
          />
          <PurpleGradientCard
            variant="teal"
            title="Tổng lượt gọi AI"
            value={`${formatNum(summary.totalCalls)} calls`}
            subtitle={
              summary.historicalResumeCostUsd > 0
                ? `Lịch sử CV trước đó: ${formatUsd(summary.historicalResumeCostUsd)}`
                : `Trung bình ${formatUsd(summary.avgCostPerCallUsd)} / lượt`
            }
            icon={Activity}
          />
        </div>
      ) : null}

      {/* Budget Progress Bar */}
      {summary && (
        <PurpleSurfaceCard className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-bold text-[#343a40] dark:text-slate-200">
              Định mức ngân sách tháng (${Number(summary.monthlyBudgetUsd ?? 0).toFixed(2)})
            </span>
            <span className="text-[#6c7293] dark:text-slate-400">
              {formatUsd(summary.totalCostUsd)} ({summary.budgetUsagePct}%)
            </span>
          </div>
          <div className="mt-2.5 h-2.5 w-full overflow-hidden rounded-full bg-[#f2edf3] dark:bg-slate-800">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#da8cff] via-[#b66dff] to-[#fe7096] transition-all"
              style={{ width: `${Math.max(budgetPct, summary.totalCostUsd > 0 ? 3 : 0)}%` }}
            />
          </div>
        </PurpleSurfaceCard>
      )}

      {/* Left 2/3 Daily Bar Chart + Right 1/3 Feature Donut */}
      {summary && (
        <div className="grid gap-6 lg:grid-cols-3">
          <PurpleSurfaceCard
            className="lg:col-span-2"
            title="Xu hướng Chi phí AI theo ngày"
            subtitle="Di chuột lên cột để xem chi phí chi tiết và số lượt gọi"
          >
            <div className="mt-2 flex h-56 items-end gap-2 overflow-x-auto pb-2 pt-6">
              {summary.dailySeries.map((pt) => {
                const heightPct =
                  pt.costUsd > 0 ? Math.max(10, Math.round((pt.costUsd / maxDailyCost) * 100)) : 4
                return (
                  <div
                    key={pt.date}
                    className="group relative flex h-full min-w-[16px] flex-1 flex-col items-center justify-end"
                  >
                    <div className="pointer-events-none absolute -top-7 z-10 hidden whitespace-nowrap rounded-md bg-[#343a40] px-2 py-1 text-[10px] font-medium text-white shadow-md group-hover:block">
                      {pt.date}: {formatUsd(pt.costUsd)} ({pt.calls} calls)
                    </div>
                    <div
                      className={`w-2.5 rounded-t-full transition-all ${
                        pt.costUsd > 0
                          ? 'bg-gradient-to-t from-[#9a55ff] to-[#fe7096]'
                          : 'bg-[#ebe4ee] dark:bg-slate-800'
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                    <span className="mt-2 text-[9px] text-[#9c9fa6]">{pt.date.slice(5)}</span>
                  </div>
                )
              })}
            </div>
          </PurpleSurfaceCard>

          <PurpleSurfaceCard title="Tỷ trọng theo Tính năng" subtitle="Phân bổ tiêu thụ theo tác vụ AI">
            <PurpleDonutChart segments={featureDonutSegments} />
          </PurpleSurfaceCard>
        </div>
      )}

      {/* Model Breakdown & Pricing Reference */}
      {summary && (
        <PurpleSurfaceCard
          title="Chi phí theo Model & Đơn giá tham chiếu"
          subtitle="Đơn giá ước lượng USD trên mỗi 1,000,000 Input / Output tokens"
        >
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="border-slate-100 dark:border-slate-800">
                    <TableHead>Model</TableHead>
                    <TableHead className="text-right">Calls</TableHead>
                    <TableHead className="text-right">Tokens</TableHead>
                    <TableHead className="text-right">Chi phí</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {summary.byModel.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={4} className="py-6 text-center text-xs text-muted-foreground">
                        Chưa ghi nhận lượt gọi mới trong {days} ngày qua.
                      </TableCell>
                    </TableRow>
                  ) : (
                    summary.byModel.map((m) => (
                      <TableRow key={m.model} className="border-slate-100 dark:border-slate-800">
                        <TableCell className="font-mono text-xs font-semibold text-[#9a55ff]">
                          {m.model}
                        </TableCell>
                        <TableCell className="text-right text-xs">{formatNum(m.calls)}</TableCell>
                        <TableCell className="text-right text-xs">{formatNum(m.totalTokens)}</TableCell>
                        <TableCell className="text-right font-mono text-xs font-bold">
                          {formatUsd(m.costUsd)}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {summary.pricingTable.map((p) => (
                <div
                  key={p.model}
                  className="flex items-center justify-between rounded-xl bg-[#f8f5fb] px-3.5 py-2.5 text-xs dark:bg-slate-900"
                >
                  <span className="font-mono font-semibold text-[#343a40] dark:text-slate-200">
                    {p.model}
                  </span>
                  <span className="font-mono text-[11px] text-[#9a55ff]">
                    ${p.inputPer1mUsd} / ${p.outputPer1mUsd}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </PurpleSurfaceCard>
      )}

      {/* Paginated Audit Log Table */}
      <PurpleSurfaceCard
        title={`Nhật ký gọi AI chi tiết (${logsQuery.data?.total ?? 0})`}
        subtitle="Audit log từng lần gọi LLM / Vision OCR / Embedding"
        headerRight={
          <Select
            value={featureFilter}
            onValueChange={(v) => {
              setFeatureFilter(v)
              setLogPage(1)
            }}
          >
            <SelectTrigger className="h-9 w-[200px] text-xs">
              <SelectValue placeholder="Lọc tính năng" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Tất cả tính năng</SelectItem>
              <SelectItem value="cv_screening">Sàng lọc CV</SelectItem>
              <SelectItem value="interview_plan">Sinh kế hoạch phỏng vấn</SelectItem>
              <SelectItem value="rag_embedding">Vector Embedding (RAG)</SelectItem>
              <SelectItem value="ocr_vision">OCR Vision Fallback</SelectItem>
              <SelectItem value="jd_parsing">Phân tích JD AI</SelectItem>
            </SelectContent>
          </Select>
        }
      >
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow className="border-slate-100 dark:border-slate-800">
                <TableHead>Thời gian</TableHead>
                <TableHead>Tính năng</TableHead>
                <TableHead>Model</TableHead>
                <TableHead className="text-right">Input / Output</TableHead>
                <TableHead className="text-right">Chi phí</TableHead>
                <TableHead className="text-center">Trạng thái</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {logsQuery.data?.items.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="py-10 text-center text-sm text-muted-foreground">
                    Chưa có nhật ký gọi AI nào trong khoảng thời gian đã chọn.
                  </TableCell>
                </TableRow>
              )}
              {logsQuery.data?.items.map((log) => (
                <TableRow key={log.id} className="border-slate-100 dark:border-slate-800">
                  <TableCell className="whitespace-nowrap text-xs text-[#8e94a9]">
                    {new Date(log.createdAt).toLocaleString('vi-VN')}
                  </TableCell>
                  <TableCell className="text-xs font-semibold">{log.featureLabel}</TableCell>
                  <TableCell className="font-mono text-xs text-[#9a55ff]">{log.model}</TableCell>
                  <TableCell className="text-right text-xs text-[#6c7293]">
                    {formatNum(log.promptTokens)} / {formatNum(log.completionTokens)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs font-bold">
                    {formatUsd(log.estimatedCostUsd)}
                  </TableCell>
                  <TableCell className="text-center">
                    <Badge
                      className={
                        log.status === 'success'
                          ? 'border-0 bg-gradient-to-r from-[#43d3c0] to-[#07cdae] text-white'
                          : 'border-0 bg-gradient-to-r from-[#ffbf96] to-[#fe7096] text-white'
                      }
                    >
                      {log.status}
                    </Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        {totalLogPages > 1 && (
          <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-muted-foreground dark:border-slate-800">
            <span>
              Trang {logPage} / {totalLogPages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={logPage <= 1}
                onClick={() => setLogPage((p) => Math.max(1, p - 1))}
              >
                Trước
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={logPage >= totalLogPages}
                onClick={() => setLogPage((p) => Math.min(totalLogPages, p + 1))}
              >
                Sau
              </Button>
            </div>
          </div>
        )}
      </PurpleSurfaceCard>

      {/* OpenAI Admin API Key & Per-Key Filter Modal */}
      <Dialog open={keyModalOpen} onOpenChange={setKeyModalOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Cấu hình OpenAI Billing & Lọc theo API Key</DialogTitle>
            <DialogDescription>
              Hệ thống tự động nhận diện đúng API Key đang cấu hình cho dự án <strong>P-113</strong> trong{' '}
              <code className="font-mono">Default project</code> để tách riêng chi phí khỏi các key khác.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              billingKeyMutation.mutate({
                adminApiKey: adminKeyInput.trim() || undefined,
                projectId: projectIdInput.trim() || undefined,
                apiKeyId: apiKeyIdInput,
                persistToEnv: true,
              })
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="oai-admin-key">
                OpenAI Admin API Key {summary?.openaiAdminConfigured ? '(để trống nếu giữ nguyên key cũ)' : ''}
              </Label>
              <Input
                id="oai-admin-key"
                type="password"
                required={!summary?.openaiAdminConfigured}
                value={adminKeyInput}
                onChange={(e) => setAdminKeyInput(e.target.value)}
                placeholder={summary?.openaiKeyHint || 'sk-admin-...'}
              />
            </div>

            <div className="space-y-1.5">
              <Label>Chỉ tính chi phí cho API Key</Label>
              <Select value={apiKeyIdInput} onValueChange={setApiKeyIdInput}>
                <SelectTrigger>
                  <SelectValue placeholder="Tự động nhận diện key của P-113" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="auto">
                    Tự động khớp OPENAI_API_KEY của P-113 (Khuyên dùng)
                  </SelectItem>
                  {(openaiKeysQuery.data ?? []).map((k) => (
                    <SelectItem key={k.keyId} value={k.keyId}>
                      {k.name} ({k.redactedValue}){k.matchesAppKey ? ' ★ Đang dùng' : ''}
                    </SelectItem>
                  ))}
                  <SelectItem value="all">Tất cả API Keys trong tài khoản</SelectItem>
                </SelectContent>
              </Select>
              {summary?.trackedApiKeyName && (
                <p className="text-[11px] text-emerald-600 dark:text-emerald-400">
                  Đang lọc theo: <strong>{summary.trackedApiKeyName}</strong>
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="oai-proj-id">Project ID (tùy chọn)</Label>
              <Input
                id="oai-proj-id"
                value={projectIdInput}
                onChange={(e) => setProjectIdInput(e.target.value)}
                placeholder="proj_..."
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setKeyModalOpen(false)}>
                Hủy
              </Button>
              <Button
                type="submit"
                disabled={billingKeyMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {billingKeyMutation.isPending ? 'Đang đồng bộ...' : 'Lưu & Đồng bộ ngay'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
