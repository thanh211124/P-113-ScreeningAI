import { lazy, Suspense, type ReactNode } from 'react'
import { Skeleton } from '@/components/ui/skeleton'

const AdminLayoutLazy = lazy(() => import('@/features/admin/layouts/admin-layout'))
const AdminOverviewLazy = lazy(() => import('@/pages/admin/admin-overview-page'))
const AdminUsersLazy = lazy(() => import('@/pages/admin/admin-users-page'))
const AdminRagLazy = lazy(() => import('@/pages/admin/admin-rag-page'))
const AdminAICostsLazy = lazy(() => import('@/pages/admin/admin-ai-costs-page'))

const DashboardPageLazy = lazy(() => import('@/pages/dashboard-page'))
const SettingsPageLazy = lazy(() => import('@/pages/settings-page'))
const CampaignsPageLazy = lazy(() => import('@/pages/campaigns-page'))
const CampaignCreatePageLazy = lazy(() => import('@/pages/campaign-create-page'))
const CampaignDetailPageLazy = lazy(() => import('@/pages/campaign-detail-page'))
const ScreeningHubPageLazy = lazy(() => import('@/pages/screening-hub-page'))
const InterviewsPageLazy = lazy(() => import('@/pages/interviews-page'))

function PageSuspense({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="space-y-4 p-6">
          <Skeleton className="h-8 w-56" />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
          </div>
          <Skeleton className="h-64 w-full rounded-xl" />
        </div>
      }
    >
      {children}
    </Suspense>
  )
}

export function AdminLayout() {
  return (
    <PageSuspense>
      <AdminLayoutLazy />
    </PageSuspense>
  )
}

export function AdminOverviewPage() {
  return (
    <PageSuspense>
      <AdminOverviewLazy />
    </PageSuspense>
  )
}

export function AdminUsersPage() {
  return (
    <PageSuspense>
      <AdminUsersLazy />
    </PageSuspense>
  )
}

export function AdminRagPage() {
  return (
    <PageSuspense>
      <AdminRagLazy />
    </PageSuspense>
  )
}

export function AdminAICostsPage() {
  return (
    <PageSuspense>
      <AdminAICostsLazy />
    </PageSuspense>
  )
}

export function DashboardPage() {
  return (
    <PageSuspense>
      <DashboardPageLazy />
    </PageSuspense>
  )
}

export function SettingsPage() {
  return (
    <PageSuspense>
      <SettingsPageLazy />
    </PageSuspense>
  )
}

export function CampaignsPage() {
  return (
    <PageSuspense>
      <CampaignsPageLazy />
    </PageSuspense>
  )
}

export function CampaignCreatePage() {
  return (
    <PageSuspense>
      <CampaignCreatePageLazy />
    </PageSuspense>
  )
}

export function CampaignDetailPage() {
  return (
    <PageSuspense>
      <CampaignDetailPageLazy />
    </PageSuspense>
  )
}

export function ScreeningHubPage() {
  return (
    <PageSuspense>
      <ScreeningHubPageLazy />
    </PageSuspense>
  )
}

export function InterviewsPage() {
  return (
    <PageSuspense>
      <InterviewsPageLazy />
    </PageSuspense>
  )
}
