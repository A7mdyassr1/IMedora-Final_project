import { useEffect, useRef, useState } from 'react'
import { ChartSpline } from 'lucide-react'

import DataTable from '../../../components/ui/DataTable'
import { EmptyState, Notice } from '../../../components/ui/form'
import { secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageLocale } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import type { Movement, StockRow } from '../../../types/inventory.types'
import { formatDay, formatMoney } from '../../../utils/format'
import { movementText, supplierName } from '../labels'
import { Money } from './bits'
import { Num } from './InventoryUnitDisplay'

const H = 220, LEFT = 56, RIGHT = 20, TOP = 22, BOTTOM = 30
const dayOf = (m: Movement) => m.received_on ?? m.at
const timeOf = (m: Movement) => new Date(dayOf(m).length === 10 ? `${dayOf(m)}T00:00:00` : dayOf(m)).getTime()

/** Round steps for the axis: 1, 2, 2.5 or 5 times a power of ten. */
function axis(low: number, high: number): number[] {
  const rough = Math.max(high - low, high * 0.1, 0.01) / 3, power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((n) => n >= rough)!
  const first = Math.max(0, Math.floor(low / step) * step), ticks = [first]
  while (ticks[ticks.length - 1] < high) ticks.push(first + step * ticks.length)
  return ticks
}

/** Purchase price of one unit over time. Positions are drawn from rounded numbers; the figures shown are the exact ones. */
function PriceChart({ points, target }: { points: Movement[]; target: string | null }) {
  const { language, text } = useLanguage()
  const [active, setActive] = useState<number | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [W, setWidth] = useState(640)
  useEffect(() => {  // drawn at its real width, so the text keeps its size on a phone
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(240, Math.round(entry.contentRect.width))))
    if (box.current) watch.observe(box.current)
    return () => watch.disconnect()
  }, [])
  const prices = points.map((m) => Number(m.unit_cost)), all = target ? [...prices, Number(target)] : prices
  const ticks = axis(Math.min(...all), Math.max(...all)), low = ticks[0], high = ticks[ticks.length - 1]
  const days = points.map(timeOf), oneDay = days[0] === days[days.length - 1]
  const times = oneDay ? points.map((_, i) => i) : days  // all on one day: side by side, in the order they were recorded
  const start = times[0], span = times[times.length - 1] - start
  const x = (i: number) => span ? LEFT + (times[i] - start) / span * (W - LEFT - RIGHT) : (LEFT + W - RIGHT) / 2
  const y = (price: number) => H - BOTTOM - (price - low) / (high - low) * (H - TOP - BOTTOM)
  const number = new Intl.NumberFormat(getLanguageLocale(language), { maximumFractionDigits: 2, notation: high >= 10000 ? 'compact' : 'standard' })
  const shown = active === null ? null : points[active]
  function move(event: React.PointerEvent<SVGSVGElement>) {
    const area = event.currentTarget.getBoundingClientRect(), at = (event.clientX - area.left) / area.width * W
    setActive(points.reduce((best, _, i) => Math.abs(x(i) - at) < Math.abs(x(best) - at) ? i : best, 0))
  }
  function onKey(event: React.KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
    if (!step) return
    event.preventDefault()
    setActive(Math.min(points.length - 1, Math.max(0, (active ?? (step > 0 ? -1 : points.length)) + step)))
  }
  const last = points.length - 1
  return (
    <figure className="mx-auto max-w-4xl p-5" dir={language === 'ar' ? 'rtl' : 'ltr'}>
      <figcaption className="mb-2 flex min-h-6 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
        <strong className="text-sm text-[#173b50]">{text('سعر شراء الوحدة عبر الوقت (ج.م)', 'Purchase price of one unit over time (EGP)')}</strong>
        {target && <span className="inline-flex items-center gap-2"><svg width="22" height="4" aria-hidden="true"><path d="M0 2H22" className="stroke-slate-500" strokeWidth="1.5" strokeDasharray="6 4" /></svg>{text('السعر المستهدف', 'Target price')} {formatMoney(target, 'EGP', language)}</span>}
      </figcaption>
      <div ref={box} className="relative" dir="ltr">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0} className="block w-full touch-pan-y rounded-lg outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700" onPointerMove={move} onPointerDown={move} onPointerLeave={() => setActive(null)} onKeyDown={onKey} onBlur={() => setActive(null)}
          aria-label={text(`رسم لأسعار ${points.length} عمليات شراء. القيم في الجدول أسفل الرسم. استخدم السهمين للتنقل.`, `Chart of ${points.length} purchase prices. The values are in the table below. Use the arrow keys to move.`)}>
          {ticks.map((tick) => <g key={tick}><line x1={LEFT} x2={W - RIGHT} y1={y(tick)} y2={y(tick)} className="stroke-slate-200" strokeWidth="1" /><text x={LEFT - 8} y={y(tick) + 4} textAnchor="end" className="fill-slate-500 text-xs tabular-nums">{number.format(tick)}</text></g>)}
          {target && <line x1={LEFT} x2={W - RIGHT} y1={y(Number(target))} y2={y(Number(target))} className="stroke-slate-500" strokeWidth="1.5" strokeDasharray="6 4" />}
          {active !== null && <line x1={x(active)} x2={x(active)} y1={TOP} y2={H - BOTTOM} className="stroke-slate-400" strokeWidth="1" />}
          <polyline points={points.map((_, i) => `${x(i)},${y(prices[i])}`).join(' ')} fill="none" className="stroke-teal-700" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {points.map((m, i) => <circle key={m.id} cx={x(i)} cy={y(prices[i])} r={i === active ? 6 : 4.5} className="fill-teal-700 stroke-white" strokeWidth="2" />)}
          <text x={oneDay ? (LEFT + W - RIGHT) / 2 : LEFT} y={H - 8} textAnchor={oneDay ? 'middle' : 'start'} className="fill-slate-500 text-xs">{formatDay(dayOf(points[0]), language)}</text>
          {!oneDay && <text x={W - RIGHT} y={H - 8} textAnchor="end" className="fill-slate-500 text-xs">{formatDay(dayOf(points[last]), language)}</text>}
          {active === null && <text x={Math.min(x(last), W - RIGHT)} y={y(prices[last]) - 12} textAnchor={span ? 'end' : 'middle'} className="fill-slate-700 text-xs font-bold">{number.format(prices[last])}</text>}
        </svg>
        {shown && active !== null && <div role="status" dir={language === 'ar' ? 'rtl' : 'ltr'} className="pointer-events-none absolute top-0 z-10 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg" style={x(active) < W / 2 ? { left: `calc(${x(active) / W * 100}% + 10px)` } : { right: `calc(${(1 - x(active) / W) * 100}% + 10px)` }}>
          <strong className="block text-sm text-[#173b50]">{formatMoney(shown.unit_cost, shown.currency, language)}</strong><span className="block text-slate-500">{formatDay(dayOf(shown), language)}</span>{shown.supplier && <span className="block text-slate-500">{supplierName(shown.supplier, language)}</span>}
        </div>}
      </div>
    </figure>
  )
}

/** Every price this hospital paid for the part, newest first, with the average after each purchase. */
export default function PriceHistory({ row }: { row: StockRow }) {
  const { language, text } = useLanguage()
  const { data, error, reload } = useLoad(row.id, async () => {
    const page = await stockService.movements({ inventory_id: row.id, kind: ['opening', 'opening_cost', 'restock', 'transfer_in'], page: 1, page_size: 100 })
    return { ...page, items: page.items.filter((m) => m.unit_cost !== null) }
  }, ['inventory'])
  if (error) return <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></div>
  if (!data) return <LoadingState label={text('جارٍ تحميل الأسعار...', 'Loading prices...')} count={3} />
  if (!data.items.length) return <EmptyState icon={<ChartSpline size={20} />} title={text('لا توجد أسعار مسجلة بعد', 'No prices recorded yet')} hint={text('يظهر السعر هنا بعد تسجيل أول استلام.', 'Prices appear here after the first receipt.')} />
  const bought = data.items.filter((m) => m.kind === 'restock').sort((a, b) => timeOf(a) - timeOf(b) || a.at.localeCompare(b.at))
  return (
    <>
      {bought.length > 0 && <PriceChart points={bought} target={row.target_price} />}
      <DataTable label={text('سجل الأسعار', 'Price history')} rows={data.items} rowKey={(m) => m.id} columns={[
        { key: 'day', label: text('التاريخ', 'Date'), heading: true, render: (m) => formatDay(dayOf(m), language) },
        { key: 'kind', label: text('الحركة', 'Movement'), render: (m) => movementText(m.kind, language) },
        { key: 'supplier', label: text('المورد', 'Supplier'), render: (m) => m.supplier ? supplierName(m.supplier, language) : '—' },
        { key: 'invoice', label: text('الفاتورة', 'Invoice'), render: (m) => m.invoice_number ? <bdi dir="ltr">{m.invoice_number}</bdi> : '—' },
        { key: 'quantity', label: text('الكمية', 'Quantity'), end: true, render: (m) => m.quantity_change ? <Num value={m.quantity_change} /> : '—' },
        { key: 'price', label: text('سعر الوحدة', 'Unit price'), end: true, render: (m) => <strong><Money value={m.unit_cost} /></strong> },
        { key: 'average', label: text('المتوسط بعدها', 'Average after'), end: true, render: (m) => <Money value={m.average_cost_after} /> },
      ]} />
      {data.total > 100 && <p className="border-t border-slate-100 p-4 text-xs text-slate-500">{text('تظهر آخر 100 حركة. السجل الكامل في تقرير الحركات.', 'The last 100 movements are shown. The full list is in the movements report.')}</p>}
    </>
  )
}
