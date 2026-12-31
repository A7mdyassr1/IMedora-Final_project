/** Exact arithmetic on money strings, for previews and warnings. The backend's figures are the ones that count. */
const PLACES = 4n
const ONE = 10n ** PLACES

/** "12.5" -> 125000n (four decimals). */
export function toUnits(value: string): bigint {
  const negative = value.startsWith('-')
  const [whole, part = ''] = value.replace('-', '').split('.')
  const units = BigInt(whole || '0') * ONE + BigInt(part.padEnd(4, '0').slice(0, 4))
  return negative ? -units : units
}

const divide = (a: bigint, b: bigint) => (a * 2n + b) / (b * 2n) // half up; a and b are not negative here

function toText(units: bigint, places: number): string {
  const scale = 10n ** BigInt(4 - places)
  const value = divide(units < 0n ? -units : units, scale)
  const digits = value.toString().padStart(places + 1, '0')
  return `${units < 0n && value ? '-' : ''}${digits.slice(0, -places)}.${digits.slice(-places)}`
}

/** What the user typed as a price: "1250.5", also with Arabic digits. Null = not a price above zero with at most two decimals. */
export function parsePrice(value: string): string | null {
  const text = value.trim().replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d))).replace(/٬/g, '').replace('٫', '.')
  return /^\d{1,12}(\.\d{1,2})?$/.test(text) && toUnits(text) > 0n ? text : null
}

export const multiply = (quantity: number, price: string) => toText(BigInt(quantity) * toUnits(price), 2)

/** The weighted average after a receipt: the same formula as the backend. */
export function blendedAverage(onHand: number, average: string | null, received: number, price: string): string {
  if (!onHand || average === null) return toText(toUnits(price), 4)
  return toText(divide(BigInt(onHand) * toUnits(average) + BigInt(received) * toUnits(price), BigInt(onHand + received)), 4)
}

/** How far a purchase price is above the target price; null = it is not. */
export function abovePrice(price: string, target: string | null): { difference: string; percent: string } | null {
  if (target === null) return null
  const over = toUnits(price) - toUnits(target)
  return over > 0n ? { difference: toText(over, 2), percent: toText(divide(over * 100n * ONE, toUnits(target)), 1) } : null
}

/** A whole number from `min` to 100,000, or null. */
export function parseQuantity(value: string, min = 1): number | null {
  const text = value.trim()
  return /^\d{1,6}$/.test(text) && Number(text) >= min && Number(text) <= 100_000 ? Number(text) : null
}
