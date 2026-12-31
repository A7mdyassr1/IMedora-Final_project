import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { FileSpreadsheet, Printer } from 'lucide-react'

import { apiErrorText } from '../../locales/apiErrors'
import { getLanguageDirection } from '../../locales/direction.utils'
import { useLanguage } from '../../locales/languageStore'
import { issueReport, type ReportFilters, type ReportType } from '../../services/report.service'
import { saveBlob } from '../../utils/openFile'
import { Dialog, Field, Notice } from './form'
import { inputClass, primaryButton, secondaryButton } from './form-styles'
import PdfDialog from './PdfDialog'

interface ReportButtonProps {
  type: ReportType
  title: string
  /** The filters chosen on the page. */
  filters: ReportFilters
  /** Asks for a period; for pages that have no dates of their own. */
  period?: boolean
  excel?: boolean
  className?: string
}

/** "Print report": choose the language (and period), then preview the PDF or save an Excel file. */
export default function ReportButton({ type, title, filters, period = false, excel = false, className = secondaryButton }: ReportButtonProps) {
  const { language, text } = useLanguage()
  const [step, setStep] = useState<'closed' | 'options' | 'preview'>('closed')
  const [reportLanguage, setReportLanguage] = useState(language)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // One preview = one numbered report, also when React mounts the preview twice in development.
  const issued = useRef<Promise<File> | null>(null)
  const wrongPeriod = Boolean(from && to && from > to)
  const request = (format: 'pdf' | 'xlsx') => issueReport({ type, language: reportLanguage, format, filters: period ? { ...filters, date_from: from, date_to: to } : filters })
  const load = () => {
    issued.current ??= request('pdf').catch((reason: unknown) => { issued.current = null; throw reason })
    return issued.current
  }
  async function exportExcel() {
    setBusy(true); setError('')
    try { const file = await request('xlsx'); saveBlob(file, file.name); setStep('closed') } catch (reason) { setError(apiErrorText(reason, language)) } finally { setBusy(false) }
  }

  return (
    <>
      <button type="button" className={className} onClick={() => { setReportLanguage(language); setError(''); setStep('options') }}><Printer size={16} aria-hidden="true" />{text('طباعة تقرير', 'Print report')}</button>
      {/* On the body: the button may stand inside another window, below the sidebar. */}
      {step === 'options' && createPortal(
        <Dialog title={title} busy={busy} onClose={() => setStep('closed')} description={text('يستخدم التقرير الفلاتر المختارة في الصفحة والبيانات المتاحة لك فقط.', 'The report uses the filters chosen on the page and only the data available to you.')}>
          <div className="space-y-4" dir={getLanguageDirection(language)}>
            {error && <Notice tone="error">{error}</Notice>}
            <Field label={text('لغة التقرير', 'Report language')}>
              <select className={inputClass} value={reportLanguage} disabled={busy} onChange={(event) => setReportLanguage(event.target.value as 'ar' | 'en')}><option value="ar">العربية</option><option value="en">English</option></select>
            </Field>
            {period && <div className="grid gap-4 sm:grid-cols-2">
              <Field label={text('من تاريخ (اختياري)', 'From (optional)')}><input type="date" className={inputClass} value={from} max={to || undefined} disabled={busy} onChange={(event) => setFrom(event.target.value)} /></Field>
              <Field label={text('إلى تاريخ (اختياري)', 'To (optional)')}><input type="date" className={inputClass} value={to} min={from || undefined} disabled={busy} onChange={(event) => setTo(event.target.value)} /></Field>
            </div>}
            {wrongPeriod && <Notice tone="error">{text('تاريخ البداية بعد تاريخ النهاية.', 'The start date is after the end date.')}</Notice>}
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              {excel && <button type="button" className={secondaryButton} disabled={busy || wrongPeriod} onClick={() => void exportExcel()}><FileSpreadsheet size={16} aria-hidden="true" />{busy ? text('جارٍ التجهيز...', 'Preparing...') : text('تصدير Excel', 'Export to Excel')}</button>}
              <button type="button" className={primaryButton} disabled={busy || wrongPeriod} onClick={() => { issued.current = null; setStep('preview') }}><Printer size={16} aria-hidden="true" />{text('معاينة وطباعة', 'Preview and print')}</button>
            </div>
          </div>
        </Dialog>, document.body)}
      {step === 'preview' && createPortal(<PdfDialog title={title} fileName="report.pdf" load={load} onClose={() => setStep('closed')} />, document.body)}
    </>
  )
}
