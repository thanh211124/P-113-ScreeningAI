import { useState } from 'react'
import {
  User,
  Shield,
  LogOut,
} from 'lucide-react'
import { toast } from 'sonner'
import { useNavigate } from 'react-router'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { useAuth } from '@/hooks/use-auth'
import { logoutAllSessions } from '@/api/auth'
import { ROUTES } from '@/constants/routes'

export default function SettingsPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [loggingOutAll, setLoggingOutAll] = useState(false)

  async function handleLogoutAll() {
    if (!confirm('Bạn có chắc chắn muốn đăng xuất khỏi tất cả các thiết bị không?')) return
    setLoggingOutAll(true)
    try {
      await logoutAllSessions()
      toast.success('Đã đăng xuất khỏi mọi thiết bị')
      void navigate(ROUTES.login, { replace: true })
    } catch {
      toast.error('Không thể đăng xuất tất cả thiết bị')
    } finally {
      setLoggingOutAll(false)
    }
  }

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-foreground">Cài đặt tài khoản</h1>
        <p className="text-sm text-muted-foreground">Quản lý thông tin tài khoản và bảo mật phiên đăng nhập</p>
      </div>

      <div className="grid gap-6">
        {/* Profile Info */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <User className="size-4.5 text-primary" /> Thông tin cá nhân
            </CardTitle>
            <CardDescription>Thông tin hồ sơ được đồng bộ từ Neon PostgreSQL</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="fullName">Họ và tên</Label>
                <Input id="fullName" value={user?.fullName || ''} readOnly className="bg-muted/50" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input id="email" value={user?.email || ''} readOnly className="bg-muted/50 font-mono text-xs" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="role">Vai trò</Label>
                <Input id="role" value={user?.role?.toUpperCase() || ''} readOnly className="bg-muted/50 font-semibold uppercase text-xs" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="userId">Mã định danh (User ID)</Label>
                <Input id="userId" value={user?.id || ''} readOnly className="bg-muted/50 font-mono text-xs" />
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Security & Sessions */}
        <Card className="border-destructive/30">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Shield className="size-4.5 text-destructive" /> Bảo mật & Phiên làm việc
            </CardTitle>
            <CardDescription>Quản lý các phiên đăng nhập và thu hồi token trên mọi thiết bị</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="rounded-lg border border-border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <p className="text-sm font-semibold text-foreground">Đăng xuất toàn bộ thiết bị</p>
                <p className="text-xs text-muted-foreground">
                  Thu hồi toàn bộ Refresh Tokens đã cấp trong database và buộc mọi thiết bị khác phải đăng nhập lại.
                </p>
              </div>
              <Button
                variant="destructive"
                size="sm"
                disabled={loggingOutAll}
                onClick={() => void handleLogoutAll()}
                className="shrink-0"
              >
                {loggingOutAll ? <Spinner className="size-4 mr-2" /> : <LogOut className="size-4 mr-2" />}
                Đăng xuất tất cả
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
