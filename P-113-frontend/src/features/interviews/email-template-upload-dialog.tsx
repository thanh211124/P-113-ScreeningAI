import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileUp, Sparkles, XCircle } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { parseUploadedEmailTemplate } from '@/api/interview-emails'
import { getErrorMessage } from '@/api/api-error'
import { saveLocalUploadedTemplate } from '@/features/interviews/local-draft-storage'
import type { DetectedPii, DetectedVar, EmailTemplate } from '@/types/interview-emails'

interface EmailTemplateUploadDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated?: (templateId: string, markFavorite: boolean) => void
}

export default function EmailTemplateUploadDialog({
  open,
  onOpenChange,
  onCreated,
}: EmailTemplateUploadDialogProps) {
  const queryClient = useQueryClient()
  const fileRef = useRef<HTMLInputElement | null>(null)

  const [filename, setFilename] = useState<string | null>(null)
  const [fileSize, setFileSize] = useState<number>(0)
  const [parseError, setParseError] = useState<string | null>(null)
  const [showPasteBox, setShowPasteBox] = useState(false)
  const [rawPaste, setRawPaste] = useState('')

  const [detectedVars, setDetectedVars] = useState<DetectedVar[]>([])
  const [detectedPii, setDetectedPii] = useState<DetectedPii[]>([])
  const [subjectTpl, setSubjectTpl] = useState('')
  const [bodyTpl, setBodyTpl] = useState('')

  const [tplName, setTplName] = useState('')
  const [tplRound, setTplRound] = useState('round2')
  const [tplMode, setTplMode] = useState<'online' | 'offline'>('offline')
  const [tplLocale, setTplLocale] = useState<'vi' | 'en'>('vi')
  const [tplScope, setTplScope] = useState<'personal' | 'team'>('personal')
  const [markFavorite, setMarkFavorite] = useState(false)

  const parseMutation = useMutation({
    mutationFn: ({ file, rawText }: { file?: File; rawText?: string }) =>
      parseUploadedEmailTemplate(file, rawText),
    onSuccess: (res) => {
      setParseError(null)
      setFilename(res.filename)
      setFileSize(res.fileSize)
      setSubjectTpl(res.subjectTpl)
      setBodyTpl(res.bodyTpl)
      setDetectedVars(res.detectedVars)
      setDetectedPii(res.detectedPii)
      if (!tplName) {
        setTplName(res.filename.replace(/\.[^.]+$/, ''))
      }
      setShowPasteBox(false)
    },
    onError: (err) => {
      setParseError(getErrorMessage(err, 'Không đọc được tệp mẫu.'))
    },
  })

  const saveMutation = useMutation({
    mutationFn: async () => {
      const created: EmailTemplate = {
        id: `local-tpl-${Date.now()}`,
        code: `LOCAL_${Date.now()}`,
        name: tplName.trim(),
        round: tplRound,
        mode: tplMode,
        locale: tplLocale,
        subjectTpl: subjectTpl.trim(),
        bodyTpl: bodyTpl.trim(),
        scope: tplScope,
        ownerId: null,
        ownerName: 'Cá nhân',
        version: 1,
        parentTemplateId: null,
        status: 'active',
        recommended: false,
        isSystem: false,
      }
      saveLocalUploadedTemplate(created)
      return created
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['email-templates'] })
      toast.success(`Đã lưu mẫu "${created.name}".`)
      onCreated?.(created.id, markFavorite)
      onOpenChange(false)
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, 'Không thể lưu mẫu email.'))
    },
  })

  function handleFileChange(file: File | undefined) {
    if (!file) return
    setFilename(file.name)
    setFileSize(file.size)
    if (file.size > 2 * 1024 * 1024) {
      setParseError(`Tệp ${file.name} vượt quá 2 MB. Vui lòng chọn tệp nhỏ hơn hoặc dán nội dung.`)
      return
    }
    parseMutation.mutate({ file })
  }

  function replacePiiInBody(pii: DetectedPii, replacement: string) {
    setBodyTpl((prev) => prev.split(pii.value).join(replacement))
    setSubjectTpl((prev) => prev.split(pii.value).join(replacement))
    setDetectedPii((prev) => prev.filter((item) => item.value !== pii.value))
  }

  const remainingPii = detectedPii.filter(
    (p) => bodyTpl.includes(p.value) || subjectTpl.includes(p.value),
  )

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[88vh] max-w-[94vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
        <DialogHeader className="shrink-0 border-b px-6 py-4">
          <DialogTitle className="text-lg font-bold">Tạo mẫu từ email cũ</DialogTitle>
          <DialogDescription className="text-xs">
            Hệ thống tách phần thay đổi thành biến. Tệp gốc bị xoá ngay sau khi tách, không lưu trên server.
          </DialogDescription>
        </DialogHeader>

        <ScrollArea className="min-h-0 flex-1 px-6 py-4">
          <div className="space-y-4">
            <input
              ref={fileRef}
              type="file"
              accept=".docx,.pdf,.txt"
              className="hidden"
              onChange={(e) => handleFileChange(e.target.files?.[0])}
            />

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-dashed border-[#0E7C5A] bg-[#F2FAF6] px-4 py-3 dark:bg-emerald-950/20">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold text-foreground">
                  {filename || 'Chọn tệp email cũ để tách biến'}
                </div>
                <div className="text-xs text-muted-foreground">
                  {fileSize > 0 ? `${Math.max(1, Math.round(fileSize / 1024))} KB · ` : ''}
                  Hỗ trợ .docx, .pdf (có chữ), .txt, tối đa 2 MB
                </div>
              </div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={parseMutation.isPending}
                  onClick={() => fileRef.current?.click()}
                >
                  {parseMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                  <FileUp className="mr-1.5 size-3.5" /> {filename ? 'Đổi tệp' : 'Chọn tệp'}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowPasteBox((v) => !v)}
                >
                  Dán nội dung
                </Button>
              </div>
            </div>

            {parseError && (
              <Alert variant="destructive">
                <XCircle className="size-4" />
                <AlertTitle className="text-sm">Không đọc được tệp {filename}</AlertTitle>
                <AlertDescription className="mt-1 space-y-2 text-xs">
                  <p>{parseError}</p>
                  <div className="flex gap-2">
                    <Button type="button" size="sm" variant="outline" onClick={() => fileRef.current?.click()}>
                      Chọn tệp khác
                    </Button>
                    <Button type="button" size="sm" variant="outline" onClick={() => setShowPasteBox(true)}>
                      Dán nội dung
                    </Button>
                  </div>
                </AlertDescription>
              </Alert>
            )}

            {showPasteBox && (
              <div className="space-y-2 rounded-xl border bg-muted/20 p-3">
                <Label className="text-xs font-semibold">Dán nội dung email cũ</Label>
                <Textarea
                  rows={5}
                  value={rawPaste}
                  onChange={(e) => setRawPaste(e.target.value)}
                  placeholder="Dán nội dung thư mời phỏng vấn cũ vào đây..."
                  className="text-xs"
                />
                <Button
                  type="button"
                  size="sm"
                  disabled={!rawPaste.trim() || parseMutation.isPending}
                  onClick={() => parseMutation.mutate({ rawText: rawPaste })}
                >
                  <Sparkles className="mr-1.5 size-3.5" /> Tách biến từ nội dung đã dán
                </Button>
              </div>
            )}

            {detectedVars.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-xs font-bold tracking-wider text-[#0B5E44] dark:text-emerald-400">
                  BIẾN ĐÃ NHẬN DIỆN ({detectedVars.length})
                </div>
                <div className="divide-y rounded-lg border px-3">
                  {detectedVars.map((item, idx) => (
                    <div key={idx} className="flex items-center gap-2 py-2 text-xs">
                      <span className="flex-1 truncate text-muted-foreground">{item.original}</span>
                      <span className="text-muted-foreground">→</span>
                      <code className="rounded-md bg-[#E3F4EC] px-2 py-0.5 font-mono text-[#0B5E44] dark:bg-emerald-950/60 dark:text-emerald-300">
                        {item.variable}
                      </code>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {remainingPii.length > 0 && (
              <Alert variant="destructive">
                <XCircle className="size-4" />
                <AlertTitle className="text-sm">
                  Có thể còn dữ liệu cá nhân ({remainingPii.length}) · chưa thể lưu
                </AlertTitle>
                <AlertDescription className="mt-1.5 space-y-2 text-xs">
                  {remainingPii.map((pii) => (
                    <div key={pii.value} className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        “<strong>{pii.value}</strong>” trông như{' '}
                        {pii.kind === 'email' ? 'email' : 'số điện thoại'}
                      </span>
                      <div className="flex gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 bg-background text-xs"
                          onClick={() => replacePiiInBody(pii, pii.suggestedVar)}
                        >
                          Thay bằng {pii.suggestedVar}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 bg-background text-xs"
                          onClick={() => replacePiiInBody(pii, '')}
                        >
                          Xoá
                        </Button>
                      </div>
                    </div>
                  ))}
                </AlertDescription>
              </Alert>
            )}

            {(bodyTpl || subjectTpl) && (
              <div className="space-y-3">
                <div className="space-y-1">
                  <Label className="text-xs font-semibold">Tiêu đề mẫu</Label>
                  <Input value={subjectTpl} onChange={(e) => setSubjectTpl(e.target.value)} className="text-xs" />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs font-semibold">Nội dung mẫu (xem & chỉnh sửa)</Label>
                  <Textarea
                    rows={6}
                    value={bodyTpl}
                    onChange={(e) => setBodyTpl(e.target.value)}
                    className="font-mono text-xs leading-relaxed"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs font-semibold">Tên mẫu</Label>
                  <Input
                    value={tplName}
                    onChange={(e) => setTplName(e.target.value)}
                    placeholder="VD: Mời phỏng vấn vòng 2 tại văn phòng"
                    className="text-sm"
                  />
                </div>
                <div className="grid grid-cols-3 gap-2.5">
                  <div className="space-y-1">
                    <Label className="text-xs font-semibold">Vòng</Label>
                    <Select value={tplRound} onValueChange={setTplRound}>
                      <SelectTrigger className="h-9 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="round1">Vòng 1</SelectItem>
                        <SelectItem value="round2">Vòng 2</SelectItem>
                        <SelectItem value="final">Vòng Cuối</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs font-semibold">Hình thức</Label>
                    <Select value={tplMode} onValueChange={(v) => setTplMode(v as 'online' | 'offline')}>
                      <SelectTrigger className="h-9 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="offline">Trực tiếp</SelectItem>
                        <SelectItem value="online">Online</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs font-semibold">Ngôn ngữ</Label>
                    <Select value={tplLocale} onValueChange={(v) => setTplLocale(v as 'vi' | 'en')}>
                      <SelectTrigger className="h-9 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="vi">Tiếng Việt</SelectItem>
                        <SelectItem value="en">English</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label className="text-xs font-semibold">Ai dùng được</Label>
                    <Select value={tplScope} onValueChange={(v) => setTplScope(v as 'personal' | 'team')}>
                      <SelectTrigger className="h-9 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="personal">Chỉ mình tôi</SelectItem>
                        <SelectItem value="team">Cả team HR (cần duyệt)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <label className="flex h-9 cursor-pointer items-center gap-2 text-xs font-semibold">
                    <Checkbox checked={markFavorite} onCheckedChange={(c) => setMarkFavorite(Boolean(c))} />
                    Đặt làm yêu thích
                  </label>
                </div>
              </div>
            )}
          </div>
        </ScrollArea>

        <div className="flex shrink-0 items-center justify-end gap-2 border-t px-6 py-3">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            Huỷ
          </Button>
          <Button
            type="button"
            className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
            disabled={
              remainingPii.length > 0 ||
              tplName.trim().length < 2 ||
              !bodyTpl.trim() ||
              saveMutation.isPending
            }
            onClick={() => saveMutation.mutate()}
          >
            {saveMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
            {remainingPii.length > 0 ? `Lưu mẫu (còn ${remainingPii.length} mục cần xử lý)` : 'Lưu mẫu'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
