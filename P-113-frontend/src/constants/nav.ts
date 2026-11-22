import {
  BriefcaseBusiness,
  FileCheck2,
  MessageSquareText,
  LayoutDashboard,
  Scale,
  Settings,
  type LucideIcon,
} from 'lucide-react'
import { ROUTES } from '@/constants/routes'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
}

/** Danh mục điều hướng cho hệ thống BO-01 Screening Agent */
export const NAV_ITEMS: NavItem[] = [
  { to: ROUTES.home, label: 'Tổng quan', icon: LayoutDashboard, end: true },
  { to: ROUTES.campaigns, label: 'Đợt tuyển dụng', icon: BriefcaseBusiness },
  { to: ROUTES.screening, label: 'Shortlist & Duyệt CV', icon: FileCheck2 },
  { to: ROUTES.interviews, label: 'Phỏng vấn', icon: MessageSquareText },
  { to: ROUTES.reconciliation, label: 'Đối soát chứng từ', icon: Scale },
  { to: ROUTES.settings, label: 'Cài đặt', icon: Settings },
]
