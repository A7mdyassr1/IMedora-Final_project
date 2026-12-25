import { BatteryFull, Box, Cable, CircuitBoard, Cog, Funnel, Monitor, Package, Radar, Spline, Zap, type LucideIcon } from 'lucide-react'

import type { Language } from '../../locales/translations'
import type { MovementKind, PartCategory, StockCount } from '../../types/inventory.types'

type Pair = readonly [ar: string, en: string]
const say = (pair: Pair, language: Language) => pair[language === 'ar' ? 0 : 1]

const categories: Record<PartCategory, readonly [Pair, LucideIcon]> = {
  battery: [['بطاريات', 'Batteries'], BatteryFull], cable: [['كابلات', 'Cables'], Cable], consumable: [['مستهلكات', 'Consumables'], Package],
  display: [['شاشات', 'Displays'], Monitor], electronic: [['لوحات إلكترونية', 'Electronic boards'], CircuitBoard], filter: [['فلاتر', 'Filters'], Funnel],
  mechanical: [['قطع ميكانيكية', 'Mechanical parts'], Cog], power: [['وحدات تغذية', 'Power supplies'], Zap], sensor: [['حساسات', 'Sensors'], Radar],
  tubing: [['خراطيم', 'Tubing'], Spline], other: [['أخرى', 'Other'], Box],
}
export const CATEGORIES = Object.keys(categories) as PartCategory[]
export const categoryText = (category: PartCategory | undefined, language: Language) => say(categories[category ?? 'other'][0], language)
export const categoryIcon = (category: PartCategory | undefined): LucideIcon => categories[category ?? 'other'][1]

const movements: Record<MovementKind, Pair> = {
  opening: ['رصيد افتتاحي', 'Opening stock'], opening_cost: ['تسجيل تكلفة افتتاحية', 'Opening cost'], restock: ['استلام', 'Receipt'],
  usage: ['استخدام في الصيانة', 'Used in maintenance'], usage_change: ['تعديل كمية مستخدمة', 'Used quantity changed'], usage_return: ['مرتجع', 'Return'],
  loss: ['تالف أو مفقود', 'Damage or loss'], correction: ['تصحيح', 'Correction'], transfer_out: ['تحويل صادر', 'Transfer out'], transfer_in: ['تحويل وارد', 'Transfer in'],
}
export const MOVEMENT_KINDS = Object.keys(movements) as MovementKind[]
export const movementText = (kind: MovementKind, language: Language) => say(movements[kind], language)

const counts: Record<StockCount['status'], Pair> = { draft: ['مسودة', 'Draft'], approved: ['معتمد', 'Approved'], cancelled: ['ملغى', 'Cancelled'] }
export const countText = (status: StockCount['status'], language: Language) => say(counts[status], language)
export const countColors: Record<StockCount['status'], string> = { draft: 'bg-amber-50 text-amber-900', approved: 'bg-emerald-50 text-emerald-800', cancelled: 'bg-slate-100 text-slate-600' }

export const UNITS = ['piece', 'metre', 'box'] as const
export const place = (row: { store: string | null; shelf: string | null; bin: string | null }) => [row.store, row.shelf, row.bin].filter(Boolean).join(' / ')
export const supplierName = (s: { name_ar: string; name_en: string | null }, language: Language) => language === 'en' && s.name_en ? s.name_en : s.name_ar
