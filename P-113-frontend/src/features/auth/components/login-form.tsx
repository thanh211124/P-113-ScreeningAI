import { useState, type ComponentProps } from 'react'
import { Link } from 'react-router'
import { Eye, EyeOff, Lock, Mail, ShieldAlert, Sparkles } from 'lucide-react'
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
    <Card
      {...props}
      className="rounded-2xl border-slate-200/80 bg-white/95 shadow-xl shadow-purple-900/5 backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/95"
    >
      <CardHeader className="space-y-1.5 pb-4">
        <CardTitle className="text-2xl font-extrabold tracking-tight text-slate-900 dark:text-white">
          Đăng nhập
        </CardTitle>
        <CardDescription className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
          Nhập thông tin tài khoản nội bộ để truy cập không gian làm việc ScreeningAI.
        </CardDescription>
      </CardHeader>

      <CardContent className="space-y-5">
        {/* Quick Demo Fill Bar */}
        <div className="rounded-xl border border-purple-200/70 bg-purple-50/50 p-3 dark:border-purple-500/20 dark:bg-purple-500/10">
          <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#9a55ff] dark:text-[#da8cff]">
            <Sparkles className="size-3.5" />
            Điền nhanh tài khoản trải nghiệm
          </p>
          <div className="grid grid-cols-3 gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 border-slate-200 bg-white text-[11px] font-semibold hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700 dark:border-slate-700 dark:bg-slate-900"
              onClick={() => handleQuickFill('recruiter@company.local', 'Recruiter@123')}
            >
              Recruiter
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 border-slate-200 bg-white text-[11px] font-semibold hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 dark:border-slate-700 dark:bg-slate-900"
              onClick={() => handleQuickFill('hr.manager@company.local', 'Admin@123')}
            >
              HR Manager
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-8 border-slate-200 bg-white text-[11px] font-semibold hover:border-purple-300 hover:bg-purple-50 hover:text-[#9a55ff] dark:border-slate-700 dark:bg-slate-900"
              onClick={() => handleQuickFill('admin@company.local', 'Admin@123')}
            >
              Admin
            </Button>
          </div>
        </div>

        <form onSubmit={onSubmitForm}>
          {error && (
            <Alert variant="destructive" className="mb-4 rounded-xl">
              <ShieldAlert className="size-4" />
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          <FieldGroup className="gap-4">
            <Field data-invalid={!!fieldErrors.email}>
              <FieldLabel htmlFor="email" className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                Email công việc
              </FieldLabel>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
                <Input
                  id="email"
                  name="email"
                  type="email"
                  value={emailValue}
                  placeholder="name@company.local"
                  autoComplete="email"
                  required
                  disabled={isLoading}
                  aria-invalid={!!fieldErrors.email}
                  className="h-11 rounded-xl pl-9"
                  onChange={(e) => {
                    setEmailValue(e.target.value)
                    onFieldChange?.('email')
                  }}
                />
              </div>
              <FieldError>{fieldErrors.email}</FieldError>
            </Field>

            <Field data-invalid={!!fieldErrors.password}>
              <div className="flex items-center">
                <FieldLabel htmlFor="password" className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Mật khẩu
                </FieldLabel>
                <Link
                  to={ROUTES.forgotPassword}
                  className="ml-auto inline-block text-xs font-medium text-[#9a55ff] underline-offset-4 hover:underline dark:text-[#da8cff]"
                >
                  Quên mật khẩu?
                </Link>
              </div>
              <InputGroup className="h-11 rounded-xl">
                <span className="flex items-center pl-3 text-slate-400">
                  <Lock className="size-4" />
                </span>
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
                  {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </InputGroupButton>
              </InputGroup>
              <FieldError>{fieldErrors.password}</FieldError>
            </Field>

            <Button
              type="submit"
              disabled={isLoading}
              className="mt-1 h-11 w-full rounded-xl border-0 bg-gradient-to-r from-[#b66dff] via-[#9a55ff] to-[#7c3aed] text-sm font-semibold text-white shadow-md shadow-purple-500/25 transition-all hover:opacity-95"
            >
              {isLoading ? <Spinner className="mr-2 size-4" /> : 'Đăng nhập vào hệ thống'}
            </Button>

            {hasGoogleClientId && onGoogleLogin && (
              <>
                <div className="relative my-1 text-center text-sm after:absolute after:inset-0 after:top-1/2 after:z-0 after:flex after:items-center after:border-t after:border-border">
                  <span className="relative z-10 bg-card px-2.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    Hoặc tiếp tục với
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

            <p className="pt-1 text-center text-[11px] text-slate-400 dark:text-slate-500">
              Tài khoản nội bộ được cấp phát &amp; quản lý bởi Quản trị viên hệ thống.
            </p>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  )
}

export default LoginForm
