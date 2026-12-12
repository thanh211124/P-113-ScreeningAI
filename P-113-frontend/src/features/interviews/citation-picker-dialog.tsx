import { useMemo, useRef, useState } from 'react'
import { FileText, Quote, Search } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { InterviewGroundingSources } from '@/types/interviews'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  initialSource: 'cv' | 'jd'
  sources: InterviewGroundingSources
  onSelect?: (quote: string, source: 'cv' | 'jd') => void
}

export default function CitationPickerDialog({ open, onOpenChange, initialSource, sources, onSelect }: Props) {
  const isReadOnly = !onSelect
  const [sourceTab, setSourceTab] = useState<'cv' | 'jd'>(initialSource)
  const [viewMode, setViewMode] = useState<'quotes' | 'full'>(isReadOnly ? 'full' : 'quotes')
  const [query, setQuery] = useState('')
  const fullTextRef = useRef<HTMLPreElement | null>(null)

  const quotes = sourceTab === 'cv' ? sources.cvQuotes : sources.jdQuotes
  const fullText = sourceTab === 'cv' ? sources.cvText : sources.jdText

  const filteredQuotes = useMemo(() => {
    const keyword = query.trim().toLocaleLowerCase()
    if (!keyword) return quotes
    return quotes.filter((item) => item.toLocaleLowerCase().includes(keyword))
  }, [query, quotes])

  function pickQuote(text: string) {
    if (!onSelect) return
    onSelect(text, sourceTab)
    onOpenChange(false)
    toast.success(`Đã chèn trích dẫn từ ${sourceTab.toUpperCase()}.`)
  }

  function pickSelection() {
    const selection = window.getSelection()
    const selectedText = selection?.toString().trim() ?? ''
    if (selectedText.length < 4) {
      toast.error('Hãy bôi đen ít nhất 4 ký tự trong văn bản bên dưới trước khi chọn.')
      return
    }
    if (fullTextRef.current && selection?.anchorNode && !fullTextRef.current.contains(selection.anchorNode)) {
      toast.error('Hãy bôi đen trực tiếp trong khung văn bản CV/JD bên dưới.')
      return
    }
    pickQuote(selectedText)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{isReadOnly ? 'Hồ sơ CV & JD (đã ẩn danh PII)' : 'Chọn trích dẫn căn cứ từ CV / JD'}</DialogTitle>
          <DialogDescription>
            {isReadOnly
              ? 'Đối chiếu nhanh nội dung CV ẩn danh của ứng viên và tiêu chí JD ngay trong màn hình chuẩn bị phỏng vấn.'
              : 'Chọn nhanh đoạn trích nguyên văn bên dưới để gắn căn cứ, hoặc xem toàn bộ văn bản (đã ẩn danh) để bôi đen đoạn cần trích.'}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <Tabs value={sourceTab} onValueChange={(value) => setSourceTab(value as 'cv' | 'jd')}>
            <TabsList>
              <TabsTrigger value="cv">CV ứng viên ({sources.cvQuotes.length})</TabsTrigger>
              <TabsTrigger value="jd">JD vị trí ({sources.jdQuotes.length})</TabsTrigger>
            </TabsList>
          </Tabs>

          <div className="flex gap-1">
            <Button type="button" size="sm" variant={viewMode === 'quotes' ? 'secondary' : 'outline'} onClick={() => setViewMode('quotes')}>
              <Quote className="mr-1.5 size-3.5" />Đoạn gợi ý
            </Button>
            <Button type="button" size="sm" variant={viewMode === 'full' ? 'secondary' : 'outline'} onClick={() => setViewMode('full')}>
              <FileText className="mr-1.5 size-3.5" />Toàn bộ văn bản
            </Button>
          </div>
        </div>

        {viewMode === 'quotes' ? (
          <div className="flex min-h-0 flex-1 flex-col gap-3">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={`Tìm nhanh trong ${sourceTab.toUpperCase()}…`}
                className="pl-8"
              />
            </div>

            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
              {filteredQuotes.length > 0 ? (
                filteredQuotes.map((quote) => (
                  isReadOnly ? (
                    <div
                      key={quote}
                      className="w-full rounded-md border bg-card p-3 text-left text-sm leading-relaxed"
                    >
                      {quote}
                    </div>
                  ) : (
                    <button
                      key={quote}
                      type="button"
                      onClick={() => pickQuote(quote)}
                      className="w-full rounded-md border bg-card p-3 text-left text-sm leading-relaxed transition-colors hover:border-primary hover:bg-muted/60"
                    >
                      {quote}
                    </button>
                  )
                ))
              ) : (
                <div className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
                  {quotes.length === 0
                    ? `Chưa có đoạn gợi ý từ ${sourceTab.toUpperCase()}. Hãy chuyển sang mục "Toàn bộ văn bản".`
                    : 'Không tìm thấy đoạn trích phù hợp với từ khóa.'}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col gap-3">
            {!isReadOnly && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
                <span>Bôi đen bất kỳ đoạn chữ nào trong khung dưới rồi bấm &ldquo;Dùng đoạn đang bôi đen&rdquo;.</span>
                <Button
                  type="button"
                  size="sm"
                  variant="default"
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={pickSelection}
                >
                  Dùng đoạn đang bôi đen
                </Button>
              </div>
            )}
            <pre
              ref={fullTextRef}
              className="min-h-0 flex-1 overflow-y-auto rounded-md border bg-muted/20 p-3 font-sans text-sm leading-relaxed whitespace-pre-wrap select-text"
            >
              {fullText || `Không có nội dung ${sourceTab.toUpperCase()}.`}
            </pre>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
