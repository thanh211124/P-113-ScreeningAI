import { useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  Award,
  FileArchive,
  FileText,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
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
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useExtractionQueue } from '@/contexts/extraction-queue-context'
import { formatBytes } from '@/features/screenings/screening-labels'
import { cn } from '@/lib/utils'

const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.md', '.zip', '.png', '.jpg', '.jpeg', '.webp']
const ACCEPT_ATTR =
  '.pdf,.docx,.txt,.md,.zip,.png,.jpg,.jpeg,.webp,application/pdf,application/zip,image/png,image/jpeg,image/webp'

const CERT_HINT_RE =
  /(?:^|[^a-z0-9])(cert|certificate|chung[_-\s]?chi|degree|diploma|bang[_-\s]?(?:cap|dai[_-\s]?hoc|cu[_-\s]?nhan|tot[_-\s]?nghiep|diem)|ielts|toeic|toefl|jlpt|aws|gcp|azure|transcript)(?:[^a-z0-9]|$)/i

type UploadStep = 'select' | 'staging'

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
  const [autoShortlist, setAutoShortlist] = useState(false)
  const [minScore, setMinScore] = useState('80')
  const inputRef = useRef<HTMLInputElement>(null)

  const { enqueueExtraction } = useExtractionQueue()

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
  }

  function handleOpenChange(next: boolean) {
    setOpen(next)
    if (!next) resetState()
  }

  function handleExtract() {
    if (files.length === 0) return
    const parsedScore = Math.max(0, Math.min(100, Number(minScore) || 80))
    const batchFiles = [...files]

    // Đóng modal ngay lập tức & chuyển tiến trình sang Google Drive-style floating widget ở góc dưới phải
    setOpen(false)
    resetState()

    enqueueExtraction({
      campaignId,
      files: batchFiles,
      autoShortlist,
      minShortlistScore: parsedScore,
    })
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>
        <Button size="sm" disabled={disabled}>
          <Upload className="size-4" />
          {triggerLabel}
        </Button>
      </DialogTrigger>
      <DialogContent className="flex max-h-[85vh] flex-col overflow-hidden sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Tải lên CV hàng loạt (Batch Screening)</DialogTitle>
          <DialogDescription>
            Hỗ trợ tải lẫn cả CV và chứng chỉ/bằng cấp (file lẻ hoặc .zip). Sau khi bấm Trích xuất, hệ thống sẽ xử lý
            ngầm bằng Background Worker và hiển thị tiến độ trực tiếp ở góc dưới bên phải màn hình.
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
          ].map((s, idx) => {
            const active = step === s.id
            const completed = s.id === 'select' && step === 'staging'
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
                if (e.dataTransfer.files.length > 0) {
                  addFiles(e.dataTransfer.files)
                }
              }}
              onClick={() => inputRef.current?.click()}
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
                Định dạng hỗ trợ: .pdf (cả bản scan OCR), .docx, .txt, .md, .png, .jpg, .webp, .zip — Bạn sẽ được xem lại &amp; loại bỏ file trước khi trích xuất
              </p>
            </div>
          )}

          {/* STEP 2: STAGING PHASE (REVIEW & REMOVE FILES BEFORE EXTRACT) */}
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
                  >
                    <Trash2 className="mr-1 size-3.5" /> Xoá tất cả
                  </Button>
                </div>
              </div>

              {/* Staged Files Table — native overflow-y-auto avoids Radix ScrollArea max-h overlap bug */}
              <div className="max-h-[260px] overflow-x-auto overflow-y-auto rounded-md border">
                <Table>
                  <TableHeader className="sticky top-0 z-10 bg-background">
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
              </div>

              {/* Auto-Shortlist Options */}
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border bg-muted/20 px-4 py-3">
                <div className="flex items-center gap-3">
                  <Switch
                    id="auto-shortlist-switch"
                    checked={autoShortlist}
                    onCheckedChange={setAutoShortlist}
                  />
                  <Label htmlFor="auto-shortlist-switch" className="cursor-pointer text-sm">
                    Tự động chuyển sang tab &ldquo;Chờ HR duyệt&rdquo; nếu đạt ngưỡng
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
                      className="h-8 w-20 text-center"
                    />
                  </div>
                )}
              </div>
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
              <Button variant="outline" onClick={() => setStep('select')}>
                <ArrowLeft className="mr-1.5 size-4" /> Quay lại
              </Button>
              <Button onClick={handleExtract} disabled={files.length === 0}>
                <Sparkles className="mr-1.5 size-4" />
                Trích xuất & Sàng lọc ({files.length} file)
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
