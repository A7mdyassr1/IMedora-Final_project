import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayPartUnitLabel } from '../../../locales/displayLabels'
import { formatInventoryUnit } from '../utils/formatInventoryUnit'

export function InventoryQuantity({ quantity, unit }: { quantity: number; unit: string }) {
  const { language } = useLanguage()
  const formattedUnit = formatInventoryUnit(quantity, unit, language)
  const dir = getLanguageDirection(language)
  return <span dir={dir} aria-label={`${quantity} ${formattedUnit}`} className="inline-flex flex-row items-baseline gap-1 whitespace-nowrap">
    <bdi dir="ltr">{quantity}</bdi><bdi dir={dir}>{formattedUnit}</bdi>
  </span>
}

export function InventoryUnitLabel({ unit }: { unit: string }) {
  const { language } = useLanguage()
  return <bdi dir={getLanguageDirection(language)}>{displayPartUnitLabel(unit, language)}</bdi>
}
