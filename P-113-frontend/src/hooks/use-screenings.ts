import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  bulkFinalDecisionScreenings,
  bulkProposeScreenings,
  decideDraftOverride,
  exportScreeningsFile,
  getCertificateLinks,
  getOriginalResumeFile,
  getScreeningDetail,
  getScreenings,
  proposeScreeningReview,
  runAutoShortlist,
  submitDraftOverride,
  submitFinalDecision,
  toggleShortlist,
  uploadResumesBatch,
  withdrawDraftOverride,
  type BatchUploadOptions,
} from '@/api/screenings'
import { QUERY_KEYS } from '@/constants/query-keys'
import type {
  AutoShortlistInput,
  BulkFinalDecisionInput,
  BulkProposeInput,
  DraftOverrideInput,
  FinalDecisionInput,
  OverrideDecisionInput,
  ProposeReviewInput,
  ScreeningListParams,
  ShortlistToggleInput,
} from '@/types/api'

export function useScreenings(campaignId: string, params: ScreeningListParams) {
  return useQuery({
    queryKey: QUERY_KEYS.screeningList(campaignId, params),
    queryFn: () => getScreenings(campaignId, params),
    enabled: Boolean(campaignId),
    placeholderData: keepPreviousData,
  })
}

/** Mỗi lần mở là 1 lượt truy cập PII có ghi audit ở backend → dùng mutation, không cache. */
export function useCertificateLinkUrls(campaignId: string, screeningId: string) {
  return useMutation({
    mutationFn: () => getCertificateLinks(campaignId, screeningId),
  })
}

export function useScreeningDetail(campaignId: string, screeningId: string | null, includePii = false) {
  return useQuery({
    queryKey: [...QUERY_KEYS.screeningDetail(campaignId, screeningId ?? ''), includePii ? 'pii' : 'blind'] as const,
    queryFn: () => getScreeningDetail(campaignId, screeningId as string, includePii),
    enabled: Boolean(campaignId && screeningId),
  })
}

export function useOriginalResumeFile(
  campaignId: string,
  screeningId: string | null,
  enabled: boolean,
  s3Key?: string | null,
  hitlStatus?: string | null,
) {
  const accessMode: 'redacted' | 'original' = hitlStatus === 'final_shortlisted' ? 'original' : 'redacted'
  return useQuery({
    queryKey: QUERY_KEYS.screeningOriginalFile(campaignId, screeningId ?? '', s3Key, accessMode),
    queryFn: () => getOriginalResumeFile(campaignId, screeningId as string, s3Key),
    enabled: Boolean(campaignId && screeningId && enabled),
    staleTime: 1000 * 60 * 30,
    retry: 1,
  })
}

export function useUploadResumesBatch(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ files, options }: { files: File[]; options?: BatchUploadOptions }) =>
      uploadResumesBatch(campaignId, files, options),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.campaign(campaignId) })
    },
  })
}

export function useToggleShortlist(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ screeningId, input }: { screeningId: string; input?: ShortlistToggleInput }) =>
      toggleShortlist(campaignId, screeningId, input),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useAutoShortlist(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input?: AutoShortlistInput) => runAutoShortlist(campaignId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useExportScreenings(campaignId: string) {
  return useMutation({
    mutationFn: (
      params: Omit<ScreeningListParams, 'page' | 'size'> & {
        format: 'csv' | 'xlsx'
        blindMode?: boolean
      },
    ) => exportScreeningsFile(campaignId, params),
  })
}

export function useProposeScreening(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ screeningId, input }: { screeningId: string; input: ProposeReviewInput }) =>
      proposeScreeningReview(campaignId, screeningId, input),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useBulkProposeScreenings(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: BulkProposeInput) => bulkProposeScreenings(campaignId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useSubmitDraftOverride(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ screeningId, input }: { screeningId: string; input: DraftOverrideInput }) =>
      submitDraftOverride(campaignId, screeningId, input),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useWithdrawDraftOverride(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (screeningId: string) => withdrawDraftOverride(campaignId, screeningId),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useDecideDraftOverride(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ screeningId, input }: { screeningId: string; input: OverrideDecisionInput }) =>
      decideDraftOverride(campaignId, screeningId, input),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useSubmitFinalDecision(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ screeningId, input }: { screeningId: string; input: FinalDecisionInput }) =>
      submitFinalDecision(campaignId, screeningId, input),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screeningDetail(campaignId, updated.id) })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}

export function useBulkFinalDecisionScreenings(campaignId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: BulkFinalDecisionInput) => bulkFinalDecisionScreenings(campaignId, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId) })
    },
  })
}
