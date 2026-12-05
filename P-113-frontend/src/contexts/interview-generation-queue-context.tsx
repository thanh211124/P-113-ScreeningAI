import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import InterviewGenerationMonitor from '@/features/interviews/interview-generation-monitor'

export type InterviewGenerationStatus = 'pending' | 'running' | 'ready' | 'failed' | 'cancelled'
export interface TrackedInterviewGeneration {
  id: string
  campaignId: string
  screeningId: string
  serverJobId?: string
  maskedCode: string
  status: InterviewGenerationStatus
  progressPercent: number
  attempts?: number
  errorMessage?: string | null
}
interface InterviewGenerationQueueValue {
  jobs: TrackedInterviewGeneration[]
  isMinimized: boolean
  track: (job: Omit<TrackedInterviewGeneration, 'id'>) => string
  update: (id: string, patch: Partial<Omit<TrackedInterviewGeneration, 'id'>>) => void
  dismiss: (id: string) => void
  dismissAll: () => void
  setMinimized: (value: boolean) => void
}
const InterviewGenerationQueueContext = createContext<InterviewGenerationQueueValue | null>(null)

export function InterviewGenerationQueueProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<TrackedInterviewGeneration[]>([])
  const [isMinimized, setMinimized] = useState(false)
  const track = useCallback((job: Omit<TrackedInterviewGeneration, 'id'>) => {
    const id = job.serverJobId ? `server-${job.serverJobId}` : `interview-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    setJobs((current) => current.some((existing) => existing.id === id || (job.serverJobId && existing.serverJobId === job.serverJobId)) ? current : [{ ...job, id }, ...current].slice(0, 8))
    setMinimized(false)
    return id
  }, [])
  const update = useCallback((id: string, patch: Partial<Omit<TrackedInterviewGeneration, 'id'>>) => setJobs((current) => current.map((job) => (job.id === id ? { ...job, ...patch } : job))), [])
  const dismiss = useCallback((id: string) => setJobs((current) => current.filter((job) => job.id !== id)), [])
  const dismissAll = useCallback(() => setJobs([]), [])
  return <InterviewGenerationQueueContext.Provider value={{ jobs, isMinimized, track, update, dismiss, dismissAll, setMinimized }}>{children}{jobs.map((job) => <InterviewGenerationMonitor key={job.id} job={job} update={update} dismiss={dismiss} />)}</InterviewGenerationQueueContext.Provider>
}
// The provider and its hook intentionally share the same private context.
// eslint-disable-next-line react-refresh/only-export-components
export function useInterviewGenerationQueue() {
  const value = useContext(InterviewGenerationQueueContext)
  if (!value) throw new Error('useInterviewGenerationQueue must be used inside InterviewGenerationQueueProvider')
  return value
}
