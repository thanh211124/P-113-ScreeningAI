import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getInterviewPlan } from '@/api/interviews'
import { formatInterviewJobError } from '@/features/interviews/difficulty'
import { useAuth } from '@/hooks/use-auth'
import { interviewKeys } from '@/hooks/use-interviews'
import type { TrackedInterviewGeneration } from '@/contexts/interview-generation-queue-context'

interface Props {
  job: TrackedInterviewGeneration
  update: (id: string, patch: Partial<Omit<TrackedInterviewGeneration, 'id'>>) => void
  dismiss: (id: string) => void
}

export default function InterviewGenerationMonitor({ job, update, dismiss }: Props) {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const active = job.status === 'pending' || job.status === 'running'
  useEffect(() => {
    if (job.status !== 'ready') return
    const timer = window.setTimeout(() => dismiss(job.id), 5000)
    return () => window.clearTimeout(timer)
  }, [dismiss, job.id, job.status])
  const query = useQuery({
    queryKey: ['interview-generation-monitor', job.campaignId, job.screeningId, job.serverJobId],
    queryFn: () => getInterviewPlan(job.campaignId, job.screeningId),
    enabled: Boolean(user && active && job.serverJobId),
    refetchInterval: 4000,
    retry: false,
  })

  useEffect(() => {
    const remote = query.data?.job
    if (!remote || remote.id !== job.serverJobId || !active) return
    const status = remote.state === 'succeeded' ? 'ready' : remote.state
    if (status !== 'pending' && status !== 'running' && status !== 'ready' && status !== 'failed' && status !== 'cancelled') return
    const progressPercent = Math.max(job.progressPercent, status === 'pending' ? 25 : status === 'running' ? 65 : status === 'ready' ? 100 : 0)
    const errorMessage = status === 'failed' ? formatInterviewJobError(remote.errorCode) : null
    if (job.status !== status || job.errorMessage !== errorMessage || job.progressPercent !== progressPercent || job.attempts !== remote.attempts) {
      update(job.id, { status, progressPercent, errorMessage, attempts: remote.attempts })
    }
    if (status === 'ready' || status === 'failed' || status === 'cancelled') {
      void queryClient.invalidateQueries({ queryKey: interviewKeys.plan(job.campaignId, job.screeningId) })
      void queryClient.invalidateQueries({ queryKey: interviewKeys.candidates(job.campaignId) })
    }
  }, [active, job, query.data, queryClient, update])
  return null
}
