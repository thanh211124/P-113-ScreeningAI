import type { EmailTemplate, InterviewerOption } from '@/types/interview-emails'

export const BUILTIN_EMAIL_TEMPLATES: EmailTemplate[] = [
  {
    id: 'builtin-sample-1',
    code: 'SAMPLE_1_GENERAL_VI',
    name: 'Mẫu 1 – Dành cho mọi vị trí',
    round: 'round1',
    mode: 'offline',
    locale: 'vi',
    subjectTpl: 'Thư mời phỏng vấn – {{company.name}}',
    bodyTpl:
      'Kính gửi {{candidate.name}},\n\n' +
      'Cảm ơn bạn đã quan tâm và ứng tuyển vào vị trí {{position.title}} tại {{company.name}}. Sau khi xem xét hồ sơ, chúng tôi nhận thấy bạn phù hợp với yêu cầu tuyển dụng và mong muốn mời bạn tham gia buổi phỏng vấn để trao đổi chi tiết hơn về công việc.\n\n' +
      '• Thời gian: {{interview.time_range}}\n' +
      '• Địa điểm: {{interview.location}}\n' +
      '• Người liên hệ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Vui lòng xác nhận sự tham gia của bạn bằng cách phản hồi email này trước {{interview.deadline}}. Nếu bạn có bất kỳ câu hỏi nào, đừng ngần ngại liên hệ với chúng tôi qua thông tin trên.\n\n' +
      'Rất mong được gặp bạn trong buổi phỏng vấn!\n\n' +
      'Trân trọng,\n{{hr.name}}\n{{hr.title}} · {{company.name}}\n{{hr.contact}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: true,
    isSystem: true,
  },
  {
    id: 'builtin-sample-2',
    code: 'SAMPLE_2_MULTI_VI',
    name: 'Mẫu 2 – Tuyển dụng nhiều vị trí',
    round: 'round1',
    mode: 'offline',
    locale: 'vi',
    subjectTpl: 'Mời bạn tham gia phỏng vấn – {{position.title}} tại {{company.name}}',
    bodyTpl:
      'Xin chào {{candidate.name}},\n\n' +
      'Cảm ơn bạn đã dành thời gian ứng tuyển vào vị trí {{position.title}} tại {{company.name}}! Chúng tôi đã xem xét hồ sơ của bạn và rất ấn tượng với những gì bạn có. Vì vậy, chúng tôi mong muốn có cơ hội gặp gỡ và trao đổi trực tiếp với bạn trong buổi phỏng vấn sắp tới.\n\n' +
      '• Thời gian: {{interview.time_range}}\n' +
      '• Địa điểm: {{interview.location}}\n' +
      '• Người liên hệ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Nếu thời gian trên chưa phù hợp, bạn có thể phản hồi để sắp xếp lại lịch. Hãy xác nhận sự tham gia của bạn bằng cách trả lời email này trước {{interview.deadline}}.\n\n' +
      'Chúng tôi rất mong được gặp bạn và trao đổi thêm về cơ hội hợp tác!\n\n' +
      'Trân trọng,\n{{hr.name}} · {{hr.contact}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: true,
    isSystem: true,
  },
  {
    id: 'builtin-sample-3',
    code: 'SAMPLE_3_ONLINE_VI',
    name: 'Mẫu 3 – Phỏng vấn online',
    round: 'round1',
    mode: 'online',
    locale: 'vi',
    subjectTpl: 'Thư mời phỏng vấn online – {{company.name}} – Vị trí {{position.title}}',
    bodyTpl:
      '{{candidate.name}} thân mến,\n\n' +
      'Cảm ơn bạn đã quan tâm đến cơ hội làm việc tại {{company.name}}. Chúng tôi đã xem xét hồ sơ của bạn và nhận thấy bạn là một ứng viên tiềm năng cho vị trí {{position.title}}. Vì vậy, chúng tôi rất mong được gặp bạn để trao đổi thêm về công việc cũng như định hướng phát triển của bạn tại công ty.\n\n' +
      '• Lịch phỏng vấn: {{interview.time_range}}\n' +
      '• Link phỏng vấn: {{interview.link}}\n' +
      '• Liên hệ nếu cần hỗ trợ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Vui lòng phản hồi email này trước {{interview.deadline}} để xác nhận lịch hẹn. Nếu bạn cần thay đổi thời gian, hãy cho chúng tôi biết để sắp xếp lại.\n\n' +
      'Trước buổi phỏng vấn, bạn có thể tìm hiểu thêm về công ty tại website: {{company.website}}. Chúng tôi mong sớm được gặp bạn!\n\n' +
      'Trân trọng,\n{{hr.name}} · {{hr.contact}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: true,
    isSystem: true,
  },
  {
    id: 'builtin-sample-4',
    code: 'SAMPLE_4_SENIOR_VI',
    name: 'Mẫu 4 – Vị trí cao cấp',
    round: 'round2',
    mode: 'offline',
    locale: 'vi',
    subjectTpl: 'Thư mời phỏng vấn – Vị trí {{position.title}} tại {{company.name}}',
    bodyTpl:
      'Kính gửi Anh/Chị {{candidate.name}},\n\n' +
      'Cảm ơn Anh/Chị đã quan tâm và ứng tuyển vào vị trí {{position.title}} tại {{company.name}}. Sau khi xem xét hồ sơ, chúng tôi nhận thấy Anh/Chị có những kinh nghiệm và năng lực phù hợp với yêu cầu của vị trí này. Vì vậy, chúng tôi trân trọng kính mời Anh/Chị tham dự buổi phỏng vấn để trao đổi chi tiết hơn về cơ hội hợp tác.\n\n' +
      '• Thời gian: {{interview.time_range}}\n' +
      '• Địa điểm: {{interview.location}}\n' +
      '• Liên hệ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Chúng tôi mong sớm nhận được phản hồi của Anh/Chị trước {{interview.deadline}} để xác nhận lịch hẹn. Nếu có bất kỳ yêu cầu nào liên quan đến thời gian hoặc hình thức phỏng vấn, vui lòng liên hệ với chúng tôi để được hỗ trợ.\n\n' +
      'Anh/Chị có thể tìm hiểu thêm về {{company.name}} tại website: {{company.website}}. Chúng tôi tin rằng buổi gặp gỡ sắp tới sẽ mang đến những trao đổi giá trị và cơ hội hợp tác tốt đẹp.\n\n' +
      'Trân trọng,\n{{hr.name}} · {{hr.contact}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-5',
    code: 'SAMPLE_5_INTERN_VI',
    name: 'Mẫu 5 – Tuyển thực tập sinh',
    round: 'round1',
    mode: 'offline',
    locale: 'vi',
    subjectTpl: 'Mời bạn tham gia phỏng vấn – Vị trí Thực tập sinh {{position.title}} tại {{company.name}}',
    bodyTpl:
      'Chào {{candidate.name}},\n\n' +
      'Cảm ơn bạn đã quan tâm và ứng tuyển vào vị trí Thực tập sinh {{position.title}} tại {{company.name}}! Chúng tôi đã xem xét hồ sơ và nhận thấy bạn có nhiều điểm phù hợp với vị trí này. Vì vậy, chúng mình muốn mời bạn tham gia buổi phỏng vấn để có cơ hội tìm hiểu thêm về công việc và môi trường tại {{company.name}}.\n\n' +
      '• Thời gian: {{interview.time_range}}\n' +
      '• Địa điểm: {{interview.location}}\n' +
      '• Liên hệ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Bạn vui lòng xác nhận lịch hẹn trước {{interview.deadline}} nhé. Nếu có bất kỳ khó khăn nào về thời gian, đừng ngại liên hệ với chúng mình để sắp xếp lại.\n\n' +
      'Để hiểu hơn về công ty và vị trí thực tập, bạn có thể ghé thăm website của công ty tại {{company.website}}. Mong sớm được gặp bạn để cùng trao đổi thêm!\n\n' +
      'Chúc bạn một ngày tốt lành!',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-6',
    code: 'SAMPLE_6_FLEXIBLE_VI',
    name: 'Mẫu 6 – Ứng viên đề xuất giờ phỏng vấn',
    round: 'round1',
    mode: 'online',
    locale: 'vi',
    subjectTpl: 'Mời bạn tham gia phỏng vấn – Vị trí {{position.title}} tại {{company.name}}',
    bodyTpl:
      '{{candidate.name}} thân mến,\n\n' +
      'Cảm ơn bạn đã quan tâm và ứng tuyển vào vị trí {{position.title}} tại {{company.name}}. Sau khi xem xét hồ sơ, chúng tôi nhận thấy bạn là một ứng viên tiềm năng và mong muốn mời bạn tham gia buổi phỏng vấn để trao đổi chi tiết hơn về công việc.\n\n' +
      '• Hình thức phỏng vấn: {{interview.mode}}\n' +
      '• Liên hệ khi cần hỗ trợ: {{hr.name}} · {{hr.contact}}\n\n' +
      'Để thuận tiện cho bạn, chúng tôi linh hoạt về thời gian và mong muốn sắp xếp một buổi phỏng vấn phù hợp. Bạn vui lòng đề xuất khung giờ phù hợp trong khoảng thời gian 8h–16h30 (hoặc xác nhận khung giờ dự kiến {{interview.time_range}}), chúng tôi sẽ sắp xếp và phản hồi sớm nhất có thể.\n\n' +
      'Mong nhận được phản hồi của bạn trước {{interview.deadline}}. Nếu có bất kỳ thắc mắc nào, đừng ngần ngại liên hệ với chúng tôi qua {{hr.contact}}.\n\n' +
      'Rất mong được gặp bạn trong buổi phỏng vấn sắp tới!\n\nTrân trọng.',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-7',
    code: 'SAMPLE_7_EN_STANDARD',
    name: 'Mẫu 7 – Tiếng Anh (chuẩn)',
    round: 'round1',
    mode: 'offline',
    locale: 'en',
    subjectTpl: 'Interview Invitation – {{company.name}} – {{position.title}}',
    bodyTpl:
      'Dear {{candidate.name}},\n\n' +
      'We appreciate your interest in the {{position.title}} position at {{company.name}}. After reviewing your application, we are pleased to invite you for an interview to discuss this opportunity further.\n\n' +
      'Interview Details:\n' +
      '• Date & Time: {{interview.time_range}}\n' +
      '• Location: {{interview.location}}\n' +
      '• Interviewer(s): {{interview.interviewers}}\n' +
      '• Contact for Assistance: {{hr.name}} · {{hr.contact}}\n\n' +
      'Please confirm your availability by replying to this email before {{interview.deadline}}. If you need to reschedule, let us know at your earliest convenience.\n\n' +
      'We look forward to speaking with you and learning more about your experience and career aspirations. In the meantime, feel free to explore more about our company at {{company.website}}.\n\n' +
      'Best regards,\n{{hr.name}}\n{{hr.title}} · {{company.name}}\n{{hr.contact}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-8',
    code: 'SAMPLE_8_EN_EXECUTIVE',
    name: 'Mẫu 8 – Tiếng Anh (vị trí cấp cao)',
    round: 'final',
    mode: 'offline',
    locale: 'en',
    subjectTpl: 'Interview Invitation – {{position.title}} {{company.name}}',
    bodyTpl:
      'Dear {{candidate.name}},\n\n' +
      'I hope this message finds you well. We have reviewed your impressive background and believe that your expertise aligns with our vision for the {{position.title}} role at {{company.name}}. We would be honored to invite you for a conversation with our leadership team to explore this opportunity further.\n\n' +
      'Interview Details:\n' +
      '• Date & Time: {{interview.time_range}} (flexible upon request)\n' +
      '• Location: {{interview.location}}\n' +
      '• Interviewers: {{interview.interviewers}}\n' +
      '• Point of Contact: {{hr.name}}, {{hr.contact}}\n\n' +
      'This discussion will provide an opportunity for us to share our strategic goals, learn more about your leadership philosophy, and explore how your expertise can contribute to our continued success.\n\n' +
      'Please confirm your availability by {{interview.deadline}}. If you require any adjustments, we would be happy to accommodate a time that suits you.\n\n' +
      'We look forward to the possibility of working together. In the meantime, please feel free to visit our website at {{company.website}} to learn more about us.\n\n' +
      'Best regards,\n{{company.name}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-9',
    code: 'SAMPLE_9_EN_DURATION',
    name: 'Mẫu 9 – Tiếng Anh (có thời lượng phỏng vấn)',
    round: 'round1',
    mode: 'online',
    locale: 'en',
    subjectTpl: 'Invitation for Interview – {{position.title}} at {{company.name}}',
    bodyTpl:
      'Dear {{candidate.name}},\n\n' +
      'We appreciate your interest in the {{position.title}} position at {{company.name}}. After reviewing your application, we are pleased to invite you for an interview to further discuss your qualifications and experience.\n\n' +
      'Interview Details:\n' +
      '• Location: {{interview.location}}\n' +
      '• Date & Time: {{interview.time_range}}\n' +
      '• Interviewers: {{interview.interviewers}}\n' +
      '• Duration: Approximately {{interview.duration}}\n\n' +
      'If the proposed time is not convenient, please let us know your availability, and we will do our best to accommodate.\n\n' +
      'Kindly confirm your attendance by {{interview.deadline}}. If you have any questions or require further details, feel free to reach out.\n\n' +
      'We look forward to speaking with you!\n\n' +
      'Best regards,\n{{company.name}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
  {
    id: 'builtin-sample-10',
    code: 'SAMPLE_10_EN_SLOTS',
    name: 'Mẫu 10 – Tiếng Anh (ứng viên chọn khung giờ)',
    round: 'round1',
    mode: 'online',
    locale: 'en',
    subjectTpl: 'Interview Invitation – {{position.title}} at {{company.name}}',
    bodyTpl:
      'Dear {{candidate.name}},\n\n' +
      'Thank you for your interest in the {{position.title}} position at {{company.name}}. We have reviewed your application and would like to invite you for an interview to further discuss your skills and experience.\n\n' +
      'To accommodate your schedule, please choose a suitable time or confirm the proposed slot:\n' +
      '• Date & Time: {{interview.time_range}}\n' +
      '• Format / Location: {{interview.mode}} · {{interview.location}}\n\n' +
      'Please confirm your preferred date and time by {{interview.deadline}}. If none of the suggested times work for you, let us know your availability, and we will try to arrange a suitable alternative.\n\n' +
      'If you have any questions, feel free to reach out. We look forward to speaking with you!\n\n' +
      'Best regards,\n{{company.name}}',
    scope: 'system',
    ownerId: null,
    ownerName: 'Hệ thống',
    version: 1,
    parentTemplateId: null,
    status: 'active',
    recommended: false,
    isSystem: true,
  },
]

export const DEFAULT_INTERVIEWER_OPTIONS: InterviewerOption[] = [
  { id: 'int-1', fullName: 'Tech Lead', role: 'hr_manager', department: 'Engineering', email: '' },
  { id: 'int-2', fullName: 'HR Manager', role: 'hr_manager', department: 'HR', email: '' },
  { id: 'int-3', fullName: 'Senior Engineer', role: 'recruiter', department: 'Engineering', email: '' },
  { id: 'int-4', fullName: 'Product Manager', role: 'recruiter', department: 'Product', email: '' },
]

export interface LocalInterviewDraftRecord {
  id: string
  screeningId: string
  status: 'draft' | 'sending' | 'sent' | 'failed' | 'unknown'
  version: number
  sourceTemplateId: string | null
  subject: string
  bodyText: string
  ccEmails: string[]
  overrideReason: string
  selectedRounds: ('round1' | 'round2' | 'final')[]
  roundTimes: Record<'round1' | 'round2' | 'final', { start: string; end: string }>
  slotDate: string
  mode: 'online' | 'offline'
  locationOrLink: string
  googleMapsUrl: string
  interviewers: string[]
  startUtc: string
  endUtc: string
  candidateName: string
  maskedToEmail: string
  formattedTimeRange: string
  sentAt: string | null
  lastSendError: string | null
  updatedAt: string
}

const DRAFTS_KEY = 'p113_interview_drafts_v1'
const UPLOADED_TPLS_KEY = 'p113_uploaded_email_templates_v1'

function readMap(): Record<string, LocalInterviewDraftRecord> {
  try {
    const raw = localStorage.getItem(DRAFTS_KEY)
    const parsed = raw ? JSON.parse(raw) : {}
    return typeof parsed === 'object' && parsed !== null ? parsed : {}
  } catch {
    return {}
  }
}

export function getLocalInterviewDraft(screeningId: string): LocalInterviewDraftRecord | null {
  const map = readMap()
  return map[screeningId] ?? null
}

export function saveLocalInterviewDraft(record: LocalInterviewDraftRecord): void {
  const map = readMap()
  map[record.screeningId] = record
  try {
    localStorage.setItem(DRAFTS_KEY, JSON.stringify(map))
  } catch {
    // ignore storage quota errors
  }
}

export function getLocalUploadedTemplates(): EmailTemplate[] {
  try {
    const raw = localStorage.getItem(UPLOADED_TPLS_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function saveLocalUploadedTemplate(tpl: EmailTemplate): void {
  const existing = getLocalUploadedTemplates()
  const next = [tpl, ...existing.filter((x) => x.id !== tpl.id)]
  try {
    localStorage.setItem(UPLOADED_TPLS_KEY, JSON.stringify(next))
  } catch {
    // ignore storage quota errors
  }
}
