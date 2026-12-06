import { useState } from 'react'
import { useDropzone, type FileRejection } from 'react-dropzone'
import { FileText, UploadCloud, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { JD_ACCEPT, MAX_JD_FILE_SIZE } from '@/features/campaigns/campaign-labels'
import { formatFileSize } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { JDSource } from '@/types/api'

interface JDSourceInputProps {
  onChange: (source: JDSource | null) => void
  disabled?: boolean
  error?: string
}

type Mode = 'file' | 'text'

function rejectionMessage(rejections: FileRejection[]): string {
  const code = rejections[0]?.errors[0]?.code
  if (code === 'file-too-large') return `File vượt quá ${formatFileSize(MAX_JD_FILE_SIZE)}.`
  if (code === 'file-invalid-type') return 'Chỉ hỗ trợ file PDF, DOCX, TXT hoặc MD.'
  if (code === 'too-many-files') return 'Chỉ chọn 1 file JD.'
  return 'File không hợp lệ.'
}

export default function JDSourceInput({ onChange, disabled, error }: JDSourceInputProps) {
  const [mode, setMode] = useState<Mode>('file')
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [dropError, setDropError] = useState<string | null>(null)

  function emit(nextMode: Mode, nextFile: File | null, nextText: string) {
    if (nextMode === 'file') onChange(nextFile ? { file: nextFile } : null)
    else onChange(nextText.trim() ? { text: nextText } : null)
  }

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    accept: JD_ACCEPT,
    maxSize: MAX_JD_FILE_SIZE,
    maxFiles: 1,
    multiple: false,
    disabled,
    onDrop: (accepted, rejected) => {
      if (rejected.length > 0) {
        setDropError(rejectionMessage(rejected))
        return
      }
      const next = accepted[0] ?? null
      setDropError(null)
      setFile(next)
      emit('file', next, text)
    },
  })

  return (
    <Tabs
      value={mode}
      onValueChange={(v) => {
        const next = v as Mode
        setMode(next)
        emit(next, file, text)
      }}
    >
      <TabsList>
        <TabsTrigger value="file" disabled={disabled}>
          <UploadCloud /> Tải file
        </TabsTrigger>
        <TabsTrigger value="text" disabled={disabled}>
          <FileText /> Dán nội dung
        </TabsTrigger>
      </TabsList>

      <TabsContent value="file">
        {file ? (
          <div className="flex items-center gap-3 rounded-lg border p-3">
            <FileText className="size-5 text-primary shrink-0" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{file.name}</p>
              <p className="text-xs text-muted-foreground">{formatFileSize(file.size)}</p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Bỏ chọn file"
              disabled={disabled}
              onClick={() => {
                setFile(null)
                emit('file', null, text)
              }}
            >
              <X />
            </Button>
          </div>
        ) : (
          <div
            {...getRootProps()}
            className={cn(
              'flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed p-8 text-center transition-colors',
              isDragActive ? 'border-primary bg-primary/5' : 'hover:bg-muted/40',
              (error || dropError) && 'border-destructive',
              disabled && 'cursor-not-allowed opacity-60',
            )}
          >
            <input {...getInputProps()} />
            <UploadCloud className="size-8 text-muted-foreground" />
            <p className="text-sm font-medium">Kéo thả file JD vào đây hoặc bấm để chọn</p>
            <p className="text-xs text-muted-foreground">
              PDF, DOCX, TXT · tối đa {formatFileSize(MAX_JD_FILE_SIZE)} · PDF scan (ảnh) chưa được hỗ trợ
            </p>
          </div>
        )}
      </TabsContent>

      <TabsContent value="text">
        <Textarea
          value={text}
          disabled={disabled}
          aria-invalid={Boolean(error)}
          rows={12}
          placeholder={'Vị trí: Backend Developer\nYêu cầu:\n- 2 năm kinh nghiệm Python\n...'}
          onChange={(e) => {
            setText(e.target.value)
            emit('text', file, e.target.value)
          }}
        />
      </TabsContent>

      {(dropError || error) && <p className="text-sm text-destructive">{dropError ?? error}</p>}
    </Tabs>
  )
}
