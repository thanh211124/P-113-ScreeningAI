import { useState, type ComponentProps } from 'react'
import { Link } from 'react-router'
import { Eye, EyeOff, UserCheck, ShieldAlert } from 'lucide-react'
import { GoogleLogin } from '@react-oauth/google'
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
  FieldError,
  FieldGroup,
  FieldLabel,
} from '@/components/ui/field'
import {
  InputGroup,
  InputGroupButton,
  InputGroupInput,
} from '@/components/ui/input-group'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { ROUTES } from '@/constants/routes'

export type LoginFieldErrors = Record<string, string>

export interface LoginFormProps extends ComponentProps<typeof Card> {
  onSubmitForm?: (e: React.FormEvent<HTMLFormElement>) => void
  isLoading?: boolean
  error?: string | null
  fieldErrors?: LoginFieldErrors
  onFieldChange?: (field: string) => void
  onGoogleLogin?: (credentialResponse: { credential?: string }) => void
  onGoogleError?: () => void
}

export function LoginForm({
  onSubmitForm,
  isLoading,
  error,
  fieldErrors = {},
  onFieldChange,
  onGoogleLogin,
  onGoogleError,
  ...props
}: LoginFormProps) {
  const [showPassword, setShowPassword] = useState(false)
  const [emailValue, setEmailValue] = useState('')
  const [passwordValue, setPasswordValue] = useState('')
  const hasGoogleClientId = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID)

  function handleQuickFill(email: string, pass: string) {
    setEmailValue(email)
    setPasswordValue(pass)
    onFieldChange?.('email')
    onFieldChange?.('password')
  }

  return (
    <Card {...props}>
      <CardHeader className="space-y-1">
        <CardTitle className="text-2xl font-bold">Đăng nhập</CardTitle>
        <CardDescription>
          Truy cập hệ thống AI Agent Sàng lọc & Chấm điểm CV (BO-01)
        </CardDescription>
      </CardHeader>
      <CardContent>
        {/* Quick Demo Fill Buttons for Examiners */}
        <div className="mb-5 rounded-lg border border-dashed border-emerald-500/40 bg-emerald-500/5 p-3 text-xs">
          <p className="font-semibold text-emerald-700 dark:text-emerald-400 mb-2 flex items-center gap-1.5">
            <UserCheck className="size-3.5" /> Tài khoản mẫu (Demo Quick-Fill):
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="text-xs h-7 border-emerald-600/30 hover:bg-emerald-500/10"
              onClick={() => handleQuickFill('recruiter@company.local', 'Recruiter@123')}
            >
              Recruiter (Tuyển dụng)
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="text-xs h-7 border-emerald-600/30 hover:bg-emerald-500/10"
              onClick={() => handleQuickFill('hr.manager@company.local', 'Admin@123')}
            >
              HR Manager (Quản lý)
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="text-xs h-7 border-amber-600/30 text-amber-700 dark:text-amber-300 hover:bg-amber-500/10"
              onClick={() => handleQuickFill('admin@company.local', 'Admin@123')}
            >
              Admin (Quản trị)
            </Button>
          </div>
        </div>

        <form onSubmit={onSubmitForm}>
          {error && (
            <Alert variant="destructive" className="mb-4">
              <ShieldAlert className="size-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <FieldGroup>
            <Field data-invalid={!!fieldErrors.email}>
              <FieldLabel htmlFor="email">Email</FieldLabel>
              <Input
                id="email"
                name="email"
                type="email"
                value={emailValue}
                placeholder="recruiter@company.local"
                autoComplete="email"
                required
                disabled={isLoading}
                aria-invalid={!!fieldErrors.email}
                onChange={(e) => {
                  setEmailValue(e.target.value)
                  onFieldChange?.('email')
                }}
              />
              <FieldError>{fieldErrors.email}</FieldError>
            </Field>

            <Field data-invalid={!!fieldErrors.password}>
              <div className="flex items-center">
                <FieldLabel htmlFor="password">Mật khẩu</FieldLabel>
                <Link
                  to={ROUTES.forgotPassword}
                  className="ml-auto inline-block text-xs text-primary underline-offset-4 hover:underline"
                >
                  Quên mật khẩu?
                </Link>
              </div>
              <InputGroup>
                <InputGroupInput
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  value={passwordValue}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  required
                  disabled={isLoading}
                  aria-invalid={!!fieldErrors.password}
                  onChange={(e) => {
                    setPasswordValue(e.target.value)
                    onFieldChange?.('password')
                  }}
                />
                <InputGroupButton
                  type="button"
                  variant="ghost"
                  aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? <EyeOff /> : <Eye />}
                </InputGroupButton>
              </InputGroup>
              <FieldError>{fieldErrors.password}</FieldError>
            </Field>

            <Button type="submit" className="w-full mt-2" disabled={isLoading}>
              {isLoading ? <Spinner className="size-4 mr-2" /> : 'Đăng nhập'}
            </Button>

            {hasGoogleClientId && onGoogleLogin && (
              <>
                <div className="relative my-2 text-center text-sm after:absolute after:inset-0 after:top-1/2 after:z-0 after:flex after:items-center after:border-t after:border-border">
                  <span className="relative z-10 bg-card px-2 text-muted-foreground text-xs uppercase">
                    Hoặc
                  </span>
                </div>
                <div className="flex justify-center">
                  <GoogleLogin
                    onSuccess={onGoogleLogin}
                    onError={onGoogleError}
                    text="signin_with"
                    shape="rectangular"
                  />
                </div>
              </>
            )}

            {/* Đăng ký công khai tạm ẩn — tài khoản được cấp phát qua Admin Console */}
            <p className="text-center text-xs text-muted-foreground pt-2">
              Tài khoản nội bộ được cấp phát bởi Quản trị viên hệ thống.
            </p>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  )
}

export default LoginForm
