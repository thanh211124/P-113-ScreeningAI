import { useState } from 'react'
import { Pencil, X } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import SkillBadges from '@/features/campaigns/components/skill-badges'
import { getErrorMessage } from '@/api/api-error'
import { useUpdateCampaign } from '@/hooks/use-campaigns'

interface SkillEditorProps {
  campaignId: string
  mandatory: string[]
  preferred: string[]
  /** Câu căn cứ AI trích từ JD — hiện khi rê chuột lên kỹ năng. */
  evidence?: Record<string, string>
  disabled?: boolean
}

type Group = 'mandatory' | 'preferred'

const GROUP_TITLES: Record<Group, string> = {
  mandatory: 'Bắt buộc (must-have)',
  preferred: 'Ưu tiên (nice-to-have)',
}

function addSkill(list: string[], raw: string): string[] {
  const names = raw.split(',').map((s) => s.trim()).filter(Boolean)
  const next = [...list]
  for (const name of names) {
    if (!next.some((s) => s.toLowerCase() === name.toLowerCase())) next.push(name)
  }
  return next
}

/** Recruiter rà soát và chỉnh kỹ năng do parser bóc tách (HITL) trước khi mở đợt. */
export default function SkillEditor({ campaignId, mandatory, preferred, evidence, disabled }: SkillEditorProps) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<Record<Group, string[]>>({ mandatory, preferred })
  const [inputs, setInputs] = useState<Record<Group, string>>({ mandatory: '', preferred: '' })
  const update = useUpdateCampaign(campaignId)

  function startEditing() {
    setDraft({ mandatory, preferred })
    setInputs({ mandatory: '', preferred: '' })
    setEditing(true)
  }

  function commitInput(group: Group) {
    if (!inputs[group].trim()) return
    setDraft((d) => ({ ...d, [group]: addSkill(d[group], inputs[group]) }))
    setInputs((i) => ({ ...i, [group]: '' }))
  }

  function save() {
    // Gộp nốt phần đang gõ dở để không mất dữ liệu khi bấm Lưu ngay.
    const finalDraft = {
      mandatory: addSkill(draft.mandatory, inputs.mandatory),
      preferred: addSkill(draft.preferred, inputs.preferred),
    }
    update.mutate(
      { jd: { mandatorySkills: finalDraft.mandatory, preferredSkills: finalDraft.preferred } },
      {
        onSuccess: () => {
          toast.success('Đã lưu danh sách kỹ năng')
          setEditing(false)
        },
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  }

  if (!editing) {
    return (
      <div className="space-y-4">
        <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
          <div className="min-w-0 space-y-1.5">
            <p className="text-xs text-muted-foreground">{GROUP_TITLES.mandatory}</p>
            <SkillBadges skills={mandatory} variant="default" evidence={evidence} />
          </div>
          <div className="min-w-0 space-y-1.5">
            <p className="text-xs text-muted-foreground">{GROUP_TITLES.preferred}</p>
            <SkillBadges skills={preferred} variant="outline" evidence={evidence} />
          </div>
        </div>
        <Button variant="outline" size="sm" onClick={startEditing} disabled={disabled}>
          <Pencil /> Chỉnh kỹ năng
        </Button>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
        {(['mandatory', 'preferred'] as Group[]).map((group) => (
          <div key={group} className="min-w-0 space-y-2">
            <p className="text-xs text-muted-foreground">{GROUP_TITLES[group]}</p>
            <div className="flex min-h-7 flex-wrap gap-1.5">
              {draft[group].map((skill) => (
                <Badge key={skill} variant={group === 'mandatory' ? 'default' : 'outline'} className="gap-1 pr-1">
                  {skill}
                  <button
                    type="button"
                    aria-label={`Xoá ${skill}`}
                    className="rounded-sm opacity-70 hover:opacity-100"
                    onClick={() => setDraft((d) => ({ ...d, [group]: d[group].filter((s) => s !== skill) }))}
                  >
                    <X className="size-3" />
                  </button>
                </Badge>
              ))}
            </div>
            <Input
              value={inputs[group]}
              placeholder="Thêm kỹ năng, Enter để thêm (phân tách bằng dấu phẩy)"
              onChange={(e) => setInputs((i) => ({ ...i, [group]: e.target.value }))}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  commitInput(group)
                }
              }}
            />
          </div>
        ))}
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="outline" size="sm" onClick={() => setEditing(false)} disabled={update.isPending}>
          Huỷ
        </Button>
        <Button size="sm" onClick={save} disabled={update.isPending}>
          {update.isPending && <Spinner className="size-4" />} Lưu kỹ năng
        </Button>
      </div>
    </div>
  )
}
