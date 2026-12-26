import LoadingState from '../../../components/ui/loading-state'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Plus, RotateCw, ShieldCheck } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { deviceService } from '../../../services/device.service'
import { riskService } from '../../../services/risk.service'
import type { DeviceResponse } from '../../../types/device.types'
import type { RiskAssessment, RiskAssessmentPage, RiskCallerContext } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDepartmentName, displayDeviceName, displayHospitalName } from '../../../locales/displayLabels'
import { getRiskLabel } from '../data/riskLabels'
import RiskAssessmentList from '../components/RiskAssessmentList'
import RiskLevelBadge from '../components/RiskLevelBadge'

const PAGE_SIZE = 10

export default function RiskDeviceHistoryPage() {
  const { deviceId } = useParams<{ deviceId: string }>()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const caller = useMemo<RiskCallerContext | null>(() => user ? ({
    user_id: user.id, full_name: user.full_name, organization_id: user.organization_id,
    hospital_id: user.hospital_id, role: user.role,
  }) : null, [user])
  const canRead = Boolean(caller && ['admin', 'biomedical_engineer', 'technician'].includes(caller.role))
  const canWrite = Boolean(caller && ['admin', 'biomedical_engineer'].includes(caller.role))
  const [device, setDevice] = useState<DeviceResponse | null>(null)
  const [pageData, setPageData] = useState<RiskAssessmentPage | null>(null)
  const [page, setPage] = useState(1)
  const [loadedKey, setLoadedKey] = useState('')
  const [errorKey, setErrorKey] = useState('')
  const [retryKey, setRetryKey] = useState(0)
  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${deviceId ?? ''}:${page}:${retryKey}`
  const loading = Boolean(canRead && deviceId && loadedKey !== requestKey && errorKey !== requestKey)
  const error = errorKey === requestKey

  useEffect(() => {
    let active = true
    if (!caller || !canRead || !deviceId) return () => { active = false }
    Promise.all([
      deviceService.getDeviceById(deviceId),
      riskService.listDeviceHistory(deviceId, page, PAGE_SIZE, caller),
    ]).then(([deviceResult, history]) => {
      if (active) { setDevice(deviceResult); setPageData(history); setLoadedKey(requestKey) }
    }).catch(() => {
      if (active) { setDevice(null); setPageData(null); setErrorKey(requestKey) }
    })
    return () => { active = false }
  }, [caller, canRead, deviceId, page, retryKey, requestKey])

  const latest: RiskAssessment | undefined = page === 1 ? pageData?.items[0] : undefined
  const pageCount = Math.max(1, Math.ceil((pageData?.total ?? 0) / PAGE_SIZE))
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1400px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('سجل مخاطر الجهاز', 'Device risk history')}
      title={device ? displayDeviceName(device.name, language) : text('سجل مخاطر الجهاز', 'Device risk history')}
      description={device ? `${device.device_code} · ${displayHospitalName(device.hospital_name, language)} · ${displayDepartmentName(device.department_name, language)}` : text('سجل تقييمات المخاطر المرتبطة بالجهاز.', 'Risk assessment history linked to this device.')}
      actions={<Link to="/risk-management" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50]"><BackIcon size={16} aria-hidden="true" />{text('إدارة المخاطر', 'Risk management')}</Link>}
    />
    {!canRead ? <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center text-sm text-amber-900">{text('لا تملك صلاحية عرض تقييمات المخاطر.', 'You do not have permission to view risk assessments.')}</section> : loading ? <LoadingState label={text('جارٍ تحميل سجل الجهاز...', 'Loading device history...')} className="rounded-2xl border border-slate-200 bg-white" /> : error || !device || !pageData ? <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-center text-sm text-rose-800"><p>{text('تعذر تحميل الجهاز أو سجل تقييماته ضمن نطاق صلاحيتك.', 'Could not load the device or its assessment history within your scope.')}</p><button type="button" onClick={() => setRetryKey((value) => value + 1)} className="mt-3 inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div> : <>
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
        <div className="flex items-center gap-3"><span className="grid h-11 w-11 place-items-center rounded-xl bg-teal-50 text-teal-800"><ShieldCheck size={20} aria-hidden="true" /></span><div><p className="text-xs font-semibold text-slate-500">{text('مستوى الخطورة الحالي', 'Current risk level')}</p><div className="mt-1">{device.current_risk_level ? <RiskLevelBadge level={device.current_risk_level} /> : <span className="text-sm font-bold text-slate-500">{text('غير محدد', 'Not specified')}</span>}</div></div></div>
        {canWrite && !device.is_archived && <Link to={`/risk-management/assessments/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560]"><Plus size={16} aria-hidden="true" />{text('تسجيل تقييم', 'Record assessment')}</Link>}
        {device.is_archived && <p className="text-xs text-amber-800">{text('الجهاز مؤرشف؛ سجل التقييمات متاح للقراءة فقط.', 'This device is archived; the assessment log is read-only.')}</p>}
      </section>
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><div><h2 className="font-extrabold text-[#173b50]">{text('تقييمات الجهاز', 'Device assessments')}</h2><p className="mt-1 text-xs text-slate-500">{text(`${pageData.total} تقييم · الأحدث أولًا`, `${pageData.total} assessment(s) · Newest first`)}</p></div>{latest && <span className="text-xs text-slate-500">{text('آخر مستوى مسجل:', 'Latest recorded level:')} {getRiskLabel(latest.risk_level, language)}</span>}</div>
        <RiskAssessmentList items={pageData.items} loading={false} emptyMessage={text('لا توجد تقييمات مخاطر مسجلة لهذا الجهاز.', 'No risk assessments recorded for this device.')} />
        {pageData.total > PAGE_SIZE && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4 text-xs text-slate-500"><span>{text(`الصفحة ${page} من ${pageCount}`, `Page ${page} of ${pageCount}`)}</span><div className="flex gap-2"><button type="button" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-70">{text('السابق', 'Previous')}</button><button type="button" disabled={page >= pageCount} onClick={() => setPage((value) => Math.min(pageCount, value + 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-70">{text('التالي', 'Next')}</button></div></div>}
      </section>
    </>}
  </main>
}
