import type { CampaignStatus, EmploymentType, JDSourceType, JobLevel, ScoringMode } from '@/types/api'

export const CAMPAIGN_STATUS_LABELS: Record<CampaignStatus, string> = {
  draft: 'Nháp',
  published: 'Đang tuyển',
  closed: 'Đã đóng',
  // Không còn chế độ lưu trữ — backend tự chuyển các dòng `archived` cũ về `closed`.
  archived: 'Đã đóng',
}

/** Trạng thái hiển thị trong bộ lọc danh sách (không có "Lưu trữ"). */
export const CAMPAIGN_STATUS_FILTERS: CampaignStatus[] = ['draft', 'published', 'closed']

export const SCORING_MODE_LABELS: Record<ScoringMode, string> = {
  experienced: 'Experienced',
  ojt: 'OJT / Fresher',
}

export const JOB_LEVEL_LABELS: Record<JobLevel, string> = {
  intern: 'Thực tập',
  junior: 'Junior',
  mid: 'Middle',
  senior: 'Senior',
  lead: 'Lead',
  manager: 'Manager',
}

export const EMPLOYMENT_TYPE_LABELS: Record<EmploymentType, string> = {
  full_time: 'Toàn thời gian',
  part_time: 'Bán thời gian',
  contract: 'Hợp đồng',
  remote: 'Từ xa',
}

export const JD_SOURCE_LABELS: Record<JDSourceType, string> = {
  pdf: 'PDF',
  docx: 'DOCX',
  text: 'Văn bản',
}

export const WEIGHT_LABELS: Record<string, string> = {
  skill_weight: 'Kỹ năng',
  experience_weight: 'Kinh nghiệm',
  education_weight: 'Học vấn',
  domain_weight: 'Domain / Tiềm năng',
}

/** Khớp _ALLOWED_TRANSITIONS ở backend (src/api/campaigns.py). */
export const STATUS_ACTIONS: Record<CampaignStatus, { to: CampaignStatus; label: string }[]> = {
  draft: [{ to: 'published', label: 'Mở đợt tuyển dụng' }],
  published: [{ to: 'closed', label: 'Đóng đợt' }],
  closed: [{ to: 'published', label: 'Mở lại' }],
  archived: [],
}

export const JD_ACCEPT = {
  'application/pdf': ['.pdf'],
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
  'text/plain': ['.txt'],
  'text/markdown': ['.md'],
}

export const MAX_JD_FILE_SIZE = 10 * 1024 * 1024
