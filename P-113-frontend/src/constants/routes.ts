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
  interviews: '/interviews',
  interviewForScreening: (campaignId: string, screeningId: string) =>
    `/interviews?campaignId=${encodeURIComponent(campaignId)}&screeningId=${encodeURIComponent(screeningId)}`,
  screeningForCampaign: (campaignId: string, stage?: string) =>
    `/screening?campaignId=${encodeURIComponent(campaignId)}${stage ? `&stage=${encodeURIComponent(stage)}` : ''}`,
  reconciliation: '/reconciliation',
  forgotPassword: '/forgot-password',
  admin: '/admin',
  adminUsers: '/admin/users',
  adminRag: '/admin/rag',
  adminAiCosts: '/admin/ai-costs',
} as const
