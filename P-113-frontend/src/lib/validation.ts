import { z } from 'zod'

export const managerPreferenceSchema = z.object({
  topicsText: z.string().max(807).transform((value) => value.split('\n').map((item) => item.trim()).filter(Boolean)).pipe(
    z.array(z.string().min(1).max(100)).max(8),
  ),
  interviewStyle: z.string().trim().max(500),
  evaluationFocus: z.string().trim().max(500),
})

// US-21: schemas owned by the interview feature, shared through the existing form boundary.
export const interviewPlanSchema = z.object({
  durationMinutes: z.coerce
    .number({ invalid_type_error: 'Thời lượng phải là số hợp lệ.' })
    .min(15, 'Thời lượng tối thiểu 15 phút.')
    .max(180, 'Thời lượng tối đa 180 phút.'),
  agenda: z.array(z.object({
    title: z.string().trim().min(1, 'Nhập tên phần lịch trình.').max(200, 'Tên phần tối đa 200 ký tự.'),
    durationMinutes: z.coerce
      .number({ invalid_type_error: 'Số phút phải là số hợp lệ.' })
      .min(1, 'Mỗi phần tối thiểu 1 phút.')
      .max(180, 'Mỗi phần tối đa 180 phút.'),
  })).min(1, 'Cần ít nhất 1 phần trong lịch trình.').max(12, 'Tối đa 12 phần trong lịch trình.'),
  notes: z.string().max(5000, 'Ghi chú tối đa 5000 ký tự.'),
  questions: z.array(z.object({
    id: z.string().nullable().optional(),
    category: z.enum(['technical_depth', 'missing_skill', 'timeline_verification', 'document_clarification', 'project_probe', 'compensation_expectation', 'open_ended']),
    difficulty: z.enum(['easy', 'medium', 'hard']).nullable().optional(),
    questionText: z.string().trim().min(10, 'Câu hỏi cần ít nhất 10 ký tự.').max(3000, 'Câu hỏi tối đa 3000 ký tự.'),
    rationale: z.string().trim().min(5, 'Lý do hỏi cần ít nhất 5 ký tự.').max(2000, 'Lý do hỏi tối đa 2000 ký tự.'),
    targetSkillOrGap: z.string().trim().min(1, 'Vui lòng nhập trọng tâm câu hỏi.').max(100, 'Trọng tâm tối đa 100 ký tự.'),
    contextCitation: z.string().max(3000, 'Trích dẫn tối đa 3000 ký tự.').nullable(),
    citationSource: z.enum(['cv', 'jd', 'none']),
    evaluationRubric: z.object({
      poor: z.string().trim().min(3, 'Mức Chưa đạt cần ít nhất 3 ký tự.').max(2000, 'Tối đa 2000 ký tự.'),
      acceptable: z.string().trim().min(3, 'Mức Đạt cần ít nhất 3 ký tự.').max(2000, 'Tối đa 2000 ký tự.'),
      excellent: z.string().trim().min(3, 'Mức Tốt cần ít nhất 3 ký tự.').max(2000, 'Tối đa 2000 ký tự.'),
    }),
    orderIndex: z.number().int().min(0).max(7),
  })).min(5, 'Cần ít nhất 5 câu hỏi.').max(8, 'Tối đa 8 câu hỏi.'),
}).superRefine((data, context) => {
  if (data.agenda.reduce((sum, block) => sum + block.durationMinutes, 0) !== data.durationMinutes) {
    context.addIssue({ code: z.ZodIssueCode.custom, path: ['agenda'], message: 'Tổng thời lượng lịch trình phải bằng thời lượng buổi phỏng vấn.' })
  }
  const seen = new Map<string, number>()
  data.questions.forEach((question, index) => {
    const normalizedQuestion = question.questionText.trim().toLocaleLowerCase().replace(/\s+/g, ' ')
    if (seen.has(normalizedQuestion)) {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['questions', index, 'questionText'],
        message: `Nội dung trùng với câu ${seen.get(normalizedQuestion)! + 1}.`,
      })
    } else {
      seen.set(normalizedQuestion, index)
    }
    const citation = (question.contextCitation ?? '').trim()
    if (question.citationSource === 'none') {
      if (citation) {
        context.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['questions', index, 'contextCitation'],
          message: 'Đã chọn "Không cần trích dẫn" thì để trống ô trích dẫn, hoặc đổi nguồn sang CV/JD.',
        })
      }
    } else if (!citation) {
      context.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['questions', index, 'contextCitation'],
        message: `Đã chọn nguồn ${question.citationSource.toUpperCase()} thì hãy chọn/nhập trích dẫn, hoặc đổi sang "Không cần trích dẫn".`,
      })
    }
  })
})

export const interviewCompensationSchema = z.object({
  direction: z.enum(['gross_to_net', 'net_to_gross']),
  amount: z.string().min(1, 'Nhập số tiền.').refine((s) => Number.isFinite(Number(s)) && Number(s) >= 0, 'Số tiền không hợp lệ.'),
  insuranceSalary: z.string().min(1).refine((s) => Number.isFinite(Number(s)) && Number(s) > 0, 'Nhập lương đóng bảo hiểm hợp lệ.'),
  region: z.coerce.number().int().min(1).max(4), dependents: z.coerce.number().int().min(0).max(50),
  calculationDate: z.string().min(1, 'Chọn ngày áp dụng.'),
})

export const loginSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, 'Email là bắt buộc')
    .email('Email không hợp lệ')
    .max(150, 'Email tối đa 150 ký tự'),
  password: z
    .string()
    .min(1, 'Mật khẩu là bắt buộc')
    .min(6, 'Mật khẩu tối thiểu 6 ký tự')
    .max(100, 'Mật khẩu tối đa 100 ký tự'),
})

export const signupSchema = z
  .object({
    fullName: z
      .string()
      .trim()
      .min(1, 'Họ và tên là bắt buộc')
      .max(150, 'Họ tên tối đa 150 ký tự'),
    email: z
      .string()
      .trim()
      .min(1, 'Email là bắt buộc')
      .email('Email không hợp lệ')
      .max(150, 'Email tối đa 150 ký tự'),
    password: z
      .string()
      .min(1, 'Mật khẩu là bắt buộc')
      .min(6, 'Mật khẩu tối thiểu 6 ký tự')
      .max(100, 'Mật khẩu tối đa 100 ký tự'),
    confirmPassword: z.string().min(1, 'Xác nhận mật khẩu là bắt buộc'),
  })
  .refine((data) => data.password === data.confirmPassword, {
    message: 'Mật khẩu xác nhận không khớp',
    path: ['confirmPassword'],
  })

// ----------------------------------------------------------------------------
// UC-02 — Đợt tuyển dụng
// ----------------------------------------------------------------------------

const campaignInfoShape = {
  name: z.string().trim().min(1, 'Tên đợt tuyển dụng là bắt buộc').max(255, 'Tên tối đa 255 ký tự'),
  description: z.string().trim().max(5000, 'Mô tả tối đa 5000 ký tự'),
  startDate: z.string(),
  endDate: z.string(),
}

function endAfterStart(data: { startDate: string; endDate: string }) {
  return !data.startDate || !data.endDate || data.endDate >= data.startDate
}

const dateRangeError = { message: 'Ngày kết thúc phải sau hoặc bằng ngày bắt đầu', path: ['endDate'] }

export const campaignInfoSchema = z.object(campaignInfoShape).refine(endAfterStart, dateRangeError)

export const createCampaignSchema = z
  .object({
    ...campaignInfoShape,
    department: z.string().trim().max(100, 'Phòng ban tối đa 100 ký tự'),
    scoringMode: z.enum(['experienced', 'ojt'], {
      required_error: 'Vui lòng chọn chế độ chấm điểm',
      invalid_type_error: 'Vui lòng chọn chế độ chấm điểm',
    }),
  })
  .refine(endAfterStart, dateRangeError)

// Recruiter chỉnh tiêu chí đã bóc tách (HITL). Ô số giữ dạng chuỗi để cho phép để trống.
export const parseYears = (v: string) => Number(v.trim().replace(',', '.'))
export const parseMoney = (v: string) => Number(v.replace(/[.,\s]/g, ''))

const optionalNumber = (parse: (v: string) => number, max: number, message: string) =>
  z
    .string()
    .trim()
    .refine((v) => v === '' || (Number.isFinite(parse(v)) && parse(v) >= 0 && parse(v) <= max), message)

/** Tiêu chí chấm Vòng 1 (4 nhóm). Lương/quyền lợi thuộc Vòng 2 — không sửa ở đây. */
export const jdCriteriaSchema = z
  .object({
    title: z.string().trim().min(1, 'Chức danh là bắt buộc').max(255, 'Chức danh tối đa 255 ký tự'),
    department: z.string().trim().min(1, 'Phòng ban là bắt buộc').max(100, 'Phòng ban tối đa 100 ký tự'),
    level: z.enum(['intern', 'junior', 'mid', 'senior', 'lead', 'manager']),
    employmentType: z.enum(['full_time', 'part_time', 'contract', 'remote']),
    summary: z.string().trim().max(1000, 'Tóm tắt tối đa 1000 ký tự'),
    // 2. Kinh nghiệm & Dự án
    experienceYearsMin: optionalNumber(parseYears, 40, 'Số năm từ 0 đến 40'),
    experienceYearsMax: optionalNumber(parseYears, 40, 'Số năm từ 0 đến 40'),
    experienceField: z.string().trim().max(100, 'Lĩnh vực kinh nghiệm tối đa 100 ký tự'),
    projectRequirements: z.string(),
    // 3. Học vấn & Chứng chỉ
    educationLevel: z.string().trim().max(100, 'Học vấn tối đa 100 ký tự'),
    majors: z.string(),
    minGpa: optionalNumber(parseYears, 100, 'GPA không hợp lệ'),
    gpaScale: z.enum(['4', '10', '100']),
    mandatoryCertificates: z.string(),
    preferredCertificates: z.string(),
    /** Tên chứng chỉ (chữ thường) được chấp nhận dù đã hết hạn. */
    acceptExpiredCertificates: z.array(z.string()),
    // 4. Lĩnh vực / Domain
    domain: z.string().trim().max(100, 'Lĩnh vực tối đa 100 ký tự'),
    mandatoryDomain: z.string(),
    preferredDomain: z.string(),
  })
  .refine(
    (d) => d.experienceYearsMin === '' || d.experienceYearsMax === '' || parseYears(d.experienceYearsMax) >= parseYears(d.experienceYearsMin),
    { message: 'Tối đa phải ≥ tối thiểu', path: ['experienceYearsMax'] },
  )
  .refine((d) => d.minGpa === '' || parseYears(d.minGpa) <= Number(d.gpaScale), {
    message: 'GPA phải ≤ thang điểm',
    path: ['minGpa'],
  })

export type JDCriteriaInput = z.infer<typeof jdCriteriaSchema>
export type CampaignInfoInput = z.infer<typeof campaignInfoSchema>
export type CreateCampaignFormInput = z.infer<typeof createCampaignSchema>

export type LoginInput = z.infer<typeof loginSchema>
export type SignupInput = z.infer<typeof signupSchema>

export function validateEmail(email: string): string | undefined {
  const res = loginSchema.shape.email.safeParse(email)
  return res.success ? undefined : res.error.issues[0]?.message
}

export function validatePassword(password: string): string | undefined {
  const res = loginSchema.shape.password.safeParse(password)
  return res.success ? undefined : res.error.issues[0]?.message
}

export function validateFullName(fullName: string): string | undefined {
  const res = signupSchema.innerType().shape.fullName.safeParse(fullName)
  return res.success ? undefined : res.error.issues[0]?.message
}

export function validateConfirmPassword(password: string, confirm: string): string | undefined {
  if (!confirm) return 'Mật khẩu xác nhận là bắt buộc'
  if (password !== confirm) return 'Mật khẩu xác nhận không khớp'
  return undefined
}

// ----------------------------------------------------------------------------
// Flow 5 — HITL Maker-Checker (US-17 & US-18)
// ----------------------------------------------------------------------------

const scoreField = z.coerce
  .number({ invalid_type_error: 'Điểm phải là số hợp lệ' })
  .min(0, 'Điểm tối thiểu là 0')
  .max(100, 'Điểm tối đa là 100')

export const proposeReviewSchema = z
  .object({
    action: z.enum(['PROPOSE_SHORTLIST', 'PROPOSE_REJECT']),
    reason: z.string().trim().max(2000, 'Lý do tối đa 2000 ký tự'),
  })
  .refine((data) => data.action !== 'PROPOSE_REJECT' || data.reason.length >= 5, {
    message: 'Vui lòng nhập lý do giải trình (tối thiểu 5 ký tự) khi đề xuất loại',
    path: ['reason'],
  })

export const draftOverrideSchema = z.object({
  skillScore: scoreField,
  experienceScore: scoreField,
  educationScore: scoreField,
  domainScore: scoreField,
  reason: z
    .string()
    .trim()
    .min(10, 'Lý do đề xuất sửa điểm cần tối thiểu 10 ký tự')
    .max(2000, 'Lý do tối đa 2000 ký tự'),
})

export const overrideDecisionSchema = z
  .object({
    decision: z.enum(['approve', 'reject']),
    notes: z.string().trim().max(2000, 'Ghi chú tối đa 2000 ký tự'),
  })
  .refine((data) => data.decision !== 'reject' || data.notes.length >= 5, {
    message: 'Vui lòng nhập lý do (tối thiểu 5 ký tự) khi bác bỏ đề xuất sửa điểm',
    path: ['notes'],
  })

export const finalDecisionSchema = z
  .object({
    decision: z.enum(['FINAL_SHORTLISTED', 'FINAL_REJECTED', 'RETURN_TO_PENDING']),
    reason: z.string().trim().max(2000, 'Lý do tối đa 2000 ký tự'),
  })
  .refine(
    (data) => data.decision === 'FINAL_SHORTLISTED' || data.reason.length >= 5,
    {
      message: 'Vui lòng nhập lý do / phản hồi (tối thiểu 5 ký tự) khi loại hoặc trả lại hồ sơ',
      path: ['reason'],
    },
  )

export type ProposeReviewFormInput = z.infer<typeof proposeReviewSchema>
export type DraftOverrideFormInput = z.infer<typeof draftOverrideSchema>
export type OverrideDecisionFormInput = z.infer<typeof overrideDecisionSchema>
export type FinalDecisionFormInput = z.infer<typeof finalDecisionSchema>
