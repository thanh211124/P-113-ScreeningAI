import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getInterviewPlan } from '@/api/interviews'
import { useAuth } from '@/hooks/use-auth'
import type { TrackedInterviewGeneration } from '@/contexts/interview-generation-queue-context'

interface Props {
  job: TrackedInterviewGeneration
  update: (id: string, patch: Partial<Omit<TrackedInterviewGeneration, 'id'>>) => void
}

export default function InterviewGenerationMonitor({ job, update }: Props) {
  const { user } = useAuth()
  const active = job.status === 'pending' || job.status === 'running'
  const query = useQuery({
    queryKey: ['interview-generation-monitor', job.campaignId, job.screeningId, job.serverJobId],
    queryFn: () => getInterviewPlan(job.campaignId, job.screeningId),
    enabled: Boolean(user && active && job.serverJobId),
    refetchInterval: 5000,
    retry: false,
  })

  useEffect(() => {
    const remote = query.data?.job
    if (!remote || remote.id !== job.serverJobId || !active) return
    const status = remote.state === 'succeeded' ? 'ready' : remote.state
    if (status !== 'pending' && status !== 'running' && status !== 'ready' && status !== 'failed' && status !== 'cancelled') return
    const progressPercent = status === 'pending' ? 25 : status === 'running' ? 65 : status === 'ready' ? 100 : job.progressPercent
    const errorMessage = status === 'failed' ? remote.errorCode || 'Không có mã lỗi từ máy chủ.' : null
    if (job.status !== status || job.errorMessage !== errorMessage || job.progressPercent !== progressPercent) {
      update(job.id, { status, progressPercent, errorMessage })
    }
  }, [active, job, query.data, update])
  return null
}
