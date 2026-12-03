import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  FileUp,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  createRagTemplate,
  deleteRagTemplate,
  getRagTemplateDetail,
  listRagTemplates,
  reindexRagLibrary,
  testRagSearch,
  updateRagTemplate,
  uploadRagDocument,
} from '@/api/admin'
import { getErrorMessage } from '@/api/api-error'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import {
  PurpleGradientCard,
  PurplePageHeader,
  PurpleSurfaceCard,
} from '@/features/admin/components/purple-admin-ui'
import type { RagSearchTestResult, RagTemplateDetail, RagTemplateSummary } from '@/types/admin'

const ROLE_FAMILY_OPTIONS = [
  'backend',
  'frontend',
  'fullstack',
  'ai_ml',
  'data',
  'devops',
  'qa',
  'mobile',
  'product_ba',
  'intern_ojt',
  'general',
]

const LEVEL_OPTIONS = ['intern', 'junior', 'middle', 'senior', 'lead']

export default function AdminRagPage() {
  const queryClient = useQueryClient()

  const [search, setSearch] = useState('')
  const [roleFamilyFilter, setRoleFamilyFilter] = useState('all')
  const [levelFilter, setLevelFilter] = useState('all')

  const [createOpen, setCreateOpen] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [editingDetail, setEditingDetail] = useState<RagTemplateDetail | null>(null)
  const [deletingItem, setDeletingItem] = useState<RagTemplateSummary | null>(null)

  const [title, setTitle] = useState('')
  const [roleFamily, setRoleFamily] = useState('backend')
  const [level, setLevel] = useState('middle')
  const [domain, setDomain] = useState('software')
  const [summary, setSummary] = useState('')
  const [contentText, setContentText] = useState('')
  const [rubricNotes, setRubricNotes] = useState('')
  const [skillsCsv, setSkillsCsv] = useState('')

  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadTitle, setUploadTitle] = useState('')
  const [uploadRoleFamily, setUploadRoleFamily] = useState('backend')
  const [uploadLevel, setUploadLevel] = useState('middle')
  const [uploadDomain, setUploadDomain] = useState('software')
  const [uploadSummary, setUploadSummary] = useState('')
  const [uploadRubric, setUploadRubric] = useState('')
  const [uploadSkills, setUploadSkills] = useState('')

  const [testQuery, setTestQuery] = useState('')
  const [testRoleFamily, setTestRoleFamily] = useState('all')
  const [testLevel, setTestLevel] = useState('all')
  const [testResult, setTestResult] = useState<RagSearchTestResult | null>(null)

  const ragQuery = useQuery({
    queryKey: ['admin', 'rag', search, roleFamilyFilter, levelFilter],
    queryFn: () =>
      listRagTemplates({
        q: search,
        roleFamily: roleFamilyFilter === 'all' ? undefined : roleFamilyFilter,
        level: levelFilter === 'all' ? undefined : levelFilter,
      }),
  })

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin', 'rag'] })
    void queryClient.invalidateQueries({ queryKey: ['admin', 'overview'] })
  }

  const createMutation = useMutation({
    mutationFn: createRagTemplate,
    onSuccess: () => {
      toast.success('Đã thêm tài liệu chuẩn vào thư viện RAG')
      setCreateOpen(false)
      setTitle('')
      setSummary('')
      setContentText('')
      setRubricNotes('')
      setSkillsCsv('')
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể tạo tài liệu RAG')),
  })

  const uploadMutation = useMutation({
    mutationFn: uploadRagDocument,
    onSuccess: () => {
      toast.success('Đã tải lên & trích xuất tài liệu vào thư viện RAG')
      setUploadOpen(false)
      setUploadFile(null)
      setUploadTitle('')
      setUploadSummary('')
      setUploadRubric('')
      setUploadSkills('')
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Tải tài liệu RAG thất bại')),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Parameters<typeof updateRagTemplate>[1] }) =>
      updateRagTemplate(id, payload),
    onSuccess: () => {
      toast.success('Đã cập nhật tài liệu RAG & đồng bộ vector')
      setEditingDetail(null)
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Cập nhật tài liệu RAG thất bại')),
  })

  const deleteMutation = useMutation({
    mutationFn: deleteRagTemplate,
    onSuccess: () => {
      toast.success('Đã xóa tài liệu khỏi thư viện RAG')
      setDeletingItem(null)
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Xóa tài liệu RAG thất bại')),
  })

  const reindexMutation = useMutation({
    mutationFn: reindexRagLibrary,
    onSuccess: (res) => {
      toast.success(
        `Đồng bộ xong: ${res.embeddedTemplates}/${res.totalTemplates} tài liệu đã có vector (reindex mới: ${res.reindexed}).`,
      )
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Đồng bộ vector thất bại')),
  })

  const searchTestMutation = useMutation({
    mutationFn: testRagSearch,
    onSuccess: (res) => setTestResult(res),
    onError: (err) => toast.error(getErrorMessage(err, 'Kiểm thử truy xuất thất bại')),
  })

  async function handleOpenEdit(id: string) {
    try {
      const detail = await getRagTemplateDetail(id)
      setEditingDetail(detail)
    } catch (err) {
      toast.error(getErrorMessage(err, 'Không tải được chi tiết tài liệu RAG'))
    }
  }

  const totalDocs = ragQuery.data?.total ?? 0
  const embeddedTotal = ragQuery.data?.embeddedTotal ?? 0
  const coveragePct = totalDocs > 0 ? Math.round((embeddedTotal / totalDocs) * 100) : 0

  return (
    <div className="space-y-6">
      <PurplePageHeader
        icon={Database}
        title="Thư viện RAG & Tài liệu"
        breadcrumb="Knowledge Base"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={reindexMutation.isPending}
              onClick={() => reindexMutation.mutate({ seedFromJson: true, forceRecompute: false })}
              className="border-purple-200 bg-white text-[#9a55ff] hover:bg-purple-50 dark:border-slate-700 dark:bg-slate-900"
            >
              <RefreshCw className={`mr-1.5 size-3.5 ${reindexMutation.isPending ? 'animate-spin' : ''}`} />
              Đồng bộ Vector
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setUploadOpen(true)}
              className="border-blue-200 bg-white text-[#047edf] hover:bg-blue-50 dark:border-slate-700 dark:bg-slate-900"
            >
              <FileUp className="mr-1.5 size-4" />
              Tải file (PDF/DOCX)
            </Button>
            <Button
              size="sm"
              onClick={() => setCreateOpen(true)}
              className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white shadow-md shadow-[#b66dff]/35 hover:opacity-95"
            >
              <Plus className="mr-1.5 size-4" />
              Thêm tài liệu
            </Button>
          </div>
        }
      />

      {/* 3 Signature Gradient Summary Cards */}
      <div className="grid gap-6 md:grid-cols-3">
        <PurpleGradientCard
          variant="blue"
          title="Tổng tài liệu RAG"
          value={`${totalDocs} tài liệu`}
          subtitle={`${(ragQuery.data?.roleFamilies ?? []).length} nhóm vị trí chuyên môn`}
          icon={Database}
        />
        <PurpleGradientCard
          variant="teal"
          title="Độ phủ Vector DB"
          value={`${embeddedTotal} Indexed`}
          subtitle={`Đạt ${coveragePct}% sẵn sàng truy xuất ngữ nghĩa`}
          icon={CheckCircle2}
        />
        <PurpleGradientCard
          variant="purple"
          title="Embedding Engine"
          value="1,536 chiều"
          subtitle={ragQuery.data?.embeddingModelConfig || 'text-embedding-3-small (pgvector)'}
          icon={Cpu}
        />
      </div>

      <Tabs defaultValue="library" className="space-y-4">
        <TabsList className="bg-white shadow-xs dark:bg-[#191c24]">
          <TabsTrigger value="library">Kho tài liệu chuẩn ({totalDocs})</TabsTrigger>
          <TabsTrigger value="playground">
            <Sparkles className="mr-1.5 size-3.5 text-[#9a55ff]" />
            Kiểm thử truy xuất RAG
          </TabsTrigger>
        </TabsList>

        <TabsContent value="library">
          <PurpleSurfaceCard
            title="Danh mục JD & Tài liệu chuẩn"
            subtitle="Dùng làm chuẩn đối chiếu cho AI JD Parser và Rubric chấm điểm CV"
            headerRight={
              <div className="flex flex-wrap items-center gap-2.5">
                <div className="relative w-60">
                  <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Tìm tiêu đề, slug, lĩnh vực..."
                    className="h-9 pl-9 text-xs"
                  />
                </div>

                <Select value={roleFamilyFilter} onValueChange={setRoleFamilyFilter}>
                  <SelectTrigger className="h-9 w-[150px] text-xs">
                    <SelectValue placeholder="Nhóm vị trí" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Tất cả nhóm</SelectItem>
                    {(ragQuery.data?.roleFamilies ?? ROLE_FAMILY_OPTIONS).map((rf) => (
                      <SelectItem key={rf} value={rf}>
                        {rf}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Select value={levelFilter} onValueChange={setLevelFilter}>
                  <SelectTrigger className="h-9 w-[135px] text-xs">
                    <SelectValue placeholder="Cấp bậc" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Tất cả cấp bậc</SelectItem>
                    {(ragQuery.data?.levels ?? LEVEL_OPTIONS).map((lv) => (
                      <SelectItem key={lv} value={lv}>
                        {lv}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            }
          >
            {ragQuery.isLoading ? (
              <div className="space-y-2">
                {Array.from({ length: 5 }).map((_, i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className="border-slate-100 dark:border-slate-800">
                      <TableHead>Tài liệu / JD chuẩn</TableHead>
                      <TableHead>Phân loại</TableHead>
                      <TableHead>Kỹ năng cốt lõi</TableHead>
                      <TableHead>Vector</TableHead>
                      <TableHead className="text-right">Thao tác</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {ragQuery.data?.items.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={5} className="py-10 text-center text-sm text-muted-foreground">
                          Chưa có tài liệu RAG nào khớp bộ lọc. Hãy bấm "Đồng bộ Vector" để nạp thư viện mẫu.
                        </TableCell>
                      </TableRow>
                    )}
                    {ragQuery.data?.items.map((item) => (
                      <TableRow key={item.id} className="border-slate-100 dark:border-slate-800">
                        <TableCell className="max-w-md">
                          <div className="text-sm font-semibold">{item.title}</div>
                          <div className="font-mono text-xs text-[#9a55ff]">{item.slug}</div>
                          <p className="mt-0.5 line-clamp-1 text-xs text-[#8e94a9]">{item.summary}</p>
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-wrap gap-1">
                            <Badge className="border-0 bg-[#f6effb] text-[#9a55ff] dark:bg-[#b66dff]/20 dark:text-[#da8cff]">
                              {item.roleFamily}
                            </Badge>
                            <Badge variant="outline" className="text-[11px]">
                              {item.level}
                            </Badge>
                            <Badge variant="outline" className="text-[11px] text-muted-foreground">
                              {item.domain}
                            </Badge>
                          </div>
                        </TableCell>
                        <TableCell className="text-xs text-[#6c7293]">
                          {item.mandatorySkillsCount} kỹ năng
                        </TableCell>
                        <TableCell>
                          {item.hasEmbedding ? (
                            <Badge className="border-0 bg-gradient-to-r from-[#43d3c0] to-[#07cdae] text-white">
                              <CheckCircle2 className="mr-1 size-3" />
                              {item.embeddingDim}d
                            </Badge>
                          ) : (
                            <Badge className="border-0 bg-gradient-to-r from-[#ffbf96] to-[#fe7096] text-white">
                              <AlertTriangle className="mr-1 size-3" />
                              Chưa vector
                            </Badge>
                          )}
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              variant="ghost"
                              size="icon"
                              className="size-8 hover:text-[#9a55ff]"
                              title="Xem & chỉnh sửa"
                              onClick={() => void handleOpenEdit(item.id)}
                            >
                              <Pencil className="size-3.5" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="size-8 text-[#fe7096] hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-500/10"
                              title="Xóa tài liệu"
                              onClick={() => setDeletingItem(item)}
                            >
                              <Trash2 className="size-3.5" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </PurpleSurfaceCard>
        </TabsContent>

        <TabsContent value="playground" className="space-y-4">
          <PurpleSurfaceCard
            title="Live RAG Retrieval Playground"
            subtitle="Dán đoạn JD bất kỳ để kiểm tra độ tương đồng cosine / pgvector với kho tài liệu chuẩn"
          >
            <div className="space-y-4">
              <Textarea
                rows={4}
                value={testQuery}
                onChange={(e) => setTestQuery(e.target.value)}
                placeholder="Ví dụ: Tuyển Senior Backend Engineer Python FastAPI PostgreSQL Redis Docker xây dựng hệ thống Fintech..."
              />
              <div className="flex flex-wrap items-center gap-3">
                <Select value={testRoleFamily} onValueChange={setTestRoleFamily}>
                  <SelectTrigger className="w-[170px]">
                    <SelectValue placeholder="Lọc nhóm vị trí" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Tự suy luận nhóm</SelectItem>
                    {ROLE_FAMILY_OPTIONS.map((rf) => (
                      <SelectItem key={rf} value={rf}>
                        {rf}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Select value={testLevel} onValueChange={setTestLevel}>
                  <SelectTrigger className="w-[150px]">
                    <SelectValue placeholder="Lọc cấp bậc" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Tự suy luận cấp bậc</SelectItem>
                    {LEVEL_OPTIONS.map((lv) => (
                      <SelectItem key={lv} value={lv}>
                        {lv}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Button
                  disabled={testQuery.trim().length < 3 || searchTestMutation.isPending}
                  onClick={() =>
                    searchTestMutation.mutate({
                      query: testQuery,
                      roleFamily: testRoleFamily === 'all' ? undefined : testRoleFamily,
                      level: testLevel === 'all' ? undefined : testLevel,
                      topK: 5,
                    })
                  }
                  className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white shadow-md shadow-[#b66dff]/35"
                >
                  <Sparkles className="mr-1.5 size-4" />
                  {searchTestMutation.isPending ? 'Đang truy xuất...' : 'Chạy kiểm thử RAG'}
                </Button>
              </div>
            </div>
          </PurpleSurfaceCard>

          {testResult && (
            <div className="space-y-3">
              <p className="text-xs font-semibold text-[#6c7293]">
                Top {testResult.matches.length} kết quả khớp nhất (trên tổng {testResult.totalSearched} tài liệu):
              </p>
              {testResult.matches.map((m, idx) => (
                <PurpleSurfaceCard key={m.slug} className="p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white">
                        #{idx + 1}
                      </Badge>
                      <h4 className="text-sm font-bold">{m.title}</h4>
                      <Badge variant="outline" className="text-[11px]">
                        {m.roleFamily} · {m.level}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant="secondary" className="font-mono text-[11px]">
                        {m.retrievalMode}
                      </Badge>
                      <Badge className="border-0 bg-gradient-to-r from-[#43d3c0] to-[#07cdae] font-mono text-white">
                        {(m.similarity * 100).toFixed(1)}%
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-2 text-xs text-[#6c7293] dark:text-slate-400">{m.summary}</p>
                  {m.mandatorySkills.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap gap-1">
                      {m.mandatorySkills.map((sk) => (
                        <Badge key={sk} variant="outline" className="text-[11px]">
                          {sk}
                        </Badge>
                      ))}
                    </div>
                  )}
                  {m.rubricNotes && (
                    <p className="mt-3 rounded-lg bg-[#f8f5fb] p-2.5 text-xs text-[#495057] dark:bg-slate-900 dark:text-slate-300">
                      <strong>Rubric chấm điểm:</strong> {m.rubricNotes}
                    </p>
                  )}
                </PurpleSurfaceCard>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>

      {/* Create Manual RAG Template Dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Thêm tài liệu chuẩn vào kho RAG</DialogTitle>
            <DialogDescription>
              Tài liệu sẽ được tự động tạo vector embedding để phục vụ JD Parser và Agent sàng lọc CV.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-3.5"
            onSubmit={(e) => {
              e.preventDefault()
              const mandatorySkills = skillsCsv
                .split(/[,;\n]+/)
                .map((s) => s.trim())
                .filter(Boolean)
              createMutation.mutate({
                title,
                roleFamily,
                level,
                domain,
                summary,
                contentText,
                rubricNotes,
                structuredCriteria: { mandatory_skills: mandatorySkills },
                computeEmbedding: true,
              })
            }}
          >
            <div className="space-y-1.5">
              <Label>Tiêu đề tài liệu / JD chuẩn</Label>
              <Input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="VD: Senior Backend Engineer (Python / Fintech)" />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1.5">
                <Label>Nhóm vị trí</Label>
                <Select value={roleFamily} onValueChange={setRoleFamily}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ROLE_FAMILY_OPTIONS.map((rf) => <SelectItem key={rf} value={rf}>{rf}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Cấp bậc</Label>
                <Select value={level} onValueChange={setLevel}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {LEVEL_OPTIONS.map((lv) => <SelectItem key={lv} value={lv}>{lv}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Lĩnh vực / Domain</Label>
                <Input required value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="fintech / ecommerce" />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>Tóm tắt ngắn</Label>
              <Input required value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="Mô tả ngắn gọn chuẩn năng lực vị trí..." />
            </div>
            <div className="space-y-1.5">
              <Label>Kỹ năng bắt buộc (phân tách bằng dấu phẩy)</Label>
              <Input value={skillsCsv} onChange={(e) => setSkillsCsv(e.target.value)} placeholder="Python, FastAPI, PostgreSQL, Docker" />
            </div>
            <div className="space-y-1.5">
              <Label>Nội dung chi tiết tài liệu RAG</Label>
              <Textarea required rows={5} value={contentText} onChange={(e) => setContentText(e.target.value)} placeholder="Nội dung mô tả tiêu chuẩn, yêu cầu kỹ thuật, kinh nghiệm..." />
            </div>
            <div className="space-y-1.5">
              <Label>Ghi chú Rubric cho AI chấm điểm</Label>
              <Textarea rows={2} value={rubricNotes} onChange={(e) => setRubricNotes(e.target.value)} placeholder="VD: Ưu tiên kinh nghiệm thực chiến hệ thống giao dịch tải cao..." />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Hủy</Button>
              <Button
                type="submit"
                disabled={createMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {createMutation.isPending ? 'Đang lưu & tạo vector...' : 'Lưu tài liệu'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Upload File RAG Dialog */}
      <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Tải tài liệu lên kho RAG</DialogTitle>
            <DialogDescription>
              Hỗ trợ định dạng <strong>.pdf, .docx, .txt, .md, .json</strong> (tối đa 10 MB). Hệ thống tự bóc chữ và sinh vector embedding.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-3.5"
            onSubmit={(e) => {
              e.preventDefault()
              if (!uploadFile) {
                toast.error('Vui lòng chọn file tài liệu')
                return
              }
              uploadMutation.mutate({
                file: uploadFile,
                title: uploadTitle || uploadFile.name.replace(/\.[^.]+$/, ''),
                roleFamily: uploadRoleFamily,
                level: uploadLevel,
                domain: uploadDomain,
                summary: uploadSummary,
                rubricNotes: uploadRubric,
                mandatorySkills: uploadSkills,
                computeEmbedding: true,
              })
            }}
          >
            <div className="space-y-1.5">
              <Label>Chọn file tài liệu</Label>
              <Input
                type="file"
                accept=".pdf,.docx,.txt,.md,.json"
                required
                onChange={(e) => {
                  const f = e.target.files?.[0] ?? null
                  setUploadFile(f)
                  if (f && !uploadTitle) setUploadTitle(f.name.replace(/\.[^.]+$/, ''))
                }}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Tiêu đề hiển thị</Label>
              <Input required value={uploadTitle} onChange={(e) => setUploadTitle(e.target.value)} />
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              <div className="space-y-1">
                <Label>Nhóm</Label>
                <Select value={uploadRoleFamily} onValueChange={setUploadRoleFamily}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ROLE_FAMILY_OPTIONS.map((rf) => <SelectItem key={rf} value={rf}>{rf}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Cấp bậc</Label>
                <Select value={uploadLevel} onValueChange={setUploadLevel}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {LEVEL_OPTIONS.map((lv) => <SelectItem key={lv} value={lv}>{lv}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Lĩnh vực</Label>
                <Input value={uploadDomain} onChange={(e) => setUploadDomain(e.target.value)} />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>Kỹ năng bắt buộc (tùy chọn, cách nhau dấu phẩy)</Label>
              <Input value={uploadSkills} onChange={(e) => setUploadSkills(e.target.value)} placeholder="React, TypeScript, Tailwind" />
            </div>
            <div className="space-y-1.5">
              <Label>Ghi chú Rubric (tùy chọn)</Label>
              <Input value={uploadRubric} onChange={(e) => setUploadRubric(e.target.value)} />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setUploadOpen(false)}>Hủy</Button>
              <Button
                type="submit"
                disabled={uploadMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {uploadMutation.isPending ? 'Đang tải & xử lý...' : 'Tải lên & Nạp RAG'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit RAG Detail Dialog */}
      <Dialog open={Boolean(editingDetail)} onOpenChange={(open) => !open && setEditingDetail(null)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Chỉnh sửa tài liệu RAG</DialogTitle>
            <DialogDescription className="font-mono text-xs">{editingDetail?.slug}</DialogDescription>
          </DialogHeader>
          {editingDetail && (
            <form
              className="space-y-3.5"
              onSubmit={(e) => {
                e.preventDefault()
                updateMutation.mutate({
                  id: editingDetail.id,
                  payload: {
                    title: editingDetail.title,
                    roleFamily: editingDetail.roleFamily,
                    level: editingDetail.level,
                    domain: editingDetail.domain,
                    summary: editingDetail.summary,
                    contentText: editingDetail.contentText,
                    rubricNotes: editingDetail.rubricNotes,
                    recomputeEmbedding: true,
                  },
                })
              }}
            >
              <div className="space-y-1.5">
                <Label>Tiêu đề</Label>
                <Input
                  required
                  value={editingDetail.title}
                  onChange={(e) => setEditingDetail({ ...editingDetail, title: e.target.value })}
                />
              </div>
              <div className="grid grid-cols-3 gap-2.5">
                <div className="space-y-1">
                  <Label>Nhóm</Label>
                  <Input
                    value={editingDetail.roleFamily}
                    onChange={(e) => setEditingDetail({ ...editingDetail, roleFamily: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label>Cấp bậc</Label>
                  <Input
                    value={editingDetail.level}
                    onChange={(e) => setEditingDetail({ ...editingDetail, level: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label>Lĩnh vực</Label>
                  <Input
                    value={editingDetail.domain}
                    onChange={(e) => setEditingDetail({ ...editingDetail, domain: e.target.value })}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Tóm tắt</Label>
                <Input
                  value={editingDetail.summary}
                  onChange={(e) => setEditingDetail({ ...editingDetail, summary: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Nội dung chuẩn</Label>
                <Textarea
                  rows={6}
                  value={editingDetail.contentText}
                  onChange={(e) => setEditingDetail({ ...editingDetail, contentText: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Rubric chấm điểm</Label>
                <Textarea
                  rows={2}
                  value={editingDetail.rubricNotes}
                  onChange={(e) => setEditingDetail({ ...editingDetail, rubricNotes: e.target.value })}
                />
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setEditingDetail(null)}>Hủy</Button>
                <Button
                  type="submit"
                  disabled={updateMutation.isPending}
                  className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
                >
                  {updateMutation.isPending ? 'Đang cập nhật...' : 'Lưu & Cập nhật Vector'}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation */}
      <AlertDialog open={Boolean(deletingItem)} onOpenChange={(open) => !open && setDeletingItem(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Xóa tài liệu khỏi thư viện RAG?</AlertDialogTitle>
            <AlertDialogDescription>
              Tài liệu <strong>{deletingItem?.title}</strong> sẽ bị gỡ khỏi Vector DB và không còn được tham
              chiếu khi phân tích JD / chấm CV.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Hủy</AlertDialogCancel>
            <AlertDialogAction
              className="border-0 bg-gradient-to-r from-[#ffbf96] to-[#fe7096] text-white"
              onClick={() => deletingItem && deleteMutation.mutate(deletingItem.id)}
            >
              Xóa tài liệu
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
