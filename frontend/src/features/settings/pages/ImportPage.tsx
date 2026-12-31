import { useState } from 'react'
import { Download, FileSpreadsheet } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable from '../../../components/ui/DataTable'
import { Card, Facts, Field, Notice } from '../../../components/ui/form'
import { inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { saveBlob } from '../../../utils/openFile'
import { canManageCatalog } from '../../adminPermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { NoAccess } from '../../contracts/components/bits'
import { importService, type ImportKind, type ImportPreview } from '../services/systemAdminService'

const KINDS: { id: ImportKind; ar: string; en: string }[] = [
  { id: 'structure', ar: '1. الأقسام والمواقع', en: '1. Departments and locations' },
  { id: 'catalog', ar: '2. الشركات المصنّعة والفئات والموديلات', en: '2. Manufacturers, categories and models' },
  { id: 'devices', ar: '3. الأجهزة', en: '3. Devices' },
  { id: 'maintenance_records', ar: '4. سجلات الصيانة السابقة', en: '4. Past maintenance records' },
]

/** Template -> file -> preview (the server writes nothing) -> confirm (every row, or none). */
export default function ImportPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [kind, setKind] = useState<ImportKind>('structure')
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [done, setDone] = useState('')
  if (!canManageCatalog(user?.role)) return <NoAccess managersOnly />

  async function run(task: () => Promise<void>) {
    setBusy(true); setFailure(''); setDone('')
    try { await task() } catch (reason) { setFailure(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  const upload = (input: HTMLInputElement) => {
    const file = input.files?.[0]
    if (file) void run(async () => { setPreview(null); setPreview(await importService.preview(kind, file)) }).then(() => { input.value = '' })
  }
  const confirm = () => run(async () => {
    const { summary } = await importService.confirm(preview!.id)
    setPreview(null)
    setDone(text(`تم الاستيراد: ${summary.create} جديد، ${summary.update} محدَّث، ${summary.unchanged} بدون تغيير.`, `Imported: ${summary.create} new, ${summary.update} updated, ${summary.unchanged} unchanged.`))
  })
  const discard = () => run(async () => { await importService.discard(preview!.id); setPreview(null) })

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1200px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة النظام', 'System')} current={text('استيراد البيانات', 'Data import')} title={text('استيراد البيانات', 'Data import')}
        description={text('أضف البيانات من ملف Excel أو CSV. تراجع النتيجة أولًا، ولا يُحفظ شيء قبل التأكيد.', 'Add data from an Excel or CSV file. You review the result first; nothing is saved before you confirm.')} />
      {done && <Notice tone="success">{done}</Notice>}
      {failure && <Notice tone="error">{failure}</Notice>}
      <Card title={text('الملف', 'File')} icon={<FileSpreadsheet size={18} aria-hidden="true" />}>
        <div className="grid items-end gap-4 p-5 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
          <Field label={text('نوع البيانات', 'Type of data')}>
            <select value={kind} disabled={busy || preview !== null} onChange={(event) => setKind(event.target.value as ImportKind)} className={inputClass}>{KINDS.map((item) => <option key={item.id} value={item.id}>{text(item.ar, item.en)}</option>)}</select>
          </Field>
          <button type="button" className={secondaryButton} disabled={busy} onClick={() => void run(async () => saveBlob(await importService.template(kind), `imedora-${kind}.xlsx`))}><Download size={16} aria-hidden="true" />{text('تنزيل القالب', 'Download template')}</button>
          <Field label={text('اختر ملفًا للمراجعة', 'Choose a file to review')}>
            <input type="file" accept=".xlsx,.csv" disabled={busy || preview !== null} onChange={(event) => upload(event.target)} className={inputClass} />
          </Field>
        </div>
      </Card>
      {preview && (
        <Card title={text('المراجعة قبل الحفظ', 'Review before saving')} actions={<div className="flex flex-wrap gap-2">
          <button type="button" className={secondaryButton} disabled={busy} onClick={() => void discard()}>{text('تجاهل الملف', 'Discard')}</button>
          <button type="button" className={primaryButton} disabled={busy || !preview.can_confirm || preview.summary.create + preview.summary.update === 0} onClick={() => void confirm()}>{text('تأكيد الاستيراد', 'Confirm import')}</button>
        </div>}>
          <Facts items={[
            [text('الملف', 'File'), <bdi key="file">{preview.file_name}</bdi>], [text('الصفوف', 'Rows'), preview.summary.total], [text('جديد', 'New'), preview.summary.create],
            [text('سيُحدَّث', 'To update'), preview.summary.update], [text('بدون تغيير', 'Unchanged'), preview.summary.unchanged], [text('أخطاء', 'Errors'), preview.summary.error],
          ]} />
          {preview.errors.length > 0 && <div className="space-y-3 border-t border-slate-100 p-5">
            <Notice tone="warning">{text('صحّح هذه الصفوف في الملف ثم ارفعه مرة أخرى. لا يمكن التأكيد مع وجود أخطاء.', 'Correct these rows in the file and upload it again. An import with errors cannot be confirmed.')}{preview.errors_truncated && ` ${text('تظهر أول الأخطاء فقط.', 'Only the first errors are shown.')}`}</Notice>
            <DataTable label={text('الأخطاء', 'Errors')} rows={preview.errors.map((item, index) => ({ ...item, id: String(index) }))} rowKey={(item) => item.id} columns={[
              { key: 'row', heading: true, label: text('الصف', 'Row'), render: (item) => item.row },
              { key: 'field', label: text('العمود', 'Column'), render: (item) => <bdi>{item.field}</bdi> },
              { key: 'message', label: text('السبب', 'Reason'), render: (item) => <bdi>{item.message}</bdi> },
            ]} />
          </div>}
        </Card>
      )}
    </main>
  )
}
