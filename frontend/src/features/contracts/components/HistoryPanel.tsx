import LoadingState from '../../../components/ui/loading-state'
import { Card, Notice } from '../../../components/ui/form'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import type { HistoryEvent } from '../../../types/contract.types'
import { formatDay, formatMoment } from '../../../utils/format'
import { lookup, unknownText } from '../../../utils/lookup'
import { fieldText } from '../labels'

export default function HistoryPanel({ contractId }: { contractId: string }) {
  const { language, text } = useLanguage()
  const { data, error } = useLoad(contractId, () => Promise.all([contractService.history(contractId), contractService.amendments(contractId)]), ['contracts'])
  if (error) return <Notice tone="error">{apiErrorText(error, language)}</Notice>
  if (!data) return <LoadingState label={text('جارٍ تحميل السجل...', 'Loading history...')} count={3} />
  const [history, amendments] = data
  const names: Record<HistoryEvent['event'], string> = {
    created: text('إنشاء المسودة', 'Draft created'), updated: text('تعديل البيانات', 'Details changed'), signed: text('توقيع العقد', 'Contract signed'),
    cancelled: text('إلغاء العقد', 'Contract cancelled'), amended: text('ملحق تعديل', 'Amendment'), devices_added: text('إضافة أجهزة', 'Devices added'),
    devices_removed: text('إزالة أجهزة', 'Devices removed'), document_added: text('إضافة مستند', 'Document added'),
  }
  const show = (value: string | number | boolean | null) => value === null ? '—' : typeof value === 'boolean' ? value ? text('نعم', 'Yes') : text('لا', 'No') : String(value)
  return (
    <div className="space-y-5">
      {amendments.length > 0 && <Card title={text('ملاحق التعديل', 'Amendments')}><ul className="divide-y divide-slate-100">
        {amendments.map((item) => <li key={item.id} className="px-5 py-4 text-sm">
          <p className="font-bold text-[#173b50]">{text('ملحق', 'Amendment')} {item.number} · <span className="font-normal text-slate-500">{formatDay(item.signed_date, language)}</span></p>
          <p className="mt-1 whitespace-pre-wrap leading-6 text-slate-700" dir="auto">{item.description}</p>
          <ul className="mt-2 space-y-1 text-xs leading-5 text-slate-600">
            {Object.entries(item.changes.fields).map(([field, change]) => <li key={field}><strong>{fieldText(field, language)}:</strong> <bdi>{show(change.from)}</bdi> {language === 'ar' ? '←' : '→'} <bdi>{show(change.to)}</bdi></li>)}
            {item.changes.devices_added.length > 0 && <li><strong>{text('أجهزة أضيفت', 'Devices added')}:</strong> <bdi>{item.changes.devices_added.map((d) => d.device_code).join(', ')}</bdi></li>}
            {item.changes.devices_removed.length > 0 && <li><strong>{text('أجهزة أزيلت', 'Devices removed')}:</strong> <bdi>{item.changes.devices_removed.map((d) => d.device_code).join(', ')}</bdi></li>}
          </ul>
        </li>)}
      </ul></Card>}
      <Card title={text('سجل العقد', 'Contract history')}><ol className="divide-y divide-slate-100">
        {history.map((item, index) => <li key={`${item.at}-${index}`} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 py-3 text-sm">
          <p className="min-w-0"><strong className="text-slate-800">{lookup(names, item.event, 'contract event') ?? unknownText(language)}{item.amendment_number ? ` ${item.amendment_number}` : ''}</strong>
            {item.fields.length > 0 && <span className="text-slate-600">: {item.fields.map((field) => fieldText(field, language)).join(text('، ', ', '))}</span>}
            {item.devices.length > 0 && <span className="text-slate-600">: <bdi>{item.devices.join(', ')}</bdi></span>}{item.document && <span className="text-slate-600">: <bdi>{item.document}</bdi></span>}</p>
          <p className="text-xs text-slate-500">{item.by ?? '—'} · {formatMoment(item.at, language)}</p>
        </li>)}
      </ol></Card>
    </div>
  )
}
