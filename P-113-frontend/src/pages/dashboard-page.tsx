import {
  FileCheck2,
  ShieldCheck,
  Scale,
  BrainCircuit,
  Lock,
  Sparkles,
  Users,
  CheckCircle2,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { useAuth } from '@/hooks/use-auth'

export default function DashboardPage() {
  const { user } = useAuth()
  const isHRManager = user?.role?.toLowerCase() === 'hr_manager'
  const isRecruiter = user?.role?.toLowerCase() === 'recruiter'

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <div className="rounded-xl border border-border bg-gradient-to-r from-emerald-500/10 via-primary/5 to-transparent p-6 shadow-xs">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <span className="text-2xl font-bold tracking-tight text-foreground">
                Xin chào, {user?.fullName || 'Người dùng'}!
              </span>
              {isHRManager && (
                <Badge variant="secondary" className="bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30">
                  HR Manager
                </Badge>
              )}
              {isRecruiter && (
                <Badge variant="secondary" className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30">
                  Recruiter
                </Badge>
              )}
            </div>
            <p className="text-sm text-muted-foreground">
              Hệ thống AI Agent Sàng lọc & Chấm điểm CV theo JD • Khối Hỗ trợ vận hành – Back Office (BO-01)
            </p>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 px-3 py-1.5 rounded-lg border border-emerald-500/20">
              <span className="size-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>FastAPI & Neon DB Connected</span>
            </div>
          </div>
        </div>
      </div>

      {/* Grid of System Capabilities & BO-01 Modules */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Card className="border-border">
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-sm font-semibold">Bóc tách & Chuẩn hóa</CardTitle>
            <BrainCircuit className="size-4 text-emerald-500" />
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-foreground">ESCO / O*NET</div>
            <p className="text-xs text-muted-foreground mt-1">
              Khung phân loại kỹ năng nghề nghiệp chuẩn quốc tế
            </p>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-sm font-semibold">Phê duyệt HITL</CardTitle>
            <ShieldCheck className="size-4 text-blue-500" />
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-foreground">Bắt buộc HITL</div>
            <p className="text-xs text-muted-foreground mt-1">
              Recruiter & HR Manager duyệt shortlist & ẩn PII
            </p>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-sm font-semibold">Đối soát số học</CardTitle>
            <Scale className="size-4 text-amber-500" />
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-foreground">100% Code Logic</div>
            <p className="text-xs text-muted-foreground mt-1">
              Tính lương, thuế, ngân sách & đối soát 3 chiều xác định
            </p>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-sm font-semibold">Bảo mật & Kiểm toán</CardTitle>
            <Lock className="size-4 text-purple-500" />
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-foreground">Audit Log</div>
            <p className="text-xs text-muted-foreground mt-1">
              Ghi nhật ký kiểm toán, hash BCrypt & JWT an toàn
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Account Info and Workflow Details */}
      <div className="grid gap-6 md:grid-cols-3">
        {/* User Account Info */}
        <Card className="border-border">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Users className="size-4.5 text-primary" /> Thông tin tài khoản
            </CardTitle>
            <CardDescription>Dữ liệu người dùng từ phiên xác thực hiện tại</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div>
              <span className="text-xs text-muted-foreground block">Họ và tên:</span>
              <span className="font-medium text-foreground">{user?.fullName || 'Chưa cập nhật'}</span>
            </div>
            <div>
              <span className="text-xs text-muted-foreground block">Email công việc:</span>
              <span className="font-mono text-xs text-foreground">{user?.email}</span>
            </div>
            <div>
              <span className="text-xs text-muted-foreground block">Vai trò (Role):</span>
              <span className="font-semibold text-emerald-600 dark:text-emerald-400 uppercase text-xs">
                {user?.role}
              </span>
            </div>
            <div>
              <span className="text-xs text-muted-foreground block">Mã người dùng (User ID):</span>
              <span className="font-mono text-[11px] text-muted-foreground break-all">{user?.id}</span>
            </div>
            <div>
              <span className="text-xs text-muted-foreground block">Ngày khởi tạo:</span>
              <span className="text-xs text-muted-foreground">
                {user?.createdAt ? new Date(user.createdAt).toLocaleString('vi-VN') : 'Mới tạo'}
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Core Modules Status */}
        <Card className="border-border md:col-span-2">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <FileCheck2 className="size-4.5 text-emerald-600" /> Các phân hệ tác vụ BO-01
            </CardTitle>
            <CardDescription>Tiến trình phát triển các module theo đề tài</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3.5">
            <div className="flex items-start gap-3 rounded-lg border border-border/80 bg-muted/20 p-3">
              <CheckCircle2 className="size-5 text-emerald-500 shrink-0 mt-0.5" />
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold">Tầng Xác thực & Phân quyền (Authentication)</span>
                  <Badge variant="outline" className="text-[10px] bg-emerald-500/10 text-emerald-600 border-emerald-500/30">
                    Hoàn thành
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Đăng ký, Đăng nhập, /me, xoay vòng Refresh Token qua HttpOnly cookie, tương thích BCrypt và JWT Java Spring.
                </p>
              </div>
            </div>

            <div className="flex items-start gap-3 rounded-lg border border-border/80 bg-muted/20 p-3">
              <CheckCircle2 className="size-5 text-emerald-500 shrink-0 mt-0.5" />
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold">Cơ sở dữ liệu PostgreSQL (Neon DB Foundation)</span>
                  <Badge variant="outline" className="text-[10px] bg-emerald-500/10 text-emerald-600 border-emerald-500/30">
                    Hoàn thành
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  16 models SQLAlchemy: Candidate, Resume, Screening, HITLReview, CompensationReconciliation, DocumentReconciliation, AuditLog.
                </p>
              </div>
            </div>

            <div className="flex items-start gap-3 rounded-lg border border-dashed border-border p-3">
              <Sparkles className="size-5 text-amber-500 shrink-0 mt-0.5" />
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold">Screening Agent & Trích xuất CV/JD</span>
                  <Badge variant="outline" className="text-[10px] text-muted-foreground">
                    Sắp triển khai
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  LangGraph điều phối đọc CV (PDF/ảnh), embedding so khớp kỹ năng ESCO/O*NET, tính điểm và xếp hạng shortlist.
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
