import { useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  Award,
  CheckCircle2,
  Copy,
  FileArchive,
  FileText,
  Plus,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import { formatBytes } from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { useUploadResumesBatch } from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { BatchUploadResponse } from '@/types/api'

const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.md', '.zip']
const ACCEPT_ATTR = '.pdf,.docx,.txt,.md,.zip,application/pdf,application/zip'

const CERT_HINT_RE =
  /(?:^|[^a-z0-9])(cert|certificate|chung[_-\s]?chi|degree|diploma|bang[_-\s]?(?:cap|dai[_-\s]?hoc|cu[_-\s]?nhan|tot[_-\s]?nghiep|diem)|ielts|toeic|toefl|jlpt|aws|gcp|azure|transcript)(?:[^a-z0-9]|$)/i

type UploadStep = 'select' | 'staging' | 'done'

function getFileExtension(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot >= 0 ? name.slice(dot + 1).toUpperCase() : 'FILE'
}

function getFileCategory(name: string): { label: string; kind: 'zip' | 'cert' | 'cv' } {
  const lower = name.toLowerCase()
  if (lower.endsWith('.zip')) return { label: 'Gói ZIP', kind: 'zip' }
  const noAccent = lower
    .replace(/đ/g, 'd')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
  if (CERT_HINT_RE.test(noAccent) && !/(?:^|[^a-z0-9])(cv|resume)(?:[^a-z0-9]|$)/i.test(noAccent)) {
    return { label: 'Chứng chỉ', kind: 'cert' }
  }
  return { label: 'CV', kind: 'cv' }
}

interface BatchResumeUploadDialogProps {
  campaignId: string
  disabled?: boolean
  triggerLabel?: string
}

export default function BatchResumeUploadDialog({
  campaignId,
  disabled = false,
  triggerLabel = 'Tải lên CV hàng loạt',
}: BatchResumeUploadDialogProps) {
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState<UploadStep>('select')
  const [files, setFiles] = useState<File[]>([])
  const [isDragging, setIsDragging] = useState(false)
  const [autoShortlist, setAutoShortlist] = useState(true)
  const [minScore, setMinScore] = useState('80')
  const [uploadPercent, setUploadPercent] = useState(0)
  const [batchResult, setBatchResult] = useState<BatchUploadResponse | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const upload = useUploadResumesBatch(campaignId)

  const totalSize = useMemo(() => files.reduce((sum, f) => sum + f.size, 0), [files])

  function addFiles(incoming: FileList | File[]) {
    const valid: File[] = []
    const rejected: string[] = []
    for (const f of Array.from(incoming)) {
      const lower = f.name.toLowerCase()
      if (ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
        valid.push(f)
      } else {
        rejected.push(f.name)
      }
    }
    if (rejected.length > 0) {
      toast.warning(`Bỏ qua ${rejected.length} file không hỗ trợ: ${rejected.slice(0, 3).join(', ')}`)
    }
    if (valid.length > 0) {
      setBatchResult(null)
      setFiles((prev) => {
        const keys = new Set(prev.map((p) => `${p.name}:${p.size}`))
        const next = [...prev]
        for (const f of valid) {
          const k = `${f.name}:${f.size}`
          if (!keys.has(k)) {
            keys.add(k)
            next.push(f)
          }
        }
        return next
      })
      setStep('staging')
    }
  }

  function removeFile(idx: number) {
    setFiles((prev) => {
      const next = prev.filter((_, i) => i !== idx)
      if (next.length === 0) setStep('select')
      return next
    })
  }

  function resetState() {
    setFiles([])
    setStep('select')
    setUploadPercent(0)
    setBatchResult(null)
  }

  function handleOpenChange(next: boolean) {
    if (upload.isPending) return
    setOpen(next)
    if (!next) resetState()
  }

  function handleSubmit() {
    if (files.length === 0) return
    const parsedScore = Math.max(0, Math.min(100, Number(minScore) || 80))
    setUploadPercent(0)
    setBatchResult(null)

    upload.mutate(
      {
        files,
        options: {
          autoShortlist,
          minShortlistScore: parsedScore,
          onUploadProgress: setUploadPercent,
        },
      },
      {
        onSuccess: (res) => {
          setBatchResult(res)
          setFiles([])
          setStep('done')
          toast.success(
            `Đã xử lý ${res.processedCount}/${res.totalFiles} hồ sơ` +
              (res.autoShortlistedCount > 0 ? ` · ${res.autoShortlistedCount} vào Shortlist` : ''),
          )
        },
        onError: (err) => {
          toast.error(getErrorMessage(err, 'Tải lên batch CV thất bại.'))
        },
      },
    )
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button size="sm" disabled={disabled}>
          <Upload className="size-4" />
          {triggerLabel}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Tải lên CV hàng loạt (Batch Screening)</DialogTitle>
          <DialogDescription>
            Hỗ trợ tải lẫn cả CV và chứng chỉ/bằng cấp (file lẻ hoặc .zip). Hệ thống tự động ghép chứng chỉ vào đúng CV
            theo tên người, PII hoặc thư mục, xử lý 100% trong RAM và chấm điểm AI Hybrid.
          </DialogDescription>
        </DialogHeader>

        {/* Hidden shared file input */}
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT_ATTR}
          className="hidden"
          onChange={(e) => {
            if (e.target.files) addFiles(e.target.files)
            e.target.value = ''
          }}
        />

        {/* Step Indicator */}
        <div className="flex items-center gap-2 text-xs">
          {[
            { id: 'select', num: 1, label: 'Chọn file' },
            { id: 'staging', num: 2, label: `Kiểm tra danh sách (${files.length})` },
            { id: 'done', num: 3, label: 'Kết quả sàng lọc' },
          ].map((s, idx) => {
            const active = step === s.id
            const completed =
              (s.id === 'select' && (step === 'staging' || step === 'done')) ||
              (s.id === 'staging' && step === 'done')
            return (
              <div key={s.id} className="flex items-center gap-2">
                {idx > 0 && <span className="text-muted-foreground">→</span>}
                <span
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium',
                    active
                      ? 'bg-primary text-primary-foreground'
                      : completed
                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                        : 'bg-muted text-muted-foreground',
                  )}
                >
                  <span>{s.num}.</span>
                  <span>{s.label}</span>
                </span>
              </div>
            )
          })}
        </div>

        <div className="space-y-4">
          {/* STEP 1: SELECT FILES */}
          {step === 'select' && (
            <div
              onDragOver={(e) => {
                e.preventDefault()
                setIsDragging(true)
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setIsDragging(false)
                if (!upload.isPending && e.dataTransfer.files.length > 0) {
                  addFiles(e.dataTransfer.files)
                }
              }}
              onClick={() => !upload.isPending && inputRef.current?.click()}
              className={cn(
                'flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-10 text-center transition-colors',
                isDragging
                  ? 'border-primary bg-primary/5'
                  : 'border-muted-foreground/25 hover:border-primary/50 hover:bg-muted/30',
              )}
            >
              <Upload className="size-8 text-muted-foreground" />
              <div className="text-sm font-medium">Kéo thả file CV / Chứng chỉ vào đây hoặc bấm để chọn file</div>
              <p className="text-xs text-muted-foreground">
                Định dạng hỗ trợ: .pdf, .docx, .txt, .md, .zip — Bạn sẽ được xem lại & loại bỏ file trước khi tải lên
              </p>
            </div>
          )}

          {/* STEP 2: STAGING PHASE (REVIEW & REMOVE FILES BEFORE UPLOAD) */}
          {step === 'staging' && (
            <div className="space-y-4">
              {/* Staging Toolbar */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/20 px-3 py-2 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <span>
                    Tổng cộng: <strong>{files.length}</strong> file
                  </span>
                  <span className="text-muted-foreground">·</span>
                  <span>
                    Tổng dung lượng: <strong>{formatBytes(totalSize)}</strong>
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-7 px-2.5 text-xs"
                    onClick={() => inputRef.current?.click()}
                    disabled={upload.isPending}
                  >
                    <Plus className="mr-1 size-3.5" /> Thêm file
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs text-destructive hover:text-destructive"
                    onClick={() => {
                      setFiles([])
                      setStep('select')
                    }}
                    disabled={upload.isPending}
                  >
                    <Trash2 className="mr-1 size-3.5" /> Xoá tất cả
                  </Button>
                </div>
              </div>

              {/* Staged Files Table */}
              <ScrollArea className="max-h-60 rounded-md border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Tên file</TableHead>
                      <TableHead className="w-24">Định dạng</TableHead>
                      <TableHead className="w-28">Phân loại</TableHead>
                      <TableHead className="w-28 text-right">Dung lượng</TableHead>
                      <TableHead className="w-14 text-right">Xoá</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {files.map((file, idx) => {
                      const ext = getFileExtension(file.name)
                      const cat = getFileCategory(file.name)
                      return (
                        <TableRow key={`${file.name}-${file.size}`}>
                          <TableCell className="max-w-[280px]">
                            <div className="flex items-center gap-2">
                              {cat.kind === 'zip' ? (
                                <FileArchive className="size-4 shrink-0 text-amber-600" />
                              ) : cat.kind === 'cert' ? (
                                <Award className="size-4 shrink-0 text-emerald-600" />
                              ) : (
                                <FileText className="size-4 shrink-0 text-primary" />
                              )}
                              <span className="truncate text-sm font-medium" title={file.name}>
                                {file.name}
                              </span>
                            </div>
                          </TableCell>
                          <TableCell>
                            <Badge variant="outline" className="font-mono text-[10px]">
                              {ext}
                            </Badge>
                          </TableCell>
                          <TableCell>
                            <Badge
                              variant="secondary"
                              className={cn(
                                'text-[10px]',
                                cat.kind === 'cert' &&
                                  'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300',
                                cat.kind === 'zip' &&
                                  'bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300',
                              )}
                            >
                              {cat.label}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs text-muted-foreground">
                            {formatBytes(file.size)}
                          </TableCell>
                          <TableCell className="text-right">
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-7 text-muted-foreground hover:text-destructive"
                              onClick={() => removeFile(idx)}
                              disabled={upload.isPending}
                              title="Xoá file này khỏi danh sách"
                            >
                              <X className="size-4" />
                            </Button>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </ScrollArea>

              {/* Auto-Shortlist Options */}
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border bg-muted/20 px-4 py-3">
                <div className="flex items-center gap-3">
                  <Switch
                    id="auto-shortlist-switch"
                    checked={autoShortlist}
                    onCheckedChange={setAutoShortlist}
                    disabled={upload.isPending}
                  />
                  <Label htmlFor="auto-shortlist-switch" className="cursor-pointer text-sm">
                    Tự động đưa ứng viên đạt ngưỡng vào Shortlist
                  </Label>
                </div>
                {autoShortlist && (
                  <div className="flex items-center gap-2">
                    <Label htmlFor="min-shortlist-score" className="text-xs text-muted-foreground">
                      Ngưỡng điểm (≥)
                    </Label>
                    <Input
                      id="min-shortlist-score"
                      type="number"
                      min={0}
                      max={100}
                      value={minScore}
                      onChange={(e) => setMinScore(e.target.value)}
                      disabled={upload.isPending}
                      className="h-8 w-20 text-center"
                    />
                  </div>
                )}
              </div>

              {/* Upload & AI Processing progress */}
              {upload.isPending && (
                <div className="space-y-2 rounded-lg border bg-muted/30 p-3">
                  <div className="flex items-center justify-between text-xs font-medium">
                    <span className="flex items-center gap-2">
                      <Spinner className="size-3.5" />
                      {uploadPercent < 100
                        ? `Đang tải file lên Object Storage (${uploadPercent}%)...`
                        : 'Đang bóc tách, ghép chứng chỉ, ẩn danh PII & chấm điểm AI Hybrid...'}
                    </span>
                    <span>{uploadPercent}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full bg-primary transition-all duration-300"
                      style={{ width: `${Math.max(10, uploadPercent)}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          {/* STEP 3: DONE / RESULT SUMMARY */}
          {step === 'done' && batchResult && (
            <div className="space-y-3">
              <Alert>
                <CheckCircle2 className="size-4 text-emerald-600" />
                <AlertDescription className="flex flex-wrap items-center gap-2 text-xs">
                  <span>
                    Tổng: <strong>{batchResult.totalFiles}</strong>
                  </span>
                  <span>·</span>
                  <span className="text-emerald-700 dark:text-emerald-400">
                    Thành công: <strong>{batchResult.processedCount}</strong>
                  </span>
                  {batchResult.duplicateCount > 0 && (
                    <>
                      <span>·</span>
                      <span className="text-amber-700 dark:text-amber-400">
                        Trùng lặp: <strong>{batchResult.duplicateCount}</strong>
                      </span>
                    </>
                  )}
                  {batchResult.failedCount > 0 && (
                    <>
                      <span>·</span>
                      <span className="text-rose-700 dark:text-rose-400">
                        Lỗi / Chưa khớp: <strong>{batchResult.failedCount}</strong>
                      </span>
                    </>
                  )}
                </AlertDescription>
              </Alert>

              <ScrollArea className="max-h-56 rounded-md border p-2">
                <ul className="space-y-1.5 text-xs">
                  {batchResult.results.map((item, idx) => (
                    <li
                      key={`${item.filename}-${idx}`}
                      className="flex items-center justify-between gap-2 rounded border bg-background px-2.5 py-1.5"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        {item.status === 'processed' && <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" />}
                        {item.status === 'duplicate' && <Copy className="size-3.5 shrink-0 text-amber-600" />}
                        {item.status === 'failed' && <AlertCircle className="size-3.5 shrink-0 text-rose-600" />}
                        <span className="truncate font-medium">{item.filename}</span>
                        {item.status === 'processed' && (
                          <Badge variant="secondary" className="text-[10px]">
                            Đã mã hoá ẩn danh
                          </Badge>
                        )}
                        {(item.attachmentCount ?? 0) > 0 && (
                          <Badge variant="outline" className="text-[10px]">
                            +{item.attachmentCount} chứng chỉ
                          </Badge>
                        )}
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {item.status === 'processed' && item.verdict && (
                          <>
                            <span className="font-semibold">{(item.overallScore ?? 0).toFixed(1)}</span>
                            <VerdictBadge verdict={item.verdict} compact />
                          </>
                        )}
                        {item.status !== 'processed' && (
                          <span className="text-muted-foreground">{item.errorMessage || item.errorCode}</span>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </ScrollArea>
            </div>
          )}
        </div>

        <DialogFooter className="gap-2">
          {step === 'select' && (
            <Button variant="outline" onClick={() => handleOpenChange(false)}>
              Huỷ
            </Button>
          )}

          {step === 'staging' && (
            <>
              <Button
                variant="outline"
                onClick={() => setStep('select')}
                disabled={upload.isPending}
              >
                <ArrowLeft className="mr-1.5 size-4" /> Quay lại
              </Button>
              <Button onClick={handleSubmit} disabled={upload.isPending || files.length === 0}>
                {upload.isPending ? <Spinner className="size-4" /> : <Upload className="size-4" />}
                Xác nhận tải lên & Sàng lọc ({files.length} file)
              </Button>
            </>
          )}

          {step === 'done' && (
            <>
              <Button variant="outline" onClick={resetState}>
                Tải thêm lô mới
              </Button>
              <Button onClick={() => handleOpenChange(false)}>Hoàn tất</Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
