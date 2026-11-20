import { Badge } from '@/components/ui/badge'
import { CAMPAIGN_STATUS_LABELS } from '@/features/campaigns/campaign-labels'
import type { CampaignStatus } from '@/types/api'

const VARIANT: Record<CampaignStatus, 'default' | 'secondary' | 'outline' | 'ghost'> = {
  draft: 'secondary',
  published: 'default',
  closed: 'outline',
  archived: 'ghost',
}

export default function CampaignStatusBadge({ status }: { status: CampaignStatus }) {
  return <Badge variant={VARIANT[status]}>{CAMPAIGN_STATUS_LABELS[status]}</Badge>
}
