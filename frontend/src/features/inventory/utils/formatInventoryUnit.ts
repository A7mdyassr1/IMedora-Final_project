import type { Language } from '../../../locales/translations'
import { displayPartUnitLabel } from '../../../locales/displayLabels'

export function formatInventoryUnit(quantity: number, unit: string, language: Language = 'ar'): string {
  if (language === 'en') return displayPartUnitLabel(unit, 'en')
  if (unit !== 'قطعة') return unit
  if (quantity === 2) return 'قطعتان'
  if (quantity >= 3 && quantity <= 10) return 'قطع'
  return 'قطعة'
}
