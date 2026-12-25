import type { Language } from '../../../locales/translations'
import { displayPartUnitWithQuantity } from '../../../locales/displayLabels'

export function formatInventoryUnit(quantity: number, unit: string, language: Language = 'ar'): string {
  return displayPartUnitWithQuantity(quantity, unit, language)
}
