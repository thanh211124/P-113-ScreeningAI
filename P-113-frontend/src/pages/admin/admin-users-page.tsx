import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  KeyRound,
  Lock,
  Pencil,
  Plus,
  Search,
  Shield,
  ShieldCheck,
  UserCheck,
  Users,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  createAdminUser,
  getAdminOverview,
  listAdminUsers,
  resetAdminUserPassword,
  updateAdminUser,
} from '@/api/admin'
import { getErrorMessage } from '@/api/api-error'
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
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  PurpleGradientCard,
  PurplePageHeader,
  PurpleSurfaceCard,
} from '@/features/admin/components/purple-admin-ui'
import { useAuth } from '@/hooks/use-auth'
import type { AdminUserItem, AdminUserRole } from '@/types/admin'

function renderRoleBadge(role: AdminUserRole) {
  if (role === 'admin') {
    return (
      <Badge className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white">
        <ShieldCheck className="mr-1 size-3" /> Admin
      </Badge>
    )
  }
  if (role === 'hr_manager') {
    return (
      <Badge className="border-0 bg-gradient-to-r from-[#3da5f4] to-[#047edf] text-white">
        <Shield className="mr-1 size-3" /> HR Manager
      </Badge>
    )
  }
  return (
    <Badge className="border-0 bg-gradient-to-r from-[#43d3c0] to-[#07cdae] text-white">
      <UserCheck className="mr-1 size-3" /> Recruiter
    </Badge>
  )
}

export default function AdminUsersPage() {
  const { user: currentUser } = useAuth()
  const queryClient = useQueryClient()

  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [page, setPage] = useState(1)

  const [createOpen, setCreateOpen] = useState(false)
  const [editingUser, setEditingUser] = useState<AdminUserItem | null>(null)
  const [resettingUser, setResettingUser] = useState<AdminUserItem | null>(null)

  const [newFullName, setNewFullName] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRole, setNewRole] = useState<AdminUserRole>('recruiter')
  const [newDepartment, setNewDepartment] = useState('')

  const [editFullName, setEditFullName] = useState('')
  const [editRole, setEditRole] = useState<AdminUserRole>('recruiter')
  const [editDepartment, setEditDepartment] = useState('')
  const [resetPasswordValue, setResetPasswordValue] = useState('')

  const overviewQuery = useQuery({
    queryKey: ['admin', 'overview'],
    queryFn: getAdminOverview,
  })

  const usersQuery = useQuery({
    queryKey: ['admin', 'users', search, roleFilter, statusFilter, page],
    queryFn: () =>
      listAdminUsers({
        q: search,
        role: roleFilter === 'all' ? '' : (roleFilter as AdminUserRole),
        isActive: statusFilter === 'all' ? '' : statusFilter === 'active',
        page,
        size: 15,
      }),
  })

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin', 'users'] })
    void queryClient.invalidateQueries({ queryKey: ['admin', 'overview'] })
  }

  const createMutation = useMutation({
    mutationFn: createAdminUser,
    onSuccess: () => {
      toast.success('Đã tạo tài khoản người dùng mới')
      setCreateOpen(false)
      setNewFullName('')
      setNewEmail('')
      setNewPassword('')
      setNewRole('recruiter')
      setNewDepartment('')
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể tạo tài khoản')),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Parameters<typeof updateAdminUser>[1] }) =>
      updateAdminUser(id, payload),
    onSuccess: () => {
      toast.success('Đã cập nhật thông tin người dùng')
      setEditingUser(null)
      invalidate()
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể cập nhật người dùng')),
  })

  const resetPwdMutation = useMutation({
    mutationFn: ({ id, pwd }: { id: string; pwd: string }) => resetAdminUserPassword(id, pwd),
    onSuccess: () => {
      toast.success('Đã đặt lại mật khẩu và thu hồi phiên đăng nhập cũ')
      setResettingUser(null)
      setResetPasswordValue('')
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể đặt lại mật khẩu')),
  })

  function openEdit(u: AdminUserItem) {
    setEditingUser(u)
    setEditFullName(u.fullName)
    setEditRole(u.role)
    setEditDepartment(u.department ?? '')
  }

  const ov = overviewQuery.data
  const totalPages = usersQuery.data ? Math.max(1, Math.ceil(usersQuery.data.total / usersQuery.data.size)) : 1

  return (
    <div className="space-y-6">
      <PurplePageHeader
        icon={Users}
        title="Quản lý Người dùng"
        breadcrumb="User Governance"
        actions={
          <Button
            onClick={() => setCreateOpen(true)}
            className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white shadow-md shadow-[#b66dff]/35 hover:opacity-95"
          >
            <Plus className="mr-1.5 size-4" />
            Cấp tài khoản mới
          </Button>
        }
      />

      {/* 3 Gradient Cards */}
      {ov && (
        <div className="grid gap-6 md:grid-cols-3">
          <PurpleGradientCard
            variant="purple"
            title="Tổng tài khoản"
            value={`${ov.totalUsers} User`}
            subtitle={`Admin: ${ov.usersByRole.admin ?? 0} · HR Manager: ${ov.usersByRole.hr_manager ?? 0}`}
            icon={Users}
          />
          <PurpleGradientCard
            variant="teal"
            title="Đang hoạt động"
            value={`${ov.activeUsers} Active`}
            subtitle={`Recruiter: ${ov.usersByRole.recruiter ?? 0} tài khoản`}
            icon={UserCheck}
          />
          <PurpleGradientCard
            variant="coral"
            title="Đã khóa / Chặn đăng ký"
            value={`${ov.inactiveUsers} Locked`}
            subtitle="Đăng ký công khai đang tạm ẩn"
            icon={Lock}
          />
        </div>
      )}

      {/* Filter & Data Table Card */}
      <PurpleSurfaceCard
        title={`Danh sách tài khoản (${usersQuery.data?.total ?? 0})`}
        subtitle="Quản trị viên cấp phát tài khoản, phân quyền RBAC và kiểm soát trạng thái hoạt động"
        headerRight={
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative w-60">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                placeholder="Tìm tên, email, phòng ban..."
                className="h-9 pl-9 text-xs"
              />
            </div>

            <Select
              value={roleFilter}
              onValueChange={(v) => {
                setRoleFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[140px] text-xs">
                <SelectValue placeholder="Vai trò" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả vai trò</SelectItem>
                <SelectItem value="admin">Admin</SelectItem>
                <SelectItem value="hr_manager">HR Manager</SelectItem>
                <SelectItem value="recruiter">Recruiter</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={statusFilter}
              onValueChange={(v) => {
                setStatusFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[145px] text-xs">
                <SelectValue placeholder="Trạng thái" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả trạng thái</SelectItem>
                <SelectItem value="active">Đang hoạt động</SelectItem>
                <SelectItem value="inactive">Đã khóa</SelectItem>
              </SelectContent>
            </Select>
          </div>
        }
      >
        {usersQuery.isLoading ? (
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
                  <TableHead>Người dùng</TableHead>
                  <TableHead>Vai trò</TableHead>
                  <TableHead>Phòng ban</TableHead>
                  <TableHead className="text-center">Đóng góp</TableHead>
                  <TableHead className="text-center">Kích hoạt</TableHead>
                  <TableHead className="text-right">Thao tác</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {usersQuery.data?.items.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={6} className="py-10 text-center text-sm text-muted-foreground">
                      Không tìm thấy người dùng phù hợp bộ lọc.
                    </TableCell>
                  </TableRow>
                )}
                {usersQuery.data?.items.map((u) => {
                  const isSelf = u.id === currentUser?.id
                  const hasActiveCampaigns = u.activeCampaignsCount > 0
                  const lockBlocked = isSelf || (u.isActive && hasActiveCampaigns)
                  return (
                    <TableRow key={u.id} className="border-slate-100 dark:border-slate-800">
                      <TableCell>
                        <div className="flex items-center gap-3">
                          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-[#f6effb] text-xs font-bold text-[#9a55ff] dark:bg-[#b66dff]/20 dark:text-[#da8cff]">
                            {(u.fullName || u.email).charAt(0).toUpperCase()}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 text-sm font-semibold">
                              <span className="truncate">{u.fullName}</span>
                              {isSelf && (
                                <Badge variant="outline" className="px-1.5 py-0 text-[10px] text-[#9a55ff] border-[#da8cff]">
                                  Bạn
                                </Badge>
                              )}
                            </div>
                            <div className="truncate text-xs text-[#8e94a9]">{u.email}</div>
                          </div>
                        </div>
                      </TableCell>
                      <TableCell>{renderRoleBadge(u.role)}</TableCell>
                      <TableCell className="text-xs text-[#6c7293] dark:text-slate-400">
                        {u.department || '—'}
                      </TableCell>
                      <TableCell className="text-center text-xs text-[#6c7293] dark:text-slate-400">
                        <div>
                          {u.campaignsCount} JD · {u.reviewsCount} duyệt
                        </div>
                        {hasActiveCampaigns && (
                          <div className="mt-0.5 text-[11px] font-medium text-[#07cdae]">
                            {u.activeCampaignsCount} đợt đang hoạt động
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="text-center">
                        <div
                          className="inline-flex items-center gap-2"
                          title={
                            u.isActive && hasActiveCampaigns
                              ? `Không thể khóa tài khoản vì đang có ${u.activeCampaignsCount} đợt tuyển dụng còn hoạt động`
                              : undefined
                          }
                        >
                          <Switch
                            checked={u.isActive}
                            disabled={lockBlocked || updateMutation.isPending}
                            onCheckedChange={(checked) =>
                              updateMutation.mutate({ id: u.id, payload: { isActive: checked } })
                            }
                          />
                          <span className="text-xs font-medium">
                            {u.isActive ? 'Mở' : 'Khóa'}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-8 hover:text-[#9a55ff]"
                            title="Chỉnh sửa thông tin"
                            onClick={() => openEdit(u)}
                          >
                            <Pencil className="size-3.5" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-8 hover:text-[#047edf]"
                            title="Đặt lại mật khẩu"
                            onClick={() => {
                              setResettingUser(u)
                              setResetPasswordValue('')
                            }}
                          >
                            <KeyRound className="size-3.5" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}

        {totalPages > 1 && (
          <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-muted-foreground dark:border-slate-800">
            <span>
              Trang {page} / {totalPages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Trước
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                Sau
              </Button>
            </div>
          </div>
        )}
      </PurpleSurfaceCard>

      {/* Create User Dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Cấp tài khoản nội bộ mới</DialogTitle>
            <DialogDescription>
              Tài khoản được kích hoạt ngay để đăng nhập vào cổng tương ứng với vai trò.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              createMutation.mutate({
                fullName: newFullName,
                email: newEmail,
                password: newPassword,
                role: newRole,
                department: newDepartment || null,
                isActive: true,
              })
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="create-fullname">Họ và tên</Label>
              <Input
                id="create-fullname"
                required
                value={newFullName}
                onChange={(e) => setNewFullName(e.target.value)}
                placeholder="Nguyễn Văn A"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="create-email">Email đăng nhập</Label>
              <Input
                id="create-email"
                type="email"
                required
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="hr.new@company.local"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="create-password">Mật khẩu khởi tạo (≥ 6 ký tự)</Label>
              <Input
                id="create-password"
                type="password"
                required
                minLength={6}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="••••••••"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label>Vai trò</Label>
                <Select value={newRole} onValueChange={(v) => setNewRole(v as AdminUserRole)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="recruiter">Recruiter</SelectItem>
                    <SelectItem value="hr_manager">HR Manager</SelectItem>
                    <SelectItem value="admin">Admin</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="create-dept">Phòng ban</Label>
                <Input
                  id="create-dept"
                  value={newDepartment}
                  onChange={(e) => setNewDepartment(e.target.value)}
                  placeholder="Engineering / HR"
                />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Hủy
              </Button>
              <Button
                type="submit"
                disabled={createMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {createMutation.isPending ? 'Đang tạo...' : 'Tạo tài khoản'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit User Dialog */}
      <Dialog open={Boolean(editingUser)} onOpenChange={(open) => !open && setEditingUser(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Chỉnh sửa người dùng</DialogTitle>
            <DialogDescription>{editingUser?.email}</DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              if (!editingUser) return
              updateMutation.mutate({
                id: editingUser.id,
                payload: {
                  fullName: editFullName,
                  role: editRole,
                  department: editDepartment || null,
                },
              })
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="edit-fullname">Họ và tên</Label>
              <Input
                id="edit-fullname"
                required
                value={editFullName}
                onChange={(e) => setEditFullName(e.target.value)}
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label>Vai trò</Label>
                <Select
                  value={editRole}
                  disabled={editingUser?.id === currentUser?.id}
                  onValueChange={(v) => setEditRole(v as AdminUserRole)}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="recruiter">Recruiter</SelectItem>
                    <SelectItem value="hr_manager">HR Manager</SelectItem>
                    <SelectItem value="admin">Admin</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="edit-dept">Phòng ban</Label>
                <Input
                  id="edit-dept"
                  value={editDepartment}
                  onChange={(e) => setEditDepartment(e.target.value)}
                />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditingUser(null)}>
                Hủy
              </Button>
              <Button
                type="submit"
                disabled={updateMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {updateMutation.isPending ? 'Đang lưu...' : 'Lưu thay đổi'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Reset Password Dialog */}
      <Dialog open={Boolean(resettingUser)} onOpenChange={(open) => !open && setResettingUser(null)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Đặt lại mật khẩu</DialogTitle>
            <DialogDescription>
              Đặt mật khẩu mới cho <strong>{resettingUser?.email}</strong> và buộc đăng nhập lại.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              if (!resettingUser) return
              resetPwdMutation.mutate({ id: resettingUser.id, pwd: resetPasswordValue })
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="reset-pwd">Mật khẩu mới (≥ 6 ký tự)</Label>
              <Input
                id="reset-pwd"
                type="password"
                required
                minLength={6}
                value={resetPasswordValue}
                onChange={(e) => setResetPasswordValue(e.target.value)}
                placeholder="Nhập mật khẩu mới"
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setResettingUser(null)}>
                Hủy
              </Button>
              <Button
                type="submit"
                disabled={resetPwdMutation.isPending}
                className="border-0 bg-gradient-to-r from-[#da8cff] to-[#9a55ff] text-white"
              >
                {resetPwdMutation.isPending ? 'Đang cập nhật...' : 'Xác nhận đặt lại'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
