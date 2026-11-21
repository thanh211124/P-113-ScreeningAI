export const ROUTES = {
  home: '/dashboard',
  dashboard: '/dashboard',
  login: '/login',
  register: '/register',
  settings: '/settings',
  campaigns: '/campaigns',
  campaignNew: '/campaigns/new',
  campaignDetail: (id: string) => `/campaigns/${id}`,
  screening: '/screening',
  screeningForCampaign: (campaignId: string, stage?: string) =>
    `/screening?campaignId=${encodeURIComponent(campaignId)}${stage ? `&stage=${encodeURIComponent(stage)}` : ''}`,
  reconciliation: '/reconciliation',
  forgotPassword: '/forgot-password',
} as const
