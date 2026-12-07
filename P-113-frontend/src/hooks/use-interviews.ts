import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { activateInterviewDraft, generateInterviewPlan, getInterviewCandidates, getInterviewPlan, getManagerPreference, updateInterviewPlan, updateManagerPreference } from '@/api/interviews'
import type { InterviewContent, ManagerPreference, PlanDifficultyMode } from '@/types/interviews'

export const interviewKeys = {
  candidates: (campaignId: string) => ['interviews', campaignId, 'candidates'] as const,
  plan: (campaignId: string, screeningId: string) => ['interviews', campaignId, screeningId, 'plan'] as const,
  preference: (campaignId: string, screeningId: string) => ['interviews', campaignId, screeningId, 'preference'] as const,
}

export function useManagerPreference(campaignId: string, screeningId: string) {
  const client = useQueryClient()
  const queryKey = interviewKeys.preference(campaignId, screeningId)
  const preference = useQuery({ queryKey, queryFn: () => getManagerPreference(campaignId, screeningId), enabled: Boolean(campaignId && screeningId), staleTime: 60_000, retry: false })
  const save = useMutation({
    mutationFn: (value: Pick<ManagerPreference, 'priorityTopics' | 'interviewStyle' | 'evaluationFocus'>) => updateManagerPreference(campaignId, screeningId, value),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: interviewKeys.plan(campaignId, screeningId) }),
      ])
    },
  })
  return { preference, save }
}

export function useInterviewCandidates(campaignId: string, page = 1) {
  return useQuery({
    queryKey: [...interviewKeys.candidates(campaignId), page],
    queryFn: () => getInterviewCandidates(campaignId, page),
    enabled: Boolean(campaignId),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.status === 'error' ? false : 30_000),
    refetchIntervalInBackground: false,
    retry: false,
  })
}

export function useInterviewPlan(campaignId: string, screeningId: string) {
  return useQuery({
    queryKey: interviewKeys.plan(campaignId, screeningId),
    queryFn: () => getInterviewPlan(campaignId, screeningId),
    enabled: Boolean(campaignId && screeningId),
    staleTime: 60_000,
    retry: false,
    refetchIntervalInBackground: false,
    refetchInterval: (query) => {
      const state = query.state.data?.state
      const jobState = query.state.data?.job?.state
      const isActive = state === 'pending' || state === 'running' || jobState === 'pending' || jobState === 'running'
      return isActive ? 4000 : false
    },
  })
}

export function useInterviewActions(campaignId: string, screeningId: string) {
  const client = useQueryClient()
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: interviewKeys.plan(campaignId, screeningId) }),
    client.invalidateQueries({ queryKey: interviewKeys.candidates(campaignId) }),
  ])
  const generate = useMutation({
    mutationFn: (input: { mode: 'initial' | 'retry' | 'regenerate'; version: number; difficulty?: PlanDifficultyMode }) => generateInterviewPlan(campaignId, screeningId, input.mode, input.version, input.difficulty ?? 'progressive'),
    onSuccess: (updated) => {
      client.setQueryData(interviewKeys.plan(campaignId, screeningId), updated)
      return refresh()
    },
  })
  const save = useMutation({
    mutationFn: (input: { content: InterviewContent; version: number }) => updateInterviewPlan(campaignId, screeningId, input.content, input.version),
    onSuccess: (updated) => {
      client.setQueryData(interviewKeys.plan(campaignId, screeningId), updated)
      return refresh()
    },
  })
  const activate = useMutation({
    mutationFn: (input: { revisionId: string; version: number }) => activateInterviewDraft(campaignId, screeningId, input.revisionId, input.version),
    onSuccess: (updated) => {
      client.setQueryData(interviewKeys.plan(campaignId, screeningId), updated)
      return refresh()
    },
  })
  return { generate, save, activate }
}
