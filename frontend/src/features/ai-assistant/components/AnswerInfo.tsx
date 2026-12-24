import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react'

import type { AssistantAnswerInfo } from '../types/aiAssistant.types'
import { useLanguage } from '../../../locales/languageStore'

/** The automatic check's result and the origin of an answer (same wording as the mobile app). */
export default function AnswerInfo({ info }: { info: AssistantAnswerInfo }) {
  const { text } = useLanguage()

  const check = info.outcome === 'BLOCK'
    ? { Icon: ShieldAlert, style: 'border-rose-200 bg-rose-50 text-rose-900', label: text('تم حجب الإجابة: لم يتمكن الفحص التلقائي من تأكيدها. أعد السؤال، أو راجع الدليل أو أحد الزملاء.', 'Answer withheld: the automatic check could not confirm it. Ask again, or check the manual or a colleague.') }
    : info.outcome !== 'PASS' || !info.checked
      ? { Icon: AlertTriangle, style: 'border-amber-200 bg-amber-50 text-amber-900', label: text('لم يتم التحقق منها تلقائيًا: راجع أحد الزملاء قبل التصرف بناءً عليها.', 'Not verified automatically: confirm with a colleague before acting on it.') }
      : { Icon: CheckCircle2, style: 'border-emerald-200 bg-emerald-50 text-emerald-900', label: text('اجتازت الفحص التلقائي.', 'Passed the automatic check.') }

  const source = info.outcome === 'BLOCK' ? null
    : !info.data_available || info.source === 'unavailable'
      ? text('البيانات المطلوبة غير متاحة في IMedora.', 'The needed data is not available in IMedora.')
      : {
          general_knowledge: text('معلومات عامة، وليست من سجلات مستشفاك.', 'General information, not from your hospital records.'),
          rag_document: text('من الوثائق المرجعية (الأدلة والإجراءات).', 'From the reference documents (manuals and procedures).'),
          structured_data: text('من سجلات مستشفاك.', 'From your hospital records.'),
          mixed: text('من أكثر من مصدر: السجلات أو الوثائق أو معلومات عامة.', 'From several sources: records, documents, or general information.'),
          unavailable: '',
        }[info.source]

  return (
    <div className="mt-3 space-y-1.5" data-verification={info.outcome}>
      <p className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs font-semibold leading-5 ${check.style}`}>
        <check.Icon size={15} className="mt-0.5 shrink-0" aria-hidden="true" />{check.label}
      </p>
      {source && <p className="flex items-start gap-2 px-1 text-[11px] leading-5 text-slate-500"><Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />{source}</p>}
    </div>
  )
}
