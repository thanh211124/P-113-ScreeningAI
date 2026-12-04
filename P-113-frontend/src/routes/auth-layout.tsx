import { Outlet } from 'react-router'
import {
  BrainCircuit,
  Layers,
  Lock,
  MailCheck,
  ScanText,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import ModeToggle from '@/components/mode-toggle'

const HIGHLIGHTS = [
  {
    icon: ScanText,
    title: 'Hybrid OCR & Batch CV',
    desc: 'Xử lý hàng loạt PDF, DOCX & ảnh scan tự động.',
    color: 'text-[#da8cff]',
  },
  {
    icon: Lock,
    title: 'Blind Mode & PII Vault',
    desc: 'Ẩn danh thông tin nhạy cảm, chấm điểm công bằng.',
    color: 'text-[#07cdae]',
  },
  {
    icon: BrainCircuit,
    title: 'RAG & Giải thích XAI',
    desc: 'Đối chiếu JD chuẩn kèm trích dẫn nguyên văn từ CV.',
    color: 'text-[#60a5fa]',
  },
  {
    icon: MailCheck,
    title: 'Phỏng vấn & Lịch .ics',
    desc: 'Sinh câu hỏi cá nhân hóa & gửi thư mời tự động.',
    color: 'text-[#fe9496]',
  },
] as const

export default function AuthLayout() {
  return (
    <div className="grid min-h-screen bg-[#f8f6fb] lg:grid-cols-12 dark:bg-[#0d1017]">
      {/* Left Hero Showcase Panel */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-gradient-to-br from-[#130d26] via-[#1e1342] to-[#0f172a] p-10 text-white lg:col-span-7 lg:flex xl:p-14">
        {/* Ambient Glow Orbs */}
        <div className="pointer-events-none absolute -right-24 -top-24 size-96 rounded-full bg-[#b66dff]/25 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-28 -left-20 size-96 rounded-full bg-[#07cdae]/15 blur-3xl" />
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.06]"
          style={{
            backgroundImage: 'radial-gradient(#ffffff 1px, transparent 1px)',
            backgroundSize: '24px 24px',
          }}
        />

        {/* Brand Identity (đồng bộ icon Layers + ScreeningAI) */}
        <div className="relative z-10 flex items-center gap-3">
          <div className="flex size-11 items-center justify-center rounded-2xl bg-white/10 ring-1 ring-white/20 backdrop-blur-md">
            <Layers className="size-6 text-[#da8cff]" />
          </div>
          <div>
            <span className="bg-gradient-to-r from-[#e6b3ff] via-[#c78cff] to-[#9a55ff] bg-clip-text text-2xl font-extrabold tracking-tight text-transparent">
              ScreeningAI
            </span>
            <span className="block text-[11px] font-medium uppercase tracking-[0.2em] text-purple-200/70">
              AI Recruitment Platform
            </span>
          </div>
        </div>

        {/* Center Headline & Feature Bento Grid */}
        <div className="relative z-10 my-auto max-w-xl space-y-7 py-8">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-2 rounded-full border border-purple-400/25 bg-purple-500/15 px-3.5 py-1.5 text-xs font-semibold text-purple-200 backdrop-blur-md">
              <Sparkles className="size-3.5 text-[#da8cff]" />
              <span>AI Agent Sàng lọc &amp; Đánh giá Hồ sơ thông minh</span>
            </div>

            <h1 className="text-3xl font-extrabold leading-[1.2] tracking-tight xl:text-4xl">
              Tuyển dụng chính xác hơn,{' '}
              <span className="bg-gradient-to-r from-[#da8cff] via-[#90caf9] to-[#07cdae] bg-clip-text text-transparent">
                minh bạch từ CV đầu tiên.
              </span>
            </h1>

            <p className="text-sm leading-relaxed text-slate-300/90 sm:text-[15px]">
              Kết hợp sức mạnh suy luận ngữ nghĩa của LangGraph Agent với động cơ kiểm tra quy tắc xác định,
              bảo vệ PII chuẩn doanh nghiệp và quy trình duyệt Maker–Checker.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3.5">
            {HIGHLIGHTS.map((item) => (
              <div
                key={item.title}
                className="rounded-2xl border border-white/10 bg-white/[0.06] p-4 backdrop-blur-md transition-colors hover:bg-white/[0.09]"
              >
                <item.icon className={`size-5 ${item.color}`} />
                <h3 className="mt-2.5 text-sm font-bold text-white">{item.title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-300/80">{item.desc}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Footer Trust Strip */}
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-4 border-t border-white/10 pt-5 text-xs text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="size-4 text-[#07cdae]" />
            Audit Log &amp; PII Masking bảo mật nội bộ
          </span>
          <span>ESCO / O*NET Standard Taxonomy</span>
        </div>
      </div>

      {/* Right Login Form Panel */}
      <div className="relative flex min-h-screen flex-col justify-center lg:col-span-5">
        <div className="absolute right-5 top-5 z-10">
          <ModeToggle />
        </div>

        <div className="flex flex-1 flex-col items-center justify-center px-5 py-12 sm:px-10">
          {/* Mobile Brand Header */}
          <div className="mb-7 flex items-center gap-2.5 lg:hidden">
            <Layers className="size-7 text-[#b66dff]" />
            <span className="bg-gradient-to-r from-[#da8cff] to-[#9a55ff] bg-clip-text text-2xl font-extrabold tracking-tight text-transparent">
              ScreeningAI
            </span>
          </div>

          <div className="w-full max-w-[420px] animate-in fade-in slide-in-from-bottom-4 duration-500">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  )
}
