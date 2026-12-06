import { useState } from 'react'
import { Link } from 'react-router'
import { Eye, EyeOff, UserCheck, Shield } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
  FieldSeparator,
} from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupInput,
} from '@/components/ui/input-group'
import { Spinner } from '@/components/ui/spinner'
import GoogleLoginButton from '@/components/google-login-button'
import { ROUTES } from '@/constants/routes'
import { ROLES, type UserRole } from '@/constants/roles'

export interface SignupFieldErrors {
  fullName?: string
  email?: string
  password?: string
  confirmPassword?: string
  role?: string
}

interface SignupFormProps extends React.ComponentProps<typeof Card> {
  onSubmitForm?: (e: React.FormEvent<HTMLFormElement>) => void
  isLoading?: boolean
  error?: string
  fieldErrors?: SignupFieldErrors
  onFieldChange?: (field: keyof SignupFieldErrors) => void
  onGoogleLogin?: (credential: string) => void | Promise<void>
  onGoogleError?: () => void
}

export function SignupForm({
  onSubmitForm,
  isLoading = false,
  error,
  fieldErrors = {},
  onFieldChange,
  onGoogleLogin,
  onGoogleError,
  ...props
}: SignupFormProps) {
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [selectedRole, setSelectedRole] = useState<UserRole>(ROLES.RECRUITER)
  const hasGoogleClientId = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID)

  return (
    <Card {...props}>
      <CardHeader className="space-y-1">
        <CardTitle className="text-2xl font-bold">Tạo tài khoản</CardTitle>
        <CardDescription>
          Đăng ký để sử dụng hệ thống Sàng lọc CV & Quản lý Tuyển dụng
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmitForm}>
          {error && (
            <Alert variant="destructive" className="mb-4">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <FieldGroup>
            {/* Full Name */}
            <Field data-invalid={!!fieldErrors.fullName}>
              <FieldLabel htmlFor="name">Họ và tên</FieldLabel>
              <Input
                id="name"
                name="fullName"
                type="text"
                placeholder="Nguyễn Văn A"
                autoComplete="name"
                required
                disabled={isLoading}
                aria-invalid={!!fieldErrors.fullName}
                onChange={() => onFieldChange?.('fullName')}
              />
              <FieldError>{fieldErrors.fullName}</FieldError>
            </Field>

            {/* Email */}
            <Field data-invalid={!!fieldErrors.email}>
              <FieldLabel htmlFor="email">Email công việc</FieldLabel>
              <Input
                id="email"
                name="email"
                type="email"
                placeholder="recruiter@company.com"
                autoComplete="email"
                required
                disabled={isLoading}
                aria-invalid={!!fieldErrors.email}
                onChange={() => onFieldChange?.('email')}
              />
              <FieldError>{fieldErrors.email}</FieldError>
            </Field>

            {/* Role selection according to BO-01 requirements */}
            <Field>
              <FieldLabel>Vai trò trong hệ thống</FieldLabel>
              <input type="hidden" name="role" value={selectedRole} />
              <div className="grid grid-cols-2 gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => setSelectedRole(ROLES.RECRUITER)}
                  className={`flex flex-col items-start gap-1 p-3 rounded-lg border text-left transition-all ${
                    selectedRole === ROLES.RECRUITER
                      ? 'border-emerald-500 bg-emerald-500/10 text-emerald-950 dark:text-emerald-100 ring-1 ring-emerald-500'
                      : 'border-border hover:bg-muted/50 text-muted-foreground'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold text-xs text-foreground">
                    <UserCheck className="size-3.5 text-emerald-600 dark:text-emerald-400" />
                    <span>Recruiter</span>
                  </div>
                  <span className="text-[11px] leading-tight text-muted-foreground">
                    Sàng lọc, tải CV/JD & xem gợi ý shortlist
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setSelectedRole(ROLES.HR_MANAGER)}
                  className={`flex flex-col items-start gap-1 p-3 rounded-lg border text-left transition-all ${
                    selectedRole === ROLES.HR_MANAGER
                      ? 'border-blue-500 bg-blue-500/10 text-blue-950 dark:text-blue-100 ring-1 ring-blue-500'
                      : 'border-border hover:bg-muted/50 text-muted-foreground'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold text-xs text-foreground">
                    <Shield className="size-3.5 text-blue-600 dark:text-blue-400" />
                    <span>HR Manager</span>
                  </div>
                  <span className="text-[11px] leading-tight text-muted-foreground">
                    Duyệt HITL, quyết định shortlist & tiêu chí
                  </span>
                </button>
              </div>
            </Field>

            {/* Password */}
            <Field data-invalid={!!fieldErrors.password}>
              <FieldLabel htmlFor="password">Mật khẩu</FieldLabel>
              <InputGroup>
                <InputGroupInput
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  placeholder="Tối thiểu 6 ký tự"
                  required
                  disabled={isLoading}
                  aria-invalid={!!fieldErrors.password}
                  onChange={() => onFieldChange?.('password')}
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupButton
                    size="icon-xs"
                    onClick={() => setShowPassword(!showPassword)}
                    tabIndex={-1}
                    aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  >
                    {showPassword ? <EyeOff /> : <Eye />}
                  </InputGroupButton>
                </InputGroupAddon>
              </InputGroup>
              <FieldError>{fieldErrors.password}</FieldError>
            </Field>

            {/* Confirm Password */}
            <Field data-invalid={!!fieldErrors.confirmPassword}>
              <FieldLabel htmlFor="confirm-password">Xác nhận mật khẩu</FieldLabel>
              <InputGroup>
                <InputGroupInput
                  id="confirm-password"
                  name="confirmPassword"
                  type={showConfirm ? 'text' : 'password'}
                  autoComplete="new-password"
                  placeholder="Nhập lại mật khẩu"
                  required
                  disabled={isLoading}
                  aria-invalid={!!fieldErrors.confirmPassword}
                  onChange={() => onFieldChange?.('confirmPassword')}
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupButton
                    size="icon-xs"
                    onClick={() => setShowConfirm(!showConfirm)}
                    tabIndex={-1}
                    aria-label={showConfirm ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  >
                    {showConfirm ? <EyeOff /> : <Eye />}
                  </InputGroupButton>
                </InputGroupAddon>
              </InputGroup>
              <FieldError>{fieldErrors.confirmPassword}</FieldError>
            </Field>

            {/* Actions */}
            <Field>
              <Button type="submit" className="w-full mt-2" disabled={isLoading}>
                {isLoading && <Spinner className="size-4 mr-2" />}
                Tạo tài khoản
              </Button>
            </Field>
            {hasGoogleClientId && (
              <>
                <FieldSeparator>Hoặc tiếp tục với</FieldSeparator>
                <Field>
                  <GoogleLoginButton
                    label="Đăng ký với Google"
                    onCredential={(credential) => onGoogleLogin?.(credential)}
                    onError={onGoogleError}
                    disabled={isLoading}
                  />
                </Field>
              </>
            )}
            <FieldDescription className="text-center pt-2">
              Đã có tài khoản?{' '}
              <Link
                to={ROUTES.login}
                className="font-medium underline underline-offset-4 hover:text-primary"
              >
                Đăng nhập
              </Link>
            </FieldDescription>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  )
}
