import { createElement, useEffect, useRef, type ReactNode } from 'react'
import { CircleCheck, CircleHelp, CircleX, TriangleAlert } from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'

import PrivateImage from '../../../components/ui/PrivateImage'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayInventoryStatus, displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import type { InventoryStockStatus } from '../../../types/inventory.types'
import type { PartSummary } from '../../../types/maintenance.types'
import { formatMoney } from '../../../utils/format'
import { lookup } from '../../../utils/lookup'
import { canCorrectMaintenanceRecord } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { categoryIcon } from '../labels'

const statusLook: Record<InventoryStockStatus, [string, typeof CircleCheck]> = {
  available: ['bg-emerald-50 text-emerald-800 ring-emerald-200', CircleCheck],
  low_stock: ['bg-amber-50 text-amber-900 ring-amber-200', TriangleAlert],
  out_of_stock: ['bg-rose-50 text-rose-800 ring-rose-200', CircleX],
}

const unknownLook = ['bg-slate-100 text-slate-700 ring-slate-200', CircleHelp] as const

export function StockStatus({ status }: { status: InventoryStockStatus }) {
  const { language } = useLanguage()
  const [look, Icon] = lookup(statusLook, status, 'stock status') ?? unknownLook
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ring-1 ring-inset ${look}`}><Icon size={16} aria-hidden="true" />{displayInventoryStatus(status, language)}</span>
}

/** The main photo of a part, or the icon of its category. */
export function PartPhoto({ part, photo = part.main_photo_id, size = 'h-11 w-11', icon = 20 }: { part: PartSummary; photo?: string | null; size?: string; icon?: 16 | 20 | 32 }) {
  return (
    <span className={`grid shrink-0 place-items-center overflow-hidden rounded-lg border border-slate-200 bg-teal-50 text-teal-700 ${size}`}>
      <PrivateImage path={`/parts/${part.id}/photos/${photo}`} version={photo} alt="" className="h-full w-full object-cover" fallback={createElement(categoryIcon(part.category), { size: icon, 'aria-hidden': true })} />
    </span>
  )
}

export function PartLabel({ part, extra }: { part: PartSummary; extra?: ReactNode }) {
  const { language, text } = useLanguage()
  return (
    <span className="flex min-w-0 items-center gap-3">
      <PartPhoto part={part} />
      <span className="min-w-0"><span className="block break-words font-bold text-[#173b50]">{displayPart(part, language)}</span><span className="block text-xs font-normal text-slate-500"><bdi dir="ltr">{part.part_number}</bdi>{part.is_active === false && ` · ${text('مؤرشفة', 'Archived')}`}{extra}</span></span>
    </span>
  )
}

/** Money, or "no price": a missing price is never shown as zero. */
export function Money({ value, currency = 'EGP' }: { value: string | null | undefined; currency?: string }) {
  const { language, text } = useLanguage()
  if (value === null || value === undefined) return <span className="whitespace-nowrap text-amber-800">{text('بدون سعر', 'No price')}</span>
  return <bdi className="whitespace-nowrap tabular-nums">{formatMoney(value, currency, language)}</bdi>
}

export function InventoryNav() {
  const { user } = useAuth()
  const { text } = useLanguage()
  const strip = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  useEffect(() => {  // narrow screens: bring the current page into view
    const box = strip.current, link = box?.querySelector<HTMLElement>('[aria-current]')
    if (box && link) box.scrollLeft += link.getBoundingClientRect().left - box.getBoundingClientRect().left - (box.clientWidth - link.offsetWidth) / 2
  }, [pathname])
  const manages = Boolean(user && canCorrectMaintenanceRecord(user.role))
  const links = [['/inventory', text('حالة المخزون', 'Stock')], ['/inventory/parts', text('دليل القطع', 'Parts catalog')], ['/inventory/movements', text('الحركات', 'Movements')],
    ...(manages ? [['/inventory/purchase-list', text('قائمة الشراء', 'Purchase list')], ['/inventory/counts', text('الجرد', 'Stock counts')]] : [])]
  return (
    <nav ref={strip} aria-label={text('أقسام المخزون', 'Inventory sections')} className="flex gap-1 overflow-x-auto border-b border-slate-200">
      {links.map(([to, label]) => <NavLink key={to} to={to} end className={({ isActive }) => `flex min-h-11 shrink-0 items-center border-b-2 px-4 text-sm font-bold ${isActive ? 'border-teal-700 text-teal-800' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>{label}</NavLink>)}
    </nav>
  )
}

export function NoInventoryAccess({ managersOnly = false }: { managersOnly?: boolean }) {
  const { language, text } = useLanguage()
  return <main dir={getLanguageDirection(language)} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{managersOnly
    ? text('هذه الصفحة متاحة لمهندسي الأجهزة الطبية ومسؤولي النظام فقط.', 'This page is available to biomedical engineers and administrators only.')
    : text('المخزون وقطع الغيار متاحة للفنيين والمهندسين ومسؤولي النظام فقط.', 'Inventory and spare parts are available to technicians, engineers and administrators only.')}</main>
}
