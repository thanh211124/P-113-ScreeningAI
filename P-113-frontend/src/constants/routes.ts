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
  reconciliation: '/reconciliation',
  forgotPassword: '/forgot-password',
} as const
