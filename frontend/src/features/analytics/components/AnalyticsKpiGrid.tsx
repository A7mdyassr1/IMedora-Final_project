import {
  Activity,
  BadgeCheck,
  Box,
  CheckCircle2,
  CircleAlert,
  ClipboardCheck,
  ClockAlert,
  Computer,
  FileCheck2,
  ShieldAlert,
  Wrench,
} from 'lucide-react'

import type { AnalyticsKpis } from '../../../types/analytics.types'
import { useLanguage } from '../../../locales/languageStore'

interface KpiCardSpec {
  id: string
  label: string
  value: number
  subtitle: string
  icon: typeof Computer
  tone: string
}

export default function AnalyticsKpiGrid({ kpis }: { kpis: AnalyticsKpis }) {
  const { text } = useLanguage()
  const qaPassRate =
    kpis.qa_records > 0 ? Math.round((kpis.qa_pass_count / kpis.qa_records) * 100) : null

  const cards: KpiCardSpec[] = [
    {
      id: 'total_devices',
      label: text('إجمالي الأجهزة الطبية', 'Total medical devices'),
      value: kpis.total_devices,
      subtitle: text(`تحت الصيانة: ${kpis.under_maintenance_devices}`, `Under maintenance: ${kpis.under_maintenance_devices}`),
      icon: Computer,
      tone: 'bg-sky-50 text-sky-700',
    },
    {
      id: 'active_devices',
      label: text('الأجهزة النشطة', 'Active devices'),
      value: kpis.active_devices,
      subtitle:
        kpis.total_devices > 0
          ? text(`${Math.round((kpis.active_devices / kpis.total_devices) * 100)}% من الأجهزة`, `${Math.round((kpis.active_devices / kpis.total_devices) * 100)}% of devices`)
          : text('لا توجد أجهزة', 'No devices'),
      icon: Activity,
      tone: 'bg-emerald-50 text-emerald-700',
    },
    {
      id: 'out_of_service_devices',
      label: text('الأجهزة خارج الخدمة', 'Out-of-service devices'),
      value: kpis.out_of_service_devices,
      subtitle: text('أجهزة غير متاحة للتشغيل', 'Devices unavailable for operation'),
      icon: CircleAlert,
      tone: 'bg-rose-50 text-rose-700',
    },
    {
      id: 'total_tickets',
      label: text('إجمالي طلبات الصيانة', 'Total tickets'),
      value: kpis.total_tickets,
      subtitle: text(`تم حلها بانتظار الإغلاق: ${kpis.resolved_tickets}`, `Resolved awaiting closure: ${kpis.resolved_tickets}`),
      icon: ClipboardCheck,
      tone: 'bg-indigo-50 text-indigo-700',
    },
    {
      id: 'open_tickets',
      label: text('طلبات الصيانة المفتوحة', 'Open tickets'),
      value: kpis.open_tickets,
      subtitle: text('تشمل المفتوحة والمسندة وقيد التنفيذ', 'Includes open, assigned, and in progress'),
      icon: FileCheck2,
      tone: 'bg-amber-50 text-amber-800',
    },
    {
      id: 'closed_tickets',
      label: text('طلبات الصيانة المغلقة', 'Closed tickets'),
      value: kpis.closed_tickets,
      subtitle: text(`محلولة: ${kpis.resolved_tickets}`, `Resolved: ${kpis.resolved_tickets}`),
      icon: CheckCircle2,
      tone: 'bg-teal-50 text-teal-700',
    },
    {
      id: 'overdue_maintenance',
      label: text('الصيانة المتأخرة', 'Overdue maintenance'),
      value: kpis.overdue_maintenance,
      subtitle: text('جداول نشطة تجاوزت موعدها', 'Active schedules past due date'),
      icon: ClockAlert,
      tone: 'bg-rose-50 text-rose-700',
    },
    {
      id: 'maintenance_records',
      label: text('سجلات الصيانة', 'Maintenance records'),
      value: kpis.maintenance_records,
      subtitle: text('الأعمال المنفذة في النطاق المحدد', 'Work completed in selected range'),
      icon: Wrench,
      tone: 'bg-cyan-50 text-cyan-800',
    },
    {
      id: 'inventory_items',
      label: text('قطع الغيار والمخزون', 'Spare parts & inventory'),
      value: kpis.inventory_items_total,
      subtitle: text(`منخفض: ${kpis.inventory_low_stock} · نافد: ${kpis.inventory_out_of_stock}`, `Low: ${kpis.inventory_low_stock} · Out: ${kpis.inventory_out_of_stock}`),
      icon: Box,
      tone: 'bg-slate-100 text-slate-700',
    },
    {
      id: 'risk_assessments',
      label: text('تقييمات المخاطر', 'Risk assessments'),
      value: kpis.risk_assessments,
      subtitle: text(`أجهزة بخطورة حرجة: ${kpis.critical_risk_devices}`, `Critical-risk devices: ${kpis.critical_risk_devices}`),
      icon: ShieldAlert,
      tone: 'bg-orange-50 text-orange-800',
    },
    {
      id: 'qa_records',
      label: text('سجلات ضمان الجودة', 'Quality assurance records'),
      value: kpis.qa_records,
      subtitle: qaPassRate !== null ? text(`نسبة النجاح: ${qaPassRate}%`, `Pass rate: ${qaPassRate}%`) : text('لا توجد سجلات فحص', 'No check records'),
      icon: BadgeCheck,
      tone: 'bg-emerald-50 text-emerald-700',
    },
  ]

  return (
    <section
      aria-label={text('مؤشرات الأداء الرئيسية', 'Key performance indicators')}
      className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
    >
      {cards.map((card) => {
        const Icon = card.icon
        return (
          <article
            key={card.id}
            className="flex min-w-0 items-start gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]"
          >
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${card.tone}`}>
              <Icon size={19} aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-bold text-slate-600">{card.label}</p>
              <p className="mt-1.5 text-2xl font-extrabold tabular-nums text-[#173b50]">
                {card.value}
              </p>
              <p className="mt-1 truncate text-[11px] text-slate-500" title={card.subtitle}>
                {card.subtitle}
              </p>
            </div>
          </article>
        )
      })}
    </section>
  )
}
