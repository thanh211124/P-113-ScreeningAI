import type { Certificate } from '@/types/api'

/** 0.5 → "6 tháng", 1.5 → "1 năm 6 tháng", 3 → "3 năm". */
export function formatYears(years: number): string {
  const totalMonths = Math.round(years * 12)
  const y = Math.floor(totalMonths / 12)
  const m = totalMonths % 12
  if (y === 0) return `${m} tháng`
  return m === 0 ? `${y} năm` : `${y} năm ${m} tháng`
}

export function formatGpa(min: number | null, scale: number | null): string | null {
  if (min === null) return null
  return scale ? `${min}/${scale}` : String(min)
}

/** {name: "IELTS", minScore: 6.5} → "IELTS 6.5". */
export function formatCertificate(c: Pick<Certificate, 'name' | 'minScore'>): string {
  return c.minScore === null ? c.name : `${c.name} ${c.minScore}`
}

/**
 * Recruiter nhập mỗi dòng 1 chứng chỉ: "IELTS 6.5", "TOEIC 700", "AWS Solutions Architect".
 * Số cuối dòng = điểm tối thiểu; "JLPT N2" giữ nguyên (N2 là bậc, không phải điểm).
 */
export function parseCertificateLines(text: string, isMandatory: boolean): Omit<Certificate, 'evidence'>[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((line) => {
      const m = /^(.*?)[\s:≥>=]*(\d+(?:[.,]\d+)?)\s*\+?\s*(?:trở lên|điểm)?$/i.exec(line)
      const name = m?.[1]?.trim()
      return m && name
        ? { name, minScore: Number(m[2].replace(',', '.')), isMandatory }
        : { name: line, minScore: null, isMandatory }
    })
}

export function certificatesToLines(certs: Certificate[], isMandatory: boolean): string {
  return certs
    .filter((c) => c.isMandatory === isMandatory)
    .map(formatCertificate)
    .join('\n')
}

/** Khớp RAG_SUGGESTION_PREFIX ở backend (src/services/jd_ai_parser.py). */
export const BENCHMARK_SUGGESTION_PREFIX = 'Gợi ý từ JD chuẩn'

/** Tách cảnh báo thường và gợi ý tham khảo từ thư viện JD chuẩn (chỉ mang tính gợi ý, không phải tiêu chí chấm). */
export function splitBenchmarkWarnings(warnings: string[]): { checks: string[]; suggestions: string[] } {
  const checks: string[] = []
  const suggestions: string[] = []
  for (const w of warnings) (w.startsWith(BENCHMARK_SUGGESTION_PREFIX) ? suggestions : checks).push(w)
  return { checks, suggestions }
}
