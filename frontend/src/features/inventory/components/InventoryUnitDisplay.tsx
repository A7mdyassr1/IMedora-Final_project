import { useLanguage } from '../../../locales/languageStore'
import { formatNumber } from '../../../utils/format'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayPartUnitLabel } from '../../../locales/displayLabels'
import { formatInventoryUnit } from '../utils/formatInventoryUnit'

export function InventoryQuantity({ quantity, unit }: { quantity: number; unit: string }) {
  const { language } = useLanguage()
  const formattedUnit = formatInventoryUnit(quantity, unit, language)
  const dir = getLanguageDirection(language)
  return <span dir={dir} aria-label={`${quantity} ${formattedUnit}`} className="inline-flex flex-row items-baseline gap-1 whitespace-nowrap">
    <bdi dir="ltr">{formatNumber(quantity, language)}</bdi><bdi dir={dir}>{formattedUnit}</bdi>
  </span>
}

export function InventoryUnitLabel({ unit }: { unit: string }) {
  const { language } = useLanguage()
  return <bdi dir={getLanguageDirection(language)}>{displayPartUnitLabel(unit, language)}</bdi>
}

/** A plain number in the reader's digits, with its sign when it is a change. */
export function Num({ value, signed = false }: { value: number | null | undefined; signed?: boolean }) {
  const { language } = useLanguage()
  if (value === null || value === undefined) return <>—</>
  return <bdi dir="ltr" className="tabular-nums">{signed && value > 0 ? '+' : ''}{value < 0 ? '−' : ''}{formatNumber(Math.abs(value), language)}</bdi>
}
