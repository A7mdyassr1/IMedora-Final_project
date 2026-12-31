import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Archive, ArchiveRestore, FileText, Monitor, Pencil } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import LoadingState from '../../../components/ui/loading-state'
import { Card, Dialog, DialogActions, EmptyState, Facts, Notice } from '../../../components/ui/form'
import { secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService, contractService } from '../../../services/contract.service'
import type { MaintenanceCompany } from '../../../types/contract.types'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import CompanyDialog from '../components/CompanyDialog'
import ContractTable from '../components/ContractTable'
import DeviceTable from '../components/DeviceTable'
import VisitsList from '../components/VisitsList'
import { CompanyLogo, NoAccess } from '../components/bits'
import { companyName } from '../labels'

export default function CompanyDetailsPage() {
  const { companyId = '' } = useParams()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const allowed = Boolean(user && canReadMaintenance(user.role))
  const company = useLoad(allowed ? companyId : null, () => companyService.get(companyId), ['contracts'])
  const contracts = useLoad(allowed ? companyId : null, () => contractService.list({ company_id: companyId, page_size: 100, sort: 'end_date', order: 'desc' }), ['contracts'])
  const devices = useLoad(allowed ? companyId : null, () => companyService.devices(companyId, 1, 100), ['contracts'])
  const [editing, setEditing] = useState(false)
  const [archiving, setArchiving] = useState(false)
  if (!allowed) return <NoAccess />
  const c = company.data

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1400px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('شركات الصيانة', 'Maintenance companies')} current={text('بيانات الشركة', 'Company details')} title={c ? companyName(c, language) : text('بيانات الشركة', 'Company details')}
        description={c?.specialities ?? text('بيانات الشركة وعقودها وزياراتها.', 'The company, its contracts and its visits.')}
        actions={c && user && canManage(user.role) && <div className="flex flex-wrap gap-2">
          <button type="button" className={secondaryButton} onClick={() => setEditing(true)}><Pencil size={16} aria-hidden="true" />{text('تعديل', 'Edit')}</button>
          {user.role === 'admin' && <button type="button" className={secondaryButton} onClick={() => setArchiving(true)}>{c.is_active ? <Archive size={16} aria-hidden="true" /> : <ArchiveRestore size={16} aria-hidden="true" />}{c.is_active ? text('أرشفة', 'Archive') : text('استعادة', 'Restore')}</button>}
        </div>} />
      {company.error ? <Notice tone="error" action={<Link to="/maintenance/companies" className={secondaryButton}>{text('العودة إلى الشركات', 'Back to companies')}</Link>}>{apiErrorText(company.error, language)}</Notice>
        : !c ? <LoadingState variant="page" label={text('جارٍ تحميل الشركة...', 'Loading the company...')} /> : <>
          {!c.is_active && <Notice tone="warning">{text('هذه الشركة مؤرشفة: لا يمكن اختيارها في عقود أو زيارات جديدة.', 'This company is archived: it cannot be chosen for new contracts or visits.')}</Notice>}
          <Card><div className="flex flex-col sm:flex-row sm:items-start">
            <div className="p-5 pb-0 sm:pb-5 sm:pe-0"><CompanyLogo company={c} size="h-24 w-36 p-2" /></div>
            <div className="min-w-0 flex-1"><Facts items={[
              [text('الاسم بالعربية', 'Name in Arabic'), c.name_ar], [text('الاسم بالإنجليزية', 'Name in English'), c.name_en],
              [text('المسؤول عن التواصل', 'Contact person'), c.contact_person],
              [text('الهاتف', 'Phone'), c.phone && <a key="phone" href={`tel:${c.phone}`} dir="ltr" className="text-teal-800 hover:underline">{c.phone}</a>],
              [text('البريد الإلكتروني', 'Email'), c.email && <a key="email" href={`mailto:${c.email}`} dir="ltr" className="text-teal-800 hover:underline">{c.email}</a>],
              [text('العنوان', 'Address'), c.address], [text('رقم السجل التجاري', 'Commercial register'), c.commercial_register],
              [text('الرقم الضريبي', 'Tax number'), c.tax_number], [text('ملاحظات', 'Notes'), c.notes],
            ]} /></div>
          </div></Card>
          <Card title={text('العقود', 'Contracts')} icon={<FileText size={18} className="text-teal-700" aria-hidden="true" />}>
            {contracts.error ? <div className="p-5"><Notice tone="error">{apiErrorText(contracts.error, language)}</Notice></div> : !contracts.data ? <LoadingState label="" count={2} />
              : contracts.data.total ? <ContractTable contracts={contracts.data.items} hideCompany /> : <EmptyState title={text('لا توجد عقود مع هذه الشركة', 'No contracts with this company')} />}
          </Card>
          <Card title={text('الأجهزة المشمولة حاليًا', 'Devices covered today')} icon={<Monitor size={18} className="text-teal-700" aria-hidden="true" />}>
            {devices.error ? <div className="p-5"><Notice tone="error">{apiErrorText(devices.error, language)}</Notice></div> : !devices.data ? <LoadingState label="" count={2} />
              : devices.data.total ? <DeviceTable devices={devices.data.items} showHospital={user?.role === 'admin'} /> : <EmptyState title={text('لا توجد أجهزة مشمولة بعقد ساري', 'No device is covered by a contract in force')} />}
          </Card>
          <Card title={text('الزيارات والأعمال', 'Visits and work')}><VisitsList companyId={c.id} /></Card>
        </>}
      {editing && c && <CompanyDialog company={c} onClose={() => setEditing(false)} onSaved={() => setEditing(false)} />}
      {archiving && c && <ArchiveDialog company={c} onClose={() => setArchiving(false)} />}
    </main>
  )
}

function ArchiveDialog({ company, onClose }: { company: MaintenanceCompany; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function confirm() {
    setBusy(true)
    try { await companyService.update(company.id, { is_active: !company.is_active }); onClose() }
    catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog busy={busy} onClose={onClose} title={company.is_active ? text('أرشفة الشركة؟', 'Archive this company?') : text('استعادة الشركة؟', 'Restore this company?')}
      description={company.is_active ? text('تبقى عقودها وزياراتها السابقة محفوظة، ولن تظهر في العقود والزيارات الجديدة.', 'Its contracts and past visits stay. It is no longer offered for new contracts and visits.') : text('ستظهر من جديد عند إضافة العقود والزيارات.', 'It will be offered again for new contracts and visits.')}>
      {error && <Notice tone="error">{error}</Notice>}
      <DialogActions busy={busy} danger={company.is_active} onCancel={onClose} onSubmit={() => void confirm()} submitLabel={company.is_active ? text('أرشفة', 'Archive') : text('استعادة', 'Restore')} />
    </Dialog>
  )
}
