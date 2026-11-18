import { Outlet } from 'react-router'
import { FileCheck2, ShieldCheck, Sparkles, Scale } from 'lucide-react'
import ModeToggle from '@/components/mode-toggle'

export default function AuthLayout() {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      {/* Branding panel — hiển thị trên desktop */}
      <div className="relative hidden lg:flex flex-col justify-between overflow-hidden bg-primary p-10 text-primary-foreground">
        {/* gradient overlay */}
        <div className="absolute inset-0 bg-gradient-to-br from-primary via-primary/95 to-slate-900" />

        {/* decorative background blurs */}
        <div className="absolute -top-24 -right-24 h-80 w-80 rounded-full bg-primary-foreground/10 blur-3xl" />
        <div className="absolute -bottom-32 -left-32 h-96 w-96 rounded-full bg-primary-foreground/10 blur-3xl" />

        {/* Logo & Brand Name */}
        <div className="relative z-10">
          <div className="flex items-center gap-3 text-xl font-bold tracking-tight">
            <div className="size-11 rounded-xl bg-primary-foreground/15 backdrop-blur-md flex items-center justify-center text-primary-foreground border border-primary-foreground/20 shadow-inner">
              <FileCheck2 className="size-6 text-emerald-300" />
            </div>
            <div>
              <span className="text-xl font-extrabold tracking-tight">
                Screening<span className="text-emerald-400">AI</span>
              </span>
              <span className="block text-[11px] font-medium text-primary-foreground/70 uppercase tracking-widest">
                Back Office Screening Agent • BO-01
              </span>
            </div>
          </div>
        </div>

        {/* Tagline & Features */}
        <div className="relative z-10 space-y-6">
          <blockquote className="space-y-3">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-primary-foreground/15 px-3 py-1 text-xs font-semibold backdrop-blur-md border border-primary-foreground/20">
              <Sparkles className="size-3.5 text-amber-300" />
              <span>AI Agent Sàng lọc & Chấm điểm CV theo JD</span>
            </div>
            <p className="text-2xl font-bold leading-snug tracking-tight">
              Tự động hóa bóc tách CV, đối soát hồ sơ & xếp hạng shortlist thông minh.
            </p>
            <p className="text-sm text-primary-foreground/80 leading-relaxed">
              Kết hợp khả năng đọc hiểu ngữ nghĩa của AI Agent với động cơ đối soát số học, hiệu lực thời gian và quy tắc nghiệp vụ 100% bằng code xác định.
            </p>
          </blockquote>

          <div className="grid gap-3 pt-2 text-sm text-primary-foreground/90">
            <div className="flex items-center gap-2.5">
              <div className="size-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]" />
              <span>Chuẩn hóa kỹ năng theo khung nghề nghiệp quốc tế ESCO / O*NET</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="size-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]" />
              <span>Đối soát lương, ngân sách & chứng từ 3 chiều bằng logic code xác định</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="size-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]" />
              <span>Bảo mật PII chống thiên vị & bắt buộc Human-In-The-Loop (HITL) duyệt shortlist</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="size-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]" />
              <span>Xếp hạng shortlist, giải thích lý do & sinh bộ câu hỏi phỏng vấn cá nhân hóa</span>
            </div>
          </div>

          <div className="flex items-center gap-4 pt-4 border-t border-primary-foreground/15 text-xs text-primary-foreground/70">
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="size-4 text-emerald-400" /> Audit Log & PII Masking
            </span>
            <span className="flex items-center gap-1.5">
              <Scale className="size-4 text-emerald-400" /> ESCO / O*NET Benchmark
            </span>
          </div>
        </div>
      </div>

      {/* Form area */}
      <div className="relative flex flex-col justify-center min-h-screen">
        {/* Theme mode toggle — góc trên phải */}
        <div className="absolute right-4 top-4 z-10">
          <ModeToggle />
        </div>

        {/* Nội dung form */}
        <div className="flex flex-1 items-center justify-center px-4 py-12 sm:px-8">
          <div className="w-full max-w-[440px] animate-in fade-in slide-in-from-bottom-4 duration-500">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  )
}
