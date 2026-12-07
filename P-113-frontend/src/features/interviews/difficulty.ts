import type { InterviewQuestion, PlanDifficultyMode, QuestionDifficulty } from '@/types/interviews'

export const QUESTION_DIFFICULTY_META: Record<QuestionDifficulty, { label: string; className: string }> = {
  easy: { label: 'Dễ', className: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300' },
  medium: { label: 'Vừa', className: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300' },
  hard: { label: 'Khó', className: 'border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300' },
}

export const QUESTION_CATEGORY_LABELS: Record<InterviewQuestion['category'], string> = {
  technical_depth: 'Đào sâu kỹ thuật',
  missing_skill: 'Kiểm chứng kỹ năng',
  project_probe: 'Dự án thực tế',
  timeline_verification: 'Làm rõ timeline',
  document_clarification: 'Làm rõ chứng từ',
  compensation_expectation: 'Kỳ vọng đãi ngộ',
  open_ended: 'Câu hỏi mở (HR)',
}

const JOB_ERROR_MESSAGES: Record<string, string> = {
  INTERVIEW_LLM_TIMEOUT: 'AI phản hồi quá thời gian cho phép. Vui lòng bấm "Thử tạo lại".',
  INTERVIEW_LLM_RATE_LIMITED: 'Nhà cung cấp AI đang giới hạn lượt gọi tạm thời. Hãy đợi ít giây rồi bấm "Thử tạo lại".',
  INTERVIEW_LLM_MODEL_NOT_FOUND: 'Không tìm thấy model AI cấu hình (kiểm tra biến MODEL_GENERATE / INTERVIEW_LLM_MODEL).',
  INTERVIEW_LLM_AUTH_FAILED: 'Khóa kết nối AI không hợp lệ hoặc đã hết hạn. Vui lòng báo quản trị viên kiểm tra cấu hình.',
  INTERVIEW_LLM_PAYMENT_REQUIRED: 'Tài khoản AI hết hạn mức sử dụng. Vui lòng kiểm tra hạn mức nhà cung cấp.',
  INTERVIEW_LLM_ACCESS_DENIED: 'Nhà cung cấp AI từ chối quyền truy cập model hiện tại.',
  INTERVIEW_LLM_NOT_CONFIGURED: 'Máy chủ chưa cấu hình khóa kết nối AI.',
  INTERVIEW_PLAN_SCHEMA_INVALID: 'Dữ liệu AI trả về chưa đúng định dạng chuẩn. Hãy bấm "Thử tạo lại".',
  INTERVIEW_PLAN_INVALID: 'Bộ câu hỏi AI sinh ra chưa khớp hoàn toàn trích dẫn CV/JD. Hãy bấm "Thử tạo lại".',
  INTERVIEW_WORKER_LEASE_EXHAUSTED: 'Tác vụ nền bị gián đoạn giữa chừng. Hãy bấm "Thử tạo lại".',
  INTERVIEW_PLAN_GENERATION_FAILED: 'Quá trình tạo câu hỏi gặp sự cố tạm thời. Hãy bấm "Thử tạo lại".',
}

export function formatInterviewJobError(codeOrMessage: string | null | undefined): string {
  if (!codeOrMessage) return 'Không nhận được thông tin lỗi từ máy chủ.'
  return JOB_ERROR_MESSAGES[codeOrMessage] ?? codeOrMessage
}

export const PLAN_DIFFICULTY_OPTIONS: {
  value: PlanDifficultyMode
  title: string
  tag: string
  tagClass: string
  description: string
}[] = [
  {
    value: 'progressive',
    title: 'Tăng dần (Dễ → Khó)',
    tag: 'Mặc định',
    tagClass: 'border-primary/40 bg-primary/10 text-primary',
    description: '2 câu đầu mức Dễ khởi động nền tảng, 3 câu sau mức Vừa–Khó đánh giá sâu năng lực + 1 câu đãi ngộ.',
  },
  {
    value: 'easy',
    title: 'Dễ · Nền tảng / Intern',
    tag: 'Dễ',
    tagClass: QUESTION_DIFFICULTY_META.easy.className,
    description: 'Tập trung kiến thức cốt lõi, luồng xử lý cơ bản và đồ án/dự án ứng viên đã trực tiếp triển khai.',
  },
  {
    value: 'medium',
    title: 'Vừa · Thực hành / Junior–Mid',
    tag: 'Vừa',
    tagClass: QUESTION_DIFFICULTY_META.medium.className,
    description: 'Tập trung tình huống triển khai thực tế, xử lý lỗi/ngoại lệ thường gặp, thiết kế API và cơ sở dữ liệu.',
  },
  {
    value: 'hard',
    title: 'Khó · Chuyên sâu / Senior',
    tag: 'Khó',
    tagClass: QUESTION_DIFFICULTY_META.hard.className,
    description: 'Bài toán thực chiến sâu: concurrency, tối ưu hiệu năng/truy vấn lớn, bảo mật, thiết kế hệ thống và trade-off.',
  },
]
