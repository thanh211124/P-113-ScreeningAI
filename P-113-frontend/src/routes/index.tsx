import { createBrowserRouter, Navigate } from 'react-router'
import AuthLayout from '@/routes/auth-layout'
import GuestGuard from '@/routes/guest-guard'
import RequireAuth from '@/routes/require-auth'
import RootLayout from '@/routes/root-layout'
import RouteErrorBoundary from '@/routes/route-error-boundary'
import DashboardPage from '@/pages/dashboard-page'
import LoginPage from '@/pages/login-page'
import RegisterPage from '@/pages/register-page'
import SettingsPage from '@/pages/settings-page'
import CampaignsPage from '@/pages/campaigns-page'
import CampaignCreatePage from '@/pages/campaign-create-page'
import CampaignDetailPage from '@/pages/campaign-detail-page'
import ScreeningHubPage from '@/pages/screening-hub-page'
import InterviewsPage from '@/pages/interviews-page'
import NotFoundPage from '@/pages/not-found-page'
import { ROUTES } from '@/constants/routes'

export const router = createBrowserRouter([
  // Auth Layout (Guest only)
  {
    element: <GuestGuard />,
    children: [
      {
        element: <AuthLayout />,
        children: [
          { path: ROUTES.login, element: <LoginPage /> },
          { path: ROUTES.register, element: <RegisterPage /> },
        ],
      },
    ],
  },

  // Main App (Requires Authenticated User)
  {
    element: <RequireAuth />,
    children: [
      {
        path: '/',
        element: <RootLayout />,
        errorElement: <RouteErrorBoundary />,
        children: [
          { index: true, element: <Navigate to={ROUTES.dashboard} replace /> },
          { path: 'dashboard', element: <DashboardPage /> },
          { path: 'settings', element: <SettingsPage /> },
          { path: 'campaigns', element: <CampaignsPage /> },
          { path: 'campaigns/new', element: <CampaignCreatePage /> },
          { path: 'campaigns/:id', element: <CampaignDetailPage /> },
          { path: 'screening', element: <ScreeningHubPage /> },
          { path: 'interviews', element: <InterviewsPage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])
