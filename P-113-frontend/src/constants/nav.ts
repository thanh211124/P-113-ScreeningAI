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
  /** Nhãn thay thế cho Recruiter (Maker) để phân tách rõ phạm vi công việc */
  recruiterLabel?: string
  icon: LucideIcon
  end?: boolean
  /** Nếu chỉ định, chỉ hiển thị với các vai trò nằm trong danh sách */
  roles?: ReadonlyArray<'hr_manager' | 'admin' | 'recruiter'>
}

/** Danh mục điều hướng cho hệ thống ScreeningAI */
export const NAV_ITEMS: NavItem[] = [
  { to: ROUTES.home, label: 'Tổng quan', icon: LayoutDashboard, end: true },
  { to: ROUTES.campaigns, label: 'Đợt tuyển dụng', icon: BriefcaseBusiness },
  { to: ROUTES.screening, label: 'Shortlist', recruiterLabel: 'Sàng lọc CV', icon: FileCheck2 },
  { to: ROUTES.interviews, label: 'Phỏng vấn', icon: MessageSquareText, roles: ['hr_manager', 'admin'] },
  { to: ROUTES.reconciliation, label: 'Chứng từ', icon: Scale },
  { to: ROUTES.settings, label: 'Cài đặt', icon: Settings },
]
