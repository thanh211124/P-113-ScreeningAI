import { useState } from 'react'
import { ChevronDown, ChevronRight, ExternalLink, Link2, Lock, ShieldAlert, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  CERT_CHECK_STATUS_META,
  CERT_IDENTIFIER_LABELS,
  CERT_REQUIREMENT_STATUS_META,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { useCertificateLinkUrls } from '@/hooks/use-screenings'
import { formatDate } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ScreeningDetail } from '@/types/api'

interface CertificateCheckPanelProps {
  campaignId: string
  detail: ScreeningDetail
  className?: string
}

const BADGE = 'h-5 px-1.5 text-[10px]'

/** Kết quả kiểm tra chứng chỉ do backend tính (certificate_verifier.py) — chỉ hiển thị, không tự suy luận. */
export default function CertificateCheckPanel({ campaignId, detail, className }: CertificateCheckPanelProps) {
  const checks = detail.attachments.map((att) => att.verification).filter((v) => v != null)
  const links = detail.certificateLinks ?? []
  const mentions = (detail.certificateMentions ?? []).filter((m) => !m.superseded)
  const requirements = detail.flags.certificateRequirements
  const reqItems = requirements?.items ?? []
  const canOpenLinks = detail.hitlStatus === 'final_shortlisted'
  const linkUrls = useCertificateLinkUrls(campaignId, detail.id)

  const problemCount =
    checks.filter((c) => c.status !== 'verified' || c.isExpired).length +
    links.filter((l) => l.isSuspicious).length +
    mentions.filter((m) => m.isExpired).length +
    (requirements?.mandatoryUnmet.length ?? 0)
  const [open, setOpen] = useState(problemCount > 0)

  if (checks.length === 0 && reqItems.length === 0 && links.length === 0 && mentions.length === 0) return null

  const openLink = (index: number, suspicious: boolean) => {
    if (
      suspicious &&
      !window.confirm('Link này không thuộc nền tảng chứng chỉ đã biết và có thể là trang giả mạo. Vẫn mở?')
    ) {
      return
    }
    linkUrls.mutate(undefined, {
      onSuccess: (data) => {
        const found = data.items.find((it) => it.index === index)
        if (!found) {
          toast.error('Không tìm thấy link trong CV gốc.')
          return
        }
        window.open(found.url, '_blank', 'noopener,noreferrer')
      },
      onError: (err) => toast.error(getErrorMessage(err)),
    })
  }

  return (
    <div className={cn('shrink-0 rounded-md border bg-muted/20 text-xs', className)}>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="h-8 w-full justify-start gap-1.5 px-2 text-xs font-medium"
        onClick={() => setOpen((v) => !v)}
      >
        {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        {problemCount > 0 ? (
          <ShieldAlert className="size-3.5 text-amber-600" />
        ) : (
          <ShieldCheck className="size-3.5 text-emerald-600" />
        )}
        Kiểm tra chứng chỉ
        <span className="font-normal text-muted-foreground">
          {problemCount > 0 ? `· ${problemCount} mục cần kiểm tra` : '· không phát hiện vấn đề'}
        </span>
      </Button>

      {open && (
        <div className="max-h-72 space-y-3 overflow-y-auto border-t px-3 py-2">
          {checks.length > 0 && (
            <section className="space-y-2">
              <p className="font-medium">Tệp chứng chỉ đính kèm</p>
              <ul className="space-y-2">
                {checks.map((c) => {
                  const meta = CERT_CHECK_STATUS_META[c.status]
                  const details = [
                    c.score != null ? `Điểm ${c.score}` : null,
                    c.issueDate ? `Cấp ${formatDate(c.issueDate)}` : null,
                    c.expiryDate ? `${c.expiryInferred ? 'Hạn (ước tính)' : 'Hạn'} ${formatDate(c.expiryDate)}` : null,
                    c.credentialIdMasked ? `Mã ${c.credentialIdMasked}` : null,
                  ].filter(Boolean)
                  return (
                    <li key={c.index} className="space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-medium">
                          Tệp #{c.index}
                          {c.certType ? ` · ${c.certType}` : ''}
                        </span>
                        <Badge variant="outline" className={cn(BADGE, meta.className)}>
                          {meta.label}
                        </Badge>
                        {c.isExpired && (
                          <Badge variant="outline" className={cn(BADGE, CERT_CHECK_STATUS_META.name_mismatch.className)}>
                            Hết hạn
                          </Badge>
                        )}
                      </div>
                      {details.length > 0 && <p className="text-muted-foreground">{details.join(' · ')}</p>}
                      {c.identifiersMatched.length > 0 && (
                        <p className="text-muted-foreground">
                          Khớp CV theo: {c.identifiersMatched.map((i) => CERT_IDENTIFIER_LABELS[i] ?? i).join(', ')}
                        </p>
                      )}
                      {c.reasons.map((r) => (
                        <p key={r} className="text-amber-700 dark:text-amber-300">
                          {r}
                        </p>
                      ))}
                      {c.verifyHint && <p className="italic text-muted-foreground">Tra cứu: {c.verifyHint}</p>}
                    </li>
                  )
                })}
              </ul>
            </section>
          )}

          {links.length > 0 && (
            <section className="space-y-1.5">
              <p className="flex items-center gap-1 font-medium">
                <Link2 className="size-3.5" /> Link chứng chỉ trong CV
              </p>
              <ul className="space-y-1.5">
                {links.map((l) => (
                  <li key={l.index} className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-medium">
                        Link #{l.index}
                        {l.certType ? ` · ${l.certType}` : ''}
                      </span>
                      <Badge
                        variant="outline"
                        className={cn(
                          BADGE,
                          l.isSuspicious
                            ? CERT_CHECK_STATUS_META.name_mismatch.className
                            : CERT_CHECK_STATUS_META.unconfirmed.className,
                        )}
                      >
                        {l.isSuspicious
                          ? l.imitates
                            ? `Nghi giả dạng ${l.imitates}`
                            : 'Nền tảng lạ'
                          : `${l.platform} · chưa kiểm tra`}
                      </Badge>
                      <Button
                        type="button"
                        size="sm"
                        variant={l.isSuspicious ? 'destructive' : 'outline'}
                        className="h-6 px-2 text-[11px]"
                        disabled={!canOpenLinks || linkUrls.isPending}
                        title={canOpenLinks ? 'Mở link (ghi audit log)' : 'Link chứa thông tin định danh — mở sau khi chốt Shortlist'}
                        onClick={() => openLink(l.index, l.isSuspicious)}
                      >
                        {canOpenLinks ? <ExternalLink className="mr-1 size-3" /> : <Lock className="mr-1 size-3" />}
                        Mở link
                      </Button>
                    </div>
                    {l.context && <p className="text-muted-foreground">{l.context}</p>}
                  </li>
                ))}
              </ul>
              {!canOpenLinks && (
                <p className="text-[11px] text-muted-foreground">
                  URL đã được che vì thường chứa họ tên ứng viên. Có thể mở sau khi HR Manager chốt Shortlist.
                </p>
              )}
            </section>
          )}

          {mentions.length > 0 && (
            <section className="space-y-1.5">
              <p className="font-medium">Chứng chỉ ghi trong CV (tự khai)</p>
              <ul className="space-y-1">
                {mentions.map((m) => (
                  <li key={m.index} className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium">{m.certType}</span>
                    {m.score != null && <span className="text-muted-foreground">điểm {m.score}</span>}
                    {m.expiryDate ? (
                      <Badge
                        variant="outline"
                        className={cn(
                          BADGE,
                          m.isExpired
                            ? CERT_CHECK_STATUS_META.name_mismatch.className
                            : CERT_CHECK_STATUS_META.verified.className,
                        )}
                      >
                        {m.isExpired ? 'Hết hạn' : 'Còn hạn'} {m.expiryInferred ? '(ước tính) ' : ''}
                        {formatDate(m.expiryDate)}
                      </Badge>
                    ) : (
                      <span className="text-muted-foreground">không rõ hạn</span>
                    )}
                    {m.hasLink && <Link2 className="size-3 text-muted-foreground" />}
                    <span className="w-full truncate text-muted-foreground" title={m.line}>
                      {m.line}
                    </span>
                  </li>
                ))}
              </ul>
              {detail.certificateReferenceDate && (
                <p className="text-[11px] text-muted-foreground">
                  Hạn tính theo ngày tải CV lên ({formatDate(detail.certificateReferenceDate)}).
                </p>
              )}
            </section>
          )}

          {reqItems.length > 0 && (
            <section className="space-y-1.5">
              <p className="font-medium">Đối chiếu yêu cầu chứng chỉ của JD</p>
              <ul className="space-y-1">
                {reqItems.map((it) => {
                  const meta = CERT_REQUIREMENT_STATUS_META[it.status]
                  return (
                    <li key={it.name} className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="outline" className={cn(BADGE, meta.className)}>
                        {meta.label}
                      </Badge>
                      <span className="font-medium">
                        {it.name}
                        {it.minScore != null ? ` ≥ ${it.minScore}` : ''}
                      </span>
                      <span className="text-muted-foreground">
                        {it.isMandatory ? 'Bắt buộc' : 'Ưu tiên'}
                        {it.alternativeGroup ? ` · nhóm thay thế ${it.alternativeGroup} (chỉ cần 1)` : ''}
                        {it.acceptExpired ? ' · chấp nhận hết hạn' : ''}
                      </span>
                      <span className="w-full text-muted-foreground">{it.note}</span>
                    </li>
                  )
                })}
              </ul>
              <p className="text-[11px] text-muted-foreground">
                Chỉ để tham khảo — không phải luật loại cứng. Recruiter mở file gốc / link để xác minh trước khi quyết định.
              </p>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
