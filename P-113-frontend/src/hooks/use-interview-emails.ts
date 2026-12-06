import { useQuery } from '@tanstack/react-query'
import { listEmailInterviewers, listEmailTemplates, listInterviewSlots } from '@/api/interview-emails'

export function useInterviewSlots(screeningId: string | null, enabled = true) {
  return useQuery({
    queryKey: ['interview-slots', screeningId],
    queryFn: () => listInterviewSlots(screeningId!),
    enabled: Boolean(screeningId) && enabled,
    staleTime: 60_000,
  })
}

export function useEmailTemplates(
  params?: { round?: string; mode?: string; locale?: string; scope?: string },
  enabled = true,
) {
  return useQuery({
    queryKey: ['email-templates', params ?? {}],
    queryFn: () => listEmailTemplates(params),
    enabled,
    staleTime: 60_000,
  })
}

export function useEmailInterviewers(enabled = true) {
  return useQuery({
    queryKey: ['email-interviewers'],
    queryFn: listEmailInterviewers,
    enabled,
    staleTime: 60_000,
  })
}
