import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { calculateInterviewCompensation, getSavedInterviewCompensations } from '@/api/interviews'
import { getErrorMessage } from '@/api/api-error'
import { interviewCompensationSchema } from '@/lib/validation'
import { formatDateTime } from '@/lib/format'
import type { CompensationRequest, CompensationResult } from '@/types/interviews'

interface Props { campaignId: string; screeningId: string; disabled: boolean; onSaved: (id: string | undefined) => void }

export default function CompensationPanel({ campaignId, screeningId, disabled, onSaved }: Props) {
  const [result, setResult] = useState<CompensationResult | null>(null)
  const client = useQueryClient()
  const historyKey = ['interviews', campaignId, screeningId, 'compensation-history'] as const
  const history = useQuery({ queryKey: historyKey, queryFn: () => getSavedInterviewCompensations(campaignId, screeningId), retry: false })
  const form = useForm<CompensationRequest>({ resolver: zodResolver(interviewCompensationSchema), defaultValues: { direction: 'gross_to_net', amount: '', insuranceSalary: '', region: 1, dependents: 0, calculationDate: format(new Date(), 'yyyy-MM-dd') } })
  const calculation = useMutation({ mutationFn: (input: { data: CompensationRequest; save: boolean }) => calculateInterviewCompensation(campaignId, screeningId, input.data, input.save), onSuccess: (data, input) => { setResult(data); onSaved(data.savedCalculationId); if (data.savedCalculationId) { void client.invalidateQueries({ queryKey: historyKey }); if (input.save) toast.success('Đã lưu bản tính đãi ngộ.') } }, onError: (error) => toast.error(getErrorMessage(error, 'Không tính được đãi ngộ.')) })
  const number = (value: string) => new Intl.NumberFormat('vi-VN').format(Number(value))
  return <div className="space-y-4">
    <p className="text-sm text-muted-foreground">Ước tính VND/tháng cho lao động cư trú theo hợp đồng tiêu chuẩn. Chính sách áp dụng theo ngày tính; kết quả không thay đổi điểm CV.</p>
    {(history.data?.items.length ?? 0) > 0 && <label className="block space-y-1 text-sm">Mở bản tính đã lưu<select className="h-10 w-full rounded-md border bg-background px-3" value={result?.savedCalculationId ?? ''} onChange={(event) => { const selected = history.data?.items.find((item) => item.savedCalculationId === event.target.value); setResult(selected ?? null); onSaved(selected?.savedCalculationId) }}><option value="">Chọn bản tính dùng để xem hoặc xuất phiếu</option>{history.data?.items.map((item) => <option key={item.savedCalculationId} value={item.savedCalculationId}>{formatDateTime(item.createdAt)} · Gross {number(item.gross)} · {item.policy.version}</option>)}</select></label>}
    <form className="space-y-4" onSubmit={form.handleSubmit((data) => calculation.mutate({ data, save: false }))}>
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1 text-sm">Chiều tính<select className="h-9 w-full rounded-md border bg-background px-2" {...form.register('direction')}><option value="gross_to_net">Gross → Net</option><option value="net_to_gross">Net → Gross</option></select></label>
        <label className="space-y-1 text-sm">Ngày áp dụng<Input type="date" {...form.register('calculationDate')} /></label>
        <label className="space-y-1 text-sm">Số tiền cần quy đổi (VND)<Input type="number" {...form.register('amount')} /></label>
        <label className="space-y-1 text-sm">Lương đóng bảo hiểm (VND)<Input type="number" {...form.register('insuranceSalary')} /></label>
        <label className="space-y-1 text-sm">Vùng đóng bảo hiểm<select className="h-9 w-full rounded-md border bg-background px-2" {...form.register('region')}><option value="1">Vùng I</option><option value="2">Vùng II</option><option value="3">Vùng III</option><option value="4">Vùng IV</option></select></label>
        <label className="space-y-1 text-sm">Người phụ thuộc<Input type="number" {...form.register('dependents')} /></label>
      </div>
      <div className="flex gap-2"><Button type="submit" disabled={calculation.isPending}>Tính thử</Button><Button type="button" variant="outline" disabled={disabled || calculation.isPending} onClick={form.handleSubmit((data) => calculation.mutate({ data, save: true }))}>Tính và lưu bản dùng để xuất phiếu</Button></div>
      {Object.keys(form.formState.errors).length > 0 && <p role="alert" className="text-sm text-destructive">Kiểm tra số tiền, lương đóng bảo hiểm và ngày áp dụng.</p>}
    </form>
    {calculation.error && <p role="alert" className="text-sm text-destructive">{getErrorMessage(calculation.error, 'Không tính được đãi ngộ.')}</p>}
    {result && <section className="space-y-3 rounded-lg border bg-card p-4">
      <h3 className="font-semibold">{result.savedCalculationId ? 'Bản tính đã lưu' : 'Kết quả tính thử'}</h3>
      <dl className="grid gap-3 sm:grid-cols-2">{([
        ['Gross', result.gross], ['Net', result.net], ['BHXH người lao động', result.employeeInsurance.social], ['BHYT người lao động', result.employeeInsurance.health], ['BHTN người lao động', result.employeeInsurance.unemployment], ['Thuế TNCN', result.pit], ['Giảm trừ gia cảnh', result.deductions], ['Thu nhập tính thuế', result.taxableIncome], ['Tổng chi phí doanh nghiệp', result.employerTotalCost],
      ]).map(([label, value]) => <div key={label}><dt className="text-xs text-muted-foreground">{label}</dt><dd className="font-medium">{number(value)} VND</dd></div>)}</dl>
      <p className="text-sm">Ngân sách: {({ unknown: 'Chưa cấu hình', within: 'Trong ngân sách', over: 'Vượt ngân sách', below: 'Dưới khoảng ngân sách', currency_mismatch: 'Khác đơn vị tiền' } as Record<string, string>)[result.budgetStatus] ?? result.budgetStatus}</p>
      <p className="text-xs text-muted-foreground">Policy {result.policy.version} · Hiệu lực {result.policy.effectiveFrom} — {result.policy.effectiveUntil}</p>
      <details className="text-xs"><summary className="cursor-pointer">Nguồn chính sách và giả định</summary><ul className="mt-2 space-y-1">{result.policy.sources.map((source) => <li key={source}><a href={source} target="_blank" rel="noreferrer" className="break-all underline">{source}</a></li>)}</ul>{result.assumptions.map((item) => <p key={item} className="mt-2">{item}</p>)}</details>
    </section>}
  </div>
}
