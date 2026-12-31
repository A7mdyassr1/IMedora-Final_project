import { Coins } from 'lucide-react'

import { Notice } from '../../../components/ui/form'
import ReportButton from '../../../components/ui/ReportButton'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { formatMoney, formatNumber } from '../../../utils/format'

/** Cost of all parts used on a device. Managers only: the caller checks the role. */
export default function DevicePartsCostCard({ deviceId }: { deviceId: string }) {
  const { language, text } = useLanguage()
  const { data, error } = useLoad(deviceId, () => stockService.deviceCost(deviceId), ['inventory', 'maintenance'])
  if (error) return <Notice tone="error">{apiErrorText(error, language)}</Notice>
  if (!data) return <div className="skeleton h-20 w-full rounded-xl" role="status" aria-label={text('جارٍ تحميل تكلفة القطع...', 'Loading parts cost...')} />
  return (
    <section className="flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-teal-50 text-teal-700"><Coins size={20} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1 text-sm"><h2 className="font-bold text-slate-600">{text('تكلفة قطع الغيار المستخدمة في الجهاز', 'Cost of parts used on this device')}</h2><p className="text-xl font-extrabold text-[#173b50]">{formatMoney(data.total, data.currency, language)}</p>
        <p className="text-xs text-slate-500">{text(`عدد بنود الاستخدام: ${formatNumber(data.lines, language)}`, `${data.lines} usage lines`)}{data.lines_without_price > 0 && ` · ${text(`${formatNumber(data.lines_without_price, language)} بدون سعر وغير داخلة في الإجمالي`, `${data.lines_without_price} without a price, not included`)}`}</p></div>
      {data.lines > 0 && <ReportButton type="parts_usage" title={text('استهلاك القطع وتكلفتها للجهاز', 'Parts used on the device and their cost')} excel period filters={{ device_id: deviceId }} />}
    </section>
  )
}
