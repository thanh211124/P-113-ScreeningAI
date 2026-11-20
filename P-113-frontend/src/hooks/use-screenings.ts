import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getOriginalResumeFile,
  getScreeningDetail,
  getScreenings,
  runAutoShortlist,
  toggleShortlist,
  uploadResumesBatch,
  type BatchUploadOptions,
} from '@/api/screenings'
import { QUERY_KEYS } from '@/constants/query-keys'
import type { AutoShortlistInput, ScreeningListParams, ShortlistToggleInput } from '@/types/api'

export function useScreenings(campaignId: string, params: ScreeningListParams) {
  return useQuery({
    queryKey: QUERY_KEYS.screeningList(campaignId, params),
    queryFn: () => getScreenings(campaignId, params),
    enabled: Boolean(campaignId),
    placeholderData: keepPreviousData,
  })
}

export function useScreeningDetail(campaignId: string, screeningId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.screeningDetail(campaignId, screeningId ?? ''),
    queryFn: () => getScreeningDetail(campaignId, screeningId as string),
    enabled: Boolean(campaignId && screeningId),
  })
}

export function useOriginalResumeFile(
  campaignId: string,
  screeningId: string | null,
  enabled: boolean,
  s3Key?: string | null,
) {
  return useQuery({
    queryKey: QUERY_KEYS.screeningOriginalFile(campaignId, screeningId ?? '', s3Key),
    queryFn: () => getOriginalResumeFile(campaignId, screeningId as string, s3Key),
    enabled: Boolean(campaignId && screeningId && enabled),
    staleTime: 1000 * 60 * 30, // Pre-signed URL sống 60 phút, cache 30 phút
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
      queryClient.setQueryData(QUERY_KEYS.screeningDetail(campaignId, updated.id), updated)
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
