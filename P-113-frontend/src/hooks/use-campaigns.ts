import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createCampaign,
  deleteCampaign,
  getCampaign,
  getCampaigns,
  getScoringModes,
  previewJD,
  replaceCampaignJD,
  updateCampaign,
} from '@/api/campaigns'
import { QUERY_KEYS } from '@/constants/query-keys'
import type { CampaignDetail, CampaignListParams, JDSource, UpdateCampaignInput } from '@/types/api'

export function useScoringModes() {
  return useQuery({
    queryKey: QUERY_KEYS.scoringModes,
    queryFn: getScoringModes,
    staleTime: Infinity,
  })
}

export function useCampaigns(params: CampaignListParams) {
  return useQuery({
    queryKey: QUERY_KEYS.campaignList(params),
    queryFn: () => getCampaigns(params),
    placeholderData: keepPreviousData,
  })
}

export function useCampaign(id: string | undefined) {
  return useQuery({
    queryKey: QUERY_KEYS.campaign(id ?? ''),
    queryFn: () => getCampaign(id as string),
    enabled: Boolean(id),
  })
}

export function usePreviewJD() {
  return useMutation({ mutationFn: (jd: JDSource) => previewJD(jd) })
}

/** Ghi kết quả mới vào cache chi tiết rồi làm mới danh sách. */
function useSyncCampaign() {
  const queryClient = useQueryClient()
  return (campaign: CampaignDetail) => {
    queryClient.setQueryData(QUERY_KEYS.campaign(campaign.id), campaign)
    void queryClient.invalidateQueries({ queryKey: [...QUERY_KEYS.campaigns, 'list'] })
  }
}

export function useCreateCampaign() {
  const sync = useSyncCampaign()
  return useMutation({ mutationFn: createCampaign, onSuccess: sync })
}

export function useUpdateCampaign(id: string) {
  const sync = useSyncCampaign()
  return useMutation({
    mutationFn: (input: UpdateCampaignInput) => updateCampaign(id, input),
    onSuccess: sync,
  })
}

export function useReplaceCampaignJD(id: string) {
  const sync = useSyncCampaign()
  return useMutation({
    mutationFn: (jd: JDSource) => replaceCampaignJD(id, jd),
    onSuccess: sync,
  })
}

export function useDeleteCampaign() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteCampaign,
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: QUERY_KEYS.campaign(id) })
      void queryClient.invalidateQueries({ queryKey: [...QUERY_KEYS.campaigns, 'list'] })
    },
  })
}
