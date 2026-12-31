import { useRef, useState } from 'react'
import { Download, FileText, Upload } from 'lucide-react'

import LoadingState from '../../../components/ui/loading-state'
import { Card, EmptyState, Notice } from '../../../components/ui/form'
import { secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import type { ContractDocument, MaintenanceContract } from '../../../types/contract.types'
import { formatMoment } from '../../../utils/format'
import { lookup, unknownText } from '../../../utils/lookup'
import { downloadFile } from '../../../utils/openFile'

export default function DocumentsPanel({ contract }: { contract: MaintenanceContract }) {
  const { language, text } = useLanguage()
  const { data, error } = useLoad(contract.id, () => contractService.documents(contract.id), ['contracts'])
  const input = useRef<HTMLInputElement>(null)
  const [kind, setKind] = useState<'signed_scan' | 'other'>('other')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const kinds: Record<ContractDocument['kind'], string> = {
    final_protocol: text('البروتوكول النهائي', 'Final protocol'), amendment: text('ملحق تعديل', 'Amendment'),
    signed_scan: text('النسخة الموقعة الممسوحة', 'Scanned signed copy'), other: text('مستند', 'Document'),
  }
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setProblem('')
    try { await action() } catch (reason) { setProblem(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  const choose = (next: typeof kind) => { setKind(next); input.current?.click() }
  return (
    <Card title={text('المستندات', 'Documents')} actions={<div className="flex flex-wrap gap-2">
      {contract.signed_date && <button type="button" disabled={busy} className={secondaryButton} onClick={() => choose('signed_scan')}><Upload size={16} aria-hidden="true" />{text('رفع النسخة الموقعة', 'Upload the signed copy')}</button>}
      <button type="button" disabled={busy} className={secondaryButton} onClick={() => choose('other')}><Upload size={16} aria-hidden="true" />{text('رفع مستند', 'Upload a document')}</button>
      <input ref={input} type="file" hidden accept="application/pdf,image/png,image/jpeg" aria-label={text('اختيار ملف', 'Choose a file')} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ''; if (file) void run(() => contractService.uploadDocument(contract.id, file, kind)) }} />
    </div>}>
      {problem && <div className="p-5 pb-0"><Notice tone="error">{problem}</Notice></div>}
      {error ? <div className="p-5"><Notice tone="error">{apiErrorText(error, language)}</Notice></div> : !data ? <LoadingState label={text('جارٍ تحميل المستندات...', 'Loading documents...')} count={2} />
        : !data.length ? <EmptyState icon={<FileText size={20} />} title={text('لا توجد مستندات', 'No documents')} hint={text('تُحفظ النسخة النهائية من البروتوكول هنا عند التوقيع.', 'The final protocol is stored here when the contract is signed.')} />
        : <ul className="divide-y divide-slate-100">{data.map((item) => <li key={item.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
          <FileText size={20} className="shrink-0 text-teal-700" aria-hidden="true" />
          <div className="min-w-0 flex-1"><p className="text-sm font-bold text-slate-800">{lookup(kinds, item.kind, 'document kind') ?? unknownText(language)}{item.amendment_number ? ` ${item.amendment_number}` : ''}</p><p className="break-words text-xs leading-5 text-slate-500"><bdi>{item.file_name}</bdi> · {item.uploaded_by} · {formatMoment(item.created_at, language)}</p></div>
          <button type="button" disabled={busy} className={secondaryButton} aria-label={text(`تنزيل ${item.file_name}`, `Download ${item.file_name}`)} onClick={() => void run(() => downloadFile(`/attachments/${item.id}`, item.file_name ?? 'document'))}><Download size={16} aria-hidden="true" />{text('تنزيل', 'Download')}</button>
        </li>)}</ul>}
    </Card>
  )
}
