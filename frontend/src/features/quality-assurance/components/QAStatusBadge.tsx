import type { QAStatus } from '../../../types/qualityAssurance.types'
import { useLanguage } from '../../../locales/languageStore'
import { getQAStatusLabel, qaStatusStyles } from '../data/qaLabels'

export default function QAStatusBadge({ status }: { status: QAStatus }) {
  const { language } = useLanguage()
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-bold ${qaStatusStyles[status]}`}>{getQAStatusLabel(status, language)}</span>
}
