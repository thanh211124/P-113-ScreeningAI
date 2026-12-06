import { lazy, Suspense, type ReactNode } from 'react'
import { Skeleton } from '@/components/ui/skeleton'

const AdminLayoutLazy = lazy(() => import('@/features/admin/layouts/admin-layout'))
const AdminOverviewLazy = lazy(() => import('@/pages/admin/admin-overview-page'))
const AdminUsersLazy = lazy(() => import('@/pages/admin/admin-users-page'))
const AdminRagLazy = lazy(() => import('@/pages/admin/admin-rag-page'))
const AdminAICostsLazy = lazy(() => import('@/pages/admin/admin-ai-costs-page'))

function AdminSuspense({ children }: { children: ReactNode }) {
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
    <AdminSuspense>
      <AdminLayoutLazy />
    </AdminSuspense>
  )
}

export function AdminOverviewPage() {
  return (
    <AdminSuspense>
      <AdminOverviewLazy />
    </AdminSuspense>
  )
}

export function AdminUsersPage() {
  return (
    <AdminSuspense>
      <AdminUsersLazy />
    </AdminSuspense>
  )
}

export function AdminRagPage() {
  return (
    <AdminSuspense>
      <AdminRagLazy />
    </AdminSuspense>
  )
}

export function AdminAICostsPage() {
  return (
    <AdminSuspense>
      <AdminAICostsLazy />
    </AdminSuspense>
  )
}
