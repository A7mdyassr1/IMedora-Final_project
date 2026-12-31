import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Ban, FilePen, Pencil, Plus, Printer, Signature, X } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import LoadingState from '../../../components/ui/loading-state'
import PdfDialog from '../../../components/ui/PdfDialog'
import { Card, EmptyState, Facts, Notice, Tabs } from '../../../components/ui/form'
import { dangerButton, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { displayHospitalName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { apiBlob } from '../../../services/apiClient'
import { contractService } from '../../../services/contract.service'
import type { MaintenanceContract } from '../../../types/contract.types'
import { formatDay, formatMoment, formatMoney, formatNumber } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { AmendDialog, CancelDialog, MissingList, SignDialog } from '../components/ContractDialogs'
import ClausesEditor from '../components/ClausesEditor'
import DevicePicker from '../components/DevicePicker'
import DeviceTable from '../components/DeviceTable'
import DocumentsPanel from '../components/DocumentsPanel'
import HistoryPanel from '../components/HistoryPanel'
import PerformancePanel from '../components/PerformancePanel'
import VisitsList from '../components/VisitsList'
import { CompanyLogo, DaysRemaining, NoAccess, StatusBadge } from '../components/bits'
import { companyName, fieldText, typeText } from '../labels'

type Tab = 'summary' | 'devices' | 'performance' | 'protocol' | 'documents' | 'history'

export default function ContractDetailsPage() {
  const { contractId = '' } = useParams()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const [dialog, setDialog] = useState<'sign' | 'cancel' | 'amend' | null>(null)
  const allowed = Boolean(user && canReadMaintenance(user.role))
  const manages = Boolean(user && canManage(user.role))
  const { data: c, error } = useLoad(allowed ? contractId : null, () => contractService.get(contractId), ['contracts'])
  const devices = useLoad(allowed ? contractId : null, () => contractService.devices(contractId), ['contracts'])
  const protocol = useLoad(manages && c?.status === 'draft' ? contractId : null, () => contractService.protocol(contractId), ['contracts'])
  if (!allowed) return <NoAccess />

  const tabs = ([
    { id: 'summary', label: text('الملخص', 'Summary') }, { id: 'devices', label: text('الأجهزة', 'Devices'), count: c?.device_count },
    c?.signed_date && { id: 'performance', label: text('الزيارات والأداء', 'Visits and performance') },
    manages && { id: 'protocol', label: text('البروتوكول', 'Protocol') }, manages && { id: 'documents', label: text('المستندات', 'Documents') },
    { id: 'history', label: text('السجل', 'History') },
  ] as (false | '' | null | undefined | { id: Tab; label: string; count?: number })[]).filter((tab) => Boolean(tab)) as { id: Tab; label: string; count?: number }[]
  const wanted = params.get('tab')
  const tab = tabs.find((item) => item.id === wanted)?.id ?? 'summary'
  const open = c && c.status !== 'cancelled' && c.status !== 'expired'

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1400px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('عقود الصيانة', 'Maintenance contracts')} current={c?.contract_number ?? text('العقد', 'Contract')} title={c?.title ?? text('عقد صيانة', 'Maintenance contract')}
        description={c ? `${companyName(c.company, language)} · ${displayHospitalName(c.hospital.name, language)}` : ''}
        actions={c && manages && <div className="flex flex-wrap gap-2">
          {c.status === 'draft' && <><Link to={`/maintenance/contracts/${c.id}/edit`} className={secondaryButton}><Pencil size={16} aria-hidden="true" />{text('تعديل', 'Edit')}</Link>
            <button type="button" className={primaryButton} disabled={!protocol.data} onClick={() => setDialog('sign')}><Signature size={16} aria-hidden="true" />{text('تسجيل التوقيع', 'Record the signature')}</button></>}
          {open && c.signed_date && <button type="button" className={primaryButton} disabled={!devices.data} onClick={() => setDialog('amend')}><FilePen size={16} aria-hidden="true" />{text('ملحق تعديل', 'Amendment')}</button>}
          {open && <button type="button" className={dangerButton} onClick={() => setDialog('cancel')}><Ban size={16} aria-hidden="true" />{text('إلغاء العقد', 'Cancel contract')}</button>}
        </div>} />
      {error ? <Notice tone="error" action={<Link to="/maintenance/contracts" className={secondaryButton}>{text('العودة إلى العقود', 'Back to contracts')}</Link>}>{apiErrorText(error, language)}</Notice>
        : !c ? <LoadingState variant="page" label={text('جارٍ تحميل العقد...', 'Loading the contract...')} /> : <>
          {c.status === 'cancelled' && <Notice tone="error"><strong>{text('ألغي العقد', 'Cancelled')} {formatMoment(c.cancelled_at, language)}:</strong> <span dir="auto">{c.cancel_reason}</span></Notice>}
          {c.status === 'expiring_soon' && <Notice tone="warning">{text(`ينتهي هذا العقد في ${formatDay(c.end_date, language)}.`, `This contract ends on ${formatDay(c.end_date, language)}.`)} (<DaysRemaining days={c.days_remaining} />)</Notice>}
          {protocol.data && !protocol.data.ready && <MissingList state={protocol.data} />}
          <Tabs label={text('أقسام العقد', 'Contract sections')} tabs={tabs} value={tab} onChange={(id) => setParams(id === 'summary' ? {} : { tab: id }, { replace: true })} />
          {tab === 'summary' && <Summary contract={c} />}
          {tab === 'devices' && <Devices contract={c} manages={manages} devices={devices} />}
          {tab === 'performance' && <><PerformancePanel contractId={c.id} /><Card title={text('الزيارات والأعمال', 'Visits and work')}><VisitsList contractId={c.id} /></Card></>}
          {tab === 'protocol' && <Protocol contract={c} />}
          {tab === 'documents' && <DocumentsPanel contract={c} />}
          {tab === 'history' && <HistoryPanel contractId={c.id} />}
          {dialog === 'sign' && protocol.data && <SignDialog contract={c} state={protocol.data} onClose={() => setDialog(null)} />}
          {dialog === 'cancel' && <CancelDialog contract={c} onClose={() => setDialog(null)} />}
          {dialog === 'amend' && devices.data && <AmendDialog contract={c} devices={devices.data} onClose={() => setDialog(null)} />}
        </>}
    </main>
  )
}

function Summary({ contract: c }: { contract: MaintenanceContract }) {
  const { language, text } = useLanguage()
  const hours = (value: number | null) => value === null ? text('غير محدد', 'Not agreed') : text(`${formatNumber(value, language)} ساعة`, `${value} hours`)
  const signer = (name: string | null, title: string | null) => name && <span dir="auto">{name}{title && ` · ${title}`}</span>
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="min-w-0 space-y-5">
        <Card title={text('بيانات العقد', 'Contract')} actions={<StatusBadge status={c.status} />}><Facts items={[
          [fieldText('contract_number', language), <span key="number" dir="ltr">{c.contract_number}</span>], [fieldText('contract_type', language), typeText(c.contract_type, language)],
          [text('المستشفى', 'Hospital'), displayHospitalName(c.hospital.name, language)], [fieldText('start_date', language), formatDay(c.start_date, language)],
          [fieldText('end_date', language), formatDay(c.end_date, language)], [text('المتبقي', 'Remaining'), <DaysRemaining key="days" days={c.days_remaining} />],
          [fieldText('preventive_visits_per_year', language), c.preventive_visits_per_year === null ? text('غير محدد', 'Not agreed') : formatNumber(c.preventive_visits_per_year, language)],
          [text('زمن الاستجابة', 'Response time'), hours(c.response_time_hours)], [text('زمن الإصلاح', 'Repair time'), hours(c.repair_time_hours)],
          [text('قطع الغيار', 'Spare parts'), c.parts_included ? text('مشمولة', 'Included') : text('غير مشمولة', 'Not included')],
          [fieldText('exclusions', language), c.exclusions], [fieldText('renewal_notice_days', language), formatNumber(c.renewal_notice_days, language)],
        ]} /></Card>
        {!c.commercial_hidden && <Card title={text('البيانات المالية', 'Commercial terms')}><Facts columns={2} items={[
          [fieldText('value', language), formatMoney(c.value, c.currency, language)], [fieldText('payment_terms', language), c.payment_terms],
          [fieldText('penalties', language), c.penalties], [fieldText('notes', language), c.notes],
        ]} /></Card>}
      </div>
      <div className="min-w-0 space-y-5">
        <Card title={text('شركة الصيانة', 'Maintenance company')}><div className="space-y-3 p-5 text-sm">
          <CompanyLogo company={c.company} size="h-20 w-32 p-2" />
          <Link to={`/maintenance/companies/${c.company.id}`} className="block text-base font-bold text-teal-800 hover:underline">{companyName(c.company, language)}</Link>
          {c.company.contact_person && <p dir="auto">{c.company.contact_person}</p>}
          {c.company.phone && <p><a href={`tel:${c.company.phone}`} dir="ltr" className="font-semibold text-teal-800 hover:underline">{c.company.phone}</a></p>}
          {c.company.email && <p className="break-all"><a href={`mailto:${c.company.email}`} dir="ltr" className="text-teal-800 hover:underline">{c.company.email}</a></p>}
        </div></Card>
        <Card title={text('التوقيع', 'Signature')}>{c.signed_date ? <dl className="space-y-3 p-5 text-sm">
          {([[text('تاريخ التوقيع', 'Signing date'), formatDay(c.signed_date, language)], [text('عن المستشفى', 'For the hospital'), signer(c.first_party_name, c.first_party_title)], [text('عن الشركة', 'For the company'), signer(c.second_party_name, c.second_party_title)]] as const).map(([label, value]) => <div key={label}><dt className="text-xs font-bold text-slate-500">{label}</dt><dd className="mt-0.5 font-semibold">{value}</dd></div>)}
        </dl> : <p className="p-5 text-sm text-slate-500">{text('لم يوقع بعد.', 'Not signed yet.')}</p>}</Card>
      </div>
    </div>
  )
}

function Devices({ contract, manages, devices }: { contract: MaintenanceContract; manages: boolean; devices: ReturnType<typeof useLoad<Awaited<ReturnType<typeof contractService.devices>>>> }) {
  const { language, text } = useLanguage()
  const [picking, setPicking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const editable = manages && contract.status === 'draft'
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError('')
    try { await action(); setPicking(false) } catch (reason) { setError(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  return (
    <Card title={text('الأجهزة المشمولة', 'Covered devices')} actions={editable && <button type="button" className={secondaryButton} onClick={() => { setError(''); setPicking(true) }}><Plus size={16} aria-hidden="true" />{text('إضافة أجهزة', 'Add devices')}</button>}>
      {error && !picking && <div className="p-5 pb-0"><Notice tone="error">{error}</Notice></div>}
      {devices.error ? <div className="p-5"><Notice tone="error">{apiErrorText(devices.error, language)}</Notice></div> : !devices.data ? <LoadingState label={text('جارٍ تحميل الأجهزة...', 'Loading devices...')} count={3} />
        : !devices.data.length ? <EmptyState title={text('لم تُضف أي أجهزة بعد', 'No devices added yet')} />
        : <DeviceTable devices={devices.data} action={editable ? (d) => <button type="button" disabled={busy} aria-label={text(`إزالة ${d.device_code}`, `Remove ${d.device_code}`)} onClick={() => void run(() => contractService.removeDevice(contract.id, d.id))} className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-rose-200 px-3 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-60"><X size={14} aria-hidden="true" />{text('إزالة', 'Remove')}</button> : undefined} />}
      {!editable && manages && contract.signed_date && <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{text('تتغير أجهزة العقد الموقع بملحق تعديل فقط.', 'The devices of a signed contract change only through an amendment.')}</p>}
      {picking && <DevicePicker hospitalId={contract.hospital.id} exclude={devices.data?.map((d) => d.id) ?? []} busy={busy} error={error} onClose={() => setPicking(false)} onChoose={(more) => void run(() => contractService.addDevices(contract.id, more.map((d) => d.id)))} />}
    </Card>
  )
}

function Protocol({ contract }: { contract: MaintenanceContract }) {
  const { language, text } = useLanguage()
  const clauses = useLoad(contract.id, () => contractService.clauses(contract.id))
  const [preview, setPreview] = useState<'ar' | 'en' | null>(null)
  const signed = contract.signed_date !== null
  return (
    <Card title={text('بنود البروتوكول', 'Protocol clauses')} actions={<div className="flex flex-wrap gap-2">
      {signed ? <button type="button" className={primaryButton} onClick={() => setPreview(contract.protocol_language)}><Printer size={16} aria-hidden="true" />{text('طباعة البروتوكول النهائي', 'Print the final protocol')}</button>
        : (['ar', 'en'] as const).map((side) => <button key={side} type="button" className={secondaryButton} onClick={() => setPreview(side)}><Printer size={16} aria-hidden="true" />{side === 'ar' ? text('معاينة المسودة بالعربية', 'Preview draft in Arabic') : text('معاينة المسودة بالإنجليزية', 'Preview draft in English')}</button>)}
      {preview && <PdfDialog title={text('بروتوكول صيانة أجهزة طبية', 'Medical equipment maintenance protocol')} fileName={`MP-${contract.contract_number.replace(/[^\w.-]+/g, '-')}${signed ? '' : '-draft'}.pdf`} load={() => apiBlob(`/maintenance-contracts/${contract.id}/protocol.pdf?language=${preview}`)} onClose={() => setPreview(null)} />}
    </div>}><div className="p-5">
      {clauses.error ? <Notice tone="error">{apiErrorText(clauses.error, language)}</Notice> : !clauses.data ? <LoadingState label={text('جارٍ تحميل البنود...', 'Loading clauses...')} count={3} />
        : <ClausesEditor key={`${contract.id}|${contract.status}`} data={clauses.data} onSave={(set) => contractService.setClauses(contract.id, set)} onReset={() => contractService.setClauses(contract.id, null)} resetLabel={text('استعادة قالب المؤسسة', 'Restore the organization’s template')} />}
    </div></Card>
  )
}
