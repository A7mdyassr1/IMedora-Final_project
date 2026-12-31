import type { RiskLevel } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getRiskLabel, riskStyles } from '../data/riskLabels'

export default function RiskLevelBadge({ level }: { level: RiskLevel }) {
  const { language } = useLanguage()
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-bold ${riskStyles[level]}`}>
      {getRiskLabel(level, language)}
    </span>
  )
}
