import { Link, useBlocker, useSearchParams } from 'react-router'
import { useCallback, useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { BriefcaseBusiness, Lock, MessageSquareText } from 'lucide-react'
import { getInterviewPlan, getManagerPreference } from '@/api/interviews'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import InterviewWorkspace from '@/features/interviews/interview-workspace'
import { getErrorMessage } from '@/api/api-error'
import { isAdmin, isHRManager } from '@/constants/roles'
import { ROUTES } from '@/constants/routes'
import { useAuth } from '@/hooks/use-auth'
import { useCampaigns } from '@/hooks/use-campaigns'
import { interviewKeys, useInterviewCandidates } from '@/hooks/use-interviews'

export default function InterviewsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const canAccessInterviews = isHRManager(user?.role) || isAdmin(user?.role)
  const [params, setParams] = useSearchParams()
  const [isDirty, setDirty] = useState(false)
  const [search, setSearch] = useState('')
  const onDirtyChange = useCallback((dirty: boolean) => setDirty(dirty), [])
  const blocker = useBlocker(({ currentLocation, nextLocation }) => isDirty && (currentLocation.pathname !== nextLocation.pathname || currentLocation.search !== nextLocation.search))
  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm('Bạn có thay đổi chưa lưu. Bỏ thay đổi và tiếp tục?')) { queueMicrotask(() => setDirty(false)); blocker.proceed() }
    else blocker.reset()
  }, [blocker])
  useEffect(() => {
    if (!isDirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [isDirty])
  const navigate = (next: Record<string, string>) => {
    setParams(next)
  }
  const campaigns = useCampaigns({ page: 1, size: 100 })

  const requestedCampaign = params.get('campaignId') ?? ''
  const campaignId = campaigns.data?.items.some((c) => c.id === requestedCampaign) ? requestedCampaign : campaigns.data?.items[0]?.id ?? ''
  const rawPage = Number(params.get('page') ?? 1)
  const page = Number.isInteger(rawPage) && rawPage > 0 ? rawPage : 1
  const candidates = useInterviewCandidates(canAccessInterviews ? campaignId : '', page)
  const requestedScreening = params.get('screeningId') ?? ''
  const selected = requestedScreening
    ? candidates.data?.items.find((c) => c.screeningId === requestedScreening) ?? { screeningId: requestedScreening, maskedCode: 'Hồ sơ được chọn', rank: null, activeVersion: 0 }
    : candidates.data?.items[0]
  if (!canAccessInterviews) {
    return (
      <div className="mx-auto max-w-xl py-12">
        <EmptyState
          icon={<Lock className="size-6 text-amber-600" />}
          title="Chức năng chỉ dành cho HR Manager"
          description="Vai trò Recruiter chỉ thực hiện sàng lọc CV ẩn danh và đề xuất ứng viên vào Shortlist. Vòng chốt Shortlist và Chuẩn bị phỏng vấn thuộc quyền HR Manager / Admin."
        />
        <div className="mt-4 flex justify-center">
          <Button asChild>
            <Link to={ROUTES.screening}>Quay về Sàng lọc CV</Link>
          </Button>
        </div>
      </div>
    )
  }
  return <div className="space-y-5">
    <header className="flex flex-col items-start gap-4 border-b pb-4">
      <div className="space-y-1"><h1 className="text-2xl font-semibold tracking-tight">Chuẩn bị phỏng vấn</h1><p className="text-sm text-muted-foreground">Kế hoạch và câu hỏi cá nhân hóa cho ứng viên đã được HR chốt Shortlist.</p></div>
      {campaignId && <div className="flex flex-wrap items-center gap-2">
        <Select value={campaignId} onValueChange={(value) => navigate({ campaignId: value })}>
          <SelectTrigger className="h-9 w-[280px] max-w-full sm:w-[320px]" aria-label="Chọn đợt tuyển dụng"><SelectValue placeholder="Chọn đợt tuyển dụng..." /></SelectTrigger>
          <SelectContent position="popper" sideOffset={4} align="start" className="max-h-72">{campaigns.data?.items.map((campaign) => <SelectItem key={campaign.id} value={campaign.id}><span className="font-mono text-xs text-muted-foreground">{campaign.code}</span> · {campaign.name}</SelectItem>)}</SelectContent>
        </Select>
        <Button variant="outline" size="sm" className="h-9" asChild><Link to={ROUTES.screeningForCampaign(campaignId, 'shortlist')}>Về Shortlist đã chốt</Link></Button>
      </div>}
    </header>
    {campaigns.isLoading ? <Skeleton className="h-10 w-full" /> : campaigns.isError ? <ErrorState message={getErrorMessage(campaigns.error, 'Không tải được đợt tuyển dụng.')} onRetry={() => void campaigns.refetch()} /> : !campaignId ? <EmptyState icon={<BriefcaseBusiness className="size-6" />} title="Chưa có đợt tuyển dụng" description="Tạo đợt tuyển dụng và hoàn tất HR duyệt trước khi chuẩn bị phỏng vấn." /> : <>
      {candidates.isLoading ? <Skeleton className="h-72 w-full" /> : candidates.isError ? <ErrorState message={getErrorMessage(candidates.error, 'Không tải được danh sách vòng phỏng vấn.')} onRetry={() => void candidates.refetch()} /> : !selected ? <EmptyState icon={<MessageSquareText className="size-6" />} title="Chưa có hồ sơ qua Final Gate" description="Chỉ hồ sơ đã được HR Manager chốt Shortlist mới xuất hiện tại đây." /> : <div className="grid gap-5 lg:grid-cols-[230px_minmax(0,1fr)]">
        <aside className="space-y-2"><h2 className="mb-3 text-sm font-medium">Ứng viên đã duyệt ({candidates.data?.total})</h2><label className="sr-only" htmlFor="candidate-search">Tìm ứng viên trong trang này</label><input id="candidate-search" className="h-10 w-full rounded-md border bg-background px-3 text-sm" placeholder="Tìm mã ứng viên…" value={search} onChange={(event) => setSearch(event.target.value)} />{candidates.data?.items.filter((candidate) => candidate.maskedCode.toLocaleLowerCase().includes(search.toLocaleLowerCase())).map((candidate) => <Button key={candidate.screeningId} className="h-auto w-full justify-start py-3" variant={candidate.screeningId === selected.screeningId ? 'secondary' : 'outline'} onMouseEnter={() => { void queryClient.prefetchQuery({ queryKey: interviewKeys.plan(campaignId, candidate.screeningId), queryFn: () => getInterviewPlan(campaignId, candidate.screeningId) }); void queryClient.prefetchQuery({ queryKey: interviewKeys.preference(campaignId, candidate.screeningId), queryFn: () => getManagerPreference(campaignId, candidate.screeningId) }) }} onClick={() => { if (candidate.screeningId !== selected.screeningId) navigate({ campaignId, screeningId: candidate.screeningId, page: String(page) }) }}><div className="text-left"><p>{candidate.maskedCode}</p><p className="mt-1 text-xs text-muted-foreground">Hạng {candidate.rank ?? '—'} · {candidate.activeVersion > 0 ? 'Đã có kế hoạch' : 'Chưa có kế hoạch'}</p></div></Button>)}</aside>
        <InterviewWorkspace key={`${campaignId}:${selected.screeningId}`} campaignId={campaignId} screeningId={selected.screeningId} maskedCode={selected.maskedCode} isDirty={isDirty} onDirtyChange={onDirtyChange} />
      </div>}
      {(candidates.data?.total ?? 0) > 100 && <div className="flex items-center gap-3"><Button variant="outline" disabled={page <= 1} onClick={() => navigate({ campaignId, page: String(page - 1) })}>Trang trước</Button><span className="text-sm">Trang {page}</span><Button variant="outline" disabled={page * 100 >= (candidates.data?.total ?? 0)} onClick={() => navigate({ campaignId, page: String(page + 1) })}>Trang sau</Button></div>}
    </>}
  </div>
}
