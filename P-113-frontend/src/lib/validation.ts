import { z } from 'zod'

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
