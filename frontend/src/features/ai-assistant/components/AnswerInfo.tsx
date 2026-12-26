import { AlertTriangle, BookOpen, CheckCircle2, Info, ShieldAlert } from 'lucide-react'

import type { AssistantAnswerInfo, AssistantReference } from '../types/aiAssistant.types'
import { useLanguage } from '../../../locales/languageStore'
import { formatNumber } from '../../../utils/format'
import { NOTICE_TEXT, noticeOf, REASON_TEXT, RECORD_AREA_TEXT, type AnswerNotice } from '../answerNotice'

const AMBER = 'border-amber-200 bg-amber-50 text-amber-900'
const looks: Record<AnswerNotice, [typeof Info, string]> = {
  verified: [CheckCircle2, 'border-emerald-200 bg-emerald-50 text-emerald-900'],
  review: [AlertTriangle, AMBER],
  documents: [BookOpen, 'border-slate-200 bg-slate-50 text-slate-700'],
  documents_review: [AlertTriangle, AMBER],
  general: [Info, 'border-slate-200 bg-slate-50 text-slate-700'],
  blocked: [ShieldAlert, 'border-rose-200 bg-rose-50 text-rose-900'],
}

/** The one notice under an answer, in the language of the interface, with its sources and the technical reason. */
export default function AnswerInfo({ info }: { info: AssistantAnswerInfo }) {
  const { language, text } = useLanguage()
  const notice = noticeOf(info)
  const [Icon, style] = looks[notice]
  const references = info.references ?? []
  const reason = info.reason_code ? REASON_TEXT[info.reason_code] : undefined
  // Each name is isolated: English names and Arabic page numbers would otherwise change places.
  const list = (items: AssistantReference[]) => items.map((item, index) => {
    const area = item.kind === 'records' ? RECORD_AREA_TEXT[item.name] : undefined
    const pages = [...item.pages].sort((a, b) => a - b).map((page) => formatNumber(page, language)).join(text('، ', ', '))
    return (
      <span key={`${item.kind}-${item.name}`}>
        {index > 0 && text('، ', ', ')}<bdi>{area ? text(...area) : item.name}</bdi>{pages && ` (${text('ص', 'p.')} ${pages})`}
      </span>
    )
  })
  const used = references.filter((item) => item.kind !== 'see_also')
  const more = references.filter((item) => item.kind === 'see_also')

  return (
    <div className="mt-3 space-y-1.5" data-notice={notice}>
      <p className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs font-semibold leading-5 ${style}`}>
        <Icon size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{text(...NOTICE_TEXT[notice])}
      </p>
      {used.length > 0 && <p className="px-1 text-xs leading-5 text-slate-500">{text('المصادر:', 'Sources:')} {list(used)}</p>}
      {more.length > 0 && <p className="px-1 text-xs leading-5 text-slate-500">{text('للمزيد راجع:', 'See also:')} {list(more)}</p>}
      {(info.reason_code || Boolean(info.details?.length)) && (
        <details className="px-1 text-xs leading-5 text-slate-500" open={info.reason_code === 'RECORDS_CONFLICT' || info.reason_code === 'REPLY_INCOMPLETE'}>
          <summary className="w-fit cursor-pointer font-semibold text-[#0e7560]">{text('التفاصيل', 'Details')}</summary>
          <div className="mt-1 space-y-1">
            {info.reason_code && <p>{reason && `${text(...reason)} `}<code dir="ltr">{info.reason_code}</code></p>}
            {info.details?.map((item) => <p key={item} dir="auto" className="whitespace-pre-wrap">{item}</p>)}
          </div>
        </details>
      )}
    </div>
  )
}
