import type { RiskLevel } from '../../../types/risk.types'
import type { Language } from '../../../locales/translations'
import { displayRiskLevel } from '../../../locales/displayLabels'

export const riskLabels: Record<RiskLevel, string> = {
  low: 'منخفض',
  medium: 'متوسط',
  high: 'مرتفع',
  critical: 'حرج',
}

export function getRiskLabel(level: RiskLevel, language: Language = 'ar'): string {
  return displayRiskLevel(level, language)
}

export const riskStyles: Record<RiskLevel, string> = {
  low: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  medium: 'border-amber-200 bg-amber-50 text-amber-900',
  high: 'border-orange-200 bg-orange-50 text-orange-900',
  critical: 'border-rose-200 bg-rose-50 text-rose-900',
}

export const riskLevels: RiskLevel[] = ['low', 'medium', 'high', 'critical']
