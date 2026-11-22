import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { activateInterviewDraft, generateInterviewPlan, getInterviewCandidates, getInterviewPlan, updateInterviewPlan } from '@/api/interviews'
import type { InterviewContent } from '@/types/interviews'

export const interviewKeys = {
  candidates: (campaignId: string) => ['interviews', campaignId, 'candidates'] as const,
  plan: (campaignId: string, screeningId: string) => ['interviews', campaignId, screeningId, 'plan'] as const,
}

export function useInterviewCandidates(campaignId: string, page = 1) {
  return useQuery({ queryKey: [...interviewKeys.candidates(campaignId), page], queryFn: () => getInterviewCandidates(campaignId, page), enabled: Boolean(campaignId), refetchInterval: 15000, retry: false })
}

export function useInterviewPlan(campaignId: string, screeningId: string) {
  return useQuery({ queryKey: interviewKeys.plan(campaignId, screeningId), queryFn: () => getInterviewPlan(campaignId, screeningId), enabled: Boolean(campaignId && screeningId), retry: false, refetchInterval: 5000 })
}

export function useInterviewActions(campaignId: string, screeningId: string) {
  const client = useQueryClient()
  const refresh = () => client.invalidateQueries({ queryKey: interviewKeys.plan(campaignId, screeningId) })
  const generate = useMutation({ mutationFn: (input: { mode: 'initial' | 'retry' | 'regenerate'; version: number }) => generateInterviewPlan(campaignId, screeningId, input.mode, input.version), onSuccess: refresh })
  const save = useMutation({ mutationFn: (input: { content: InterviewContent; version: number }) => updateInterviewPlan(campaignId, screeningId, input.content, input.version), onSuccess: refresh })
  const activate = useMutation({ mutationFn: (input: { revisionId: string; version: number }) => activateInterviewDraft(campaignId, screeningId, input.revisionId, input.version), onSuccess: refresh })
  return { generate, save, activate }
}
