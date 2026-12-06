import { createBrowserRouter, Navigate } from 'react-router'
import AuthLayout from '@/routes/auth-layout'
import GuestGuard from '@/routes/guest-guard'
import RequireAuth from '@/routes/require-auth'
import RootLayout from '@/routes/root-layout'
import RouteErrorBoundary from '@/routes/route-error-boundary'
import {
  AdminAICostsPage,
  AdminLayout,
  AdminOverviewPage,
  AdminRagPage,
  AdminUsersPage,
} from '@/routes/lazy-pages'
import CampaignCreatePage from '@/pages/campaign-create-page'
import CampaignDetailPage from '@/pages/campaign-detail-page'
import CampaignsPage from '@/pages/campaigns-page'
import DashboardPage from '@/pages/dashboard-page'
import InterviewsPage from '@/pages/interviews-page'
import LoginPage from '@/pages/login-page'
import NotFoundPage from '@/pages/not-found-page'
import ScreeningHubPage from '@/pages/screening-hub-page'
import SettingsPage from '@/pages/settings-page'
import { ROUTES } from '@/constants/routes'

export const router = createBrowserRouter([
  // Auth Layout (Guest only — đăng ký công khai tạm ẩn, chỉ giữ đăng nhập)
  {
    element: <GuestGuard />,
    children: [
      {
        element: <AuthLayout />,
        children: [
          { path: ROUTES.login, element: <LoginPage /> },
          { path: ROUTES.register, element: <Navigate to={ROUTES.login} replace /> },
        ],
      },
    ],
  },

  // Dedicated Enterprise Admin Console (Admin role only)
  {
    element: <RequireAuth role="admin" />,
    children: [
      {
        path: '/admin',
        element: <AdminLayout />,
        errorElement: <RouteErrorBoundary />,
        children: [
          { index: true, element: <AdminOverviewPage /> },
          { path: 'users', element: <AdminUsersPage /> },
          { path: 'rag', element: <AdminRagPage /> },
          { path: 'ai-costs', element: <AdminAICostsPage /> },
        ],
      },
    ],
  },

  // Main HR / Recruiter App (Tách biệt hoàn toàn khỏi Admin — Admin tự động chuyển sang /admin)
  {
    element: <RequireAuth disallowAdmin />,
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
