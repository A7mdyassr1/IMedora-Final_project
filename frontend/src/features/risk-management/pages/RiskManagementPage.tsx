import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ClipboardCheck, CircleAlert, CircleHelp, FileSearch, Plus, RotateCw, Search, ShieldAlert, ShieldCheck, X } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { deviceService } from '../../../services/device.service'
import { riskService } from '../../../services/risk.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import type { DeviceResponse, RiskLevel } from '../../../types/device.types'
import type { RiskAssessment, RiskCallerContext } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayDepartmentName, displayDeviceName, displayLocation } from '../../../locales/displayLabels'
import { getRiskLabel, riskLevels } from '../data/riskLabels'
import RiskLevelBadge from '../components/RiskLevelBadge'
import './RiskManagementPage.css'

const PAGE_SIZE = 10
const LOAD_SIZE = 100

function SummaryCard({ label, count, icon: Icon, tone }: {
  label: string; count: number | string; icon: typeof ClipboardCheck; tone: string
}) {
  return <article className="flex min-w-0 items-start gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.025]">
    <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-lg ${tone}`}><Icon size={18} aria-hidden="true" /></span>
    <div className="min-w-0"><p className="text-xs font-bold text-slate-600">{label}</p><p className="mt-2 text-2xl font-extrabold tabular-nums text-[#173b50]">{count}</p></div>
  </article>
}

function formatDate(value: string | null | undefined, locale: string) {
  if (!value) return '—'
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(new Date(value))
}

export default function RiskManagementPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const caller = useMemo<RiskCallerContext | null>(() => user ? ({
    user_id: user.id, full_name: user.full_name, organization_id: user.organization_id,
    hospital_id: user.hospital_id, role: user.role,
  }) : null, [user])
  const canRead = Boolean(caller && ['admin', 'biomedical_engineer', 'technician'].includes(caller.role))
  const canWrite = Boolean(caller && ['admin', 'biomedical_engineer'].includes(caller.role))
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [assessments, setAssessments] = useState<RiskAssessment[]>([])
  const [loadedKey, setLoadedKey] = useState('')
  const [errorKey, setErrorKey] = useState('')
  const [includeArchived, setIncludeArchived] = useState(false)
  const [query, setQuery] = useState('')
  const [riskLevel, setRiskLevel] = useState<RiskLevel | ''>('')
  const [historyQuery, setHistoryQuery] = useState('')
  const [historyPage, setHistoryPage] = useState(1)
  const [retry, setRetry] = useState(0)

  const loadKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${includeArchived}:${retry}`
  const loading = canRead && loadedKey !== loadKey && errorKey !== loadKey
  const error = errorKey === loadKey

  const reload = useCallback(() => setRetry((value) => value + 1), [])

  useEffect(() => {
    return subscribeDomainEvents(['risk', 'devices'], reload)
  }, [reload])

  useEffect(() => {
    let active = true
    if (!caller || !canRead) return () => { active = false }
    const deviceParams = {
      page: 1, page_size: LOAD_SIZE,
      include_archived: caller.role === 'admin' && includeArchived,
      is_admin: caller.role === 'admin' && includeArchived,
      hospital_id: caller.hospital_id,
    }
    async function load() {
      try {
        const deviceFirst = await deviceService.listDevices(deviceParams)
        const assessmentFirst = await riskService.listAssessments({ page: 1, page_size: LOAD_SIZE, hospital_id: caller!.hospital_id }, caller!)
        const [deviceRest, assessmentRest] = await Promise.all([
          Promise.all(Array.from({ length: Math.ceil(deviceFirst.total / LOAD_SIZE) - 1 }, (_, index) => deviceService.listDevices({ ...deviceParams, page: index + 2 }))),
          Promise.all(Array.from({ length: Math.ceil(assessmentFirst.total / LOAD_SIZE) - 1 }, (_, index) => riskService.listAssessments({ page: index + 2, page_size: LOAD_SIZE, hospital_id: caller!.hospital_id }, caller!))),
        ])
        const allDevices = [...deviceFirst.items, ...deviceRest.flatMap((result) => result.items)]
        const allAssessments = [...assessmentFirst.items, ...assessmentRest.flatMap((result) => result.items)]
        if (!active) return
        const scopedDevices = allDevices.filter((device) => device.organization_id === caller!.organization_id && device.hospital_id === caller!.hospital_id)
        setDevices(scopedDevices)
        setAssessments(allAssessments)
        setLoadedKey(loadKey)
      } catch {
        if (!active) return
        setDevices([])
        setAssessments([])
        setErrorKey(loadKey)
      }
    }
    void load()
    return () => { active = false }
  }, [caller, canRead, includeArchived, retry, loadKey])

  const scopedDevices = devices
  const assessedDeviceIds = useMemo(() => new Set(assessments.map((item) => item.device.id)), [assessments])
  const unassessedCount = scopedDevices.filter((device) => !assessedDeviceIds.has(device.id)).length
  const countsByRisk = useMemo(() => scopedDevices.reduce<Record<RiskLevel, number>>((counts, device) => {
    if (device.current_risk_level) counts[device.current_risk_level] += 1
    return counts
  }, { low: 0, medium: 0, high: 0, critical: 0 }), [scopedDevices])
  const latestAssessmentByDevice = useMemo(() => {
    const latest = new Map<string, RiskAssessment>()
    for (const item of assessments) {
      const previous = latest.get(item.device.id)
      if (!previous || new Date(item.assessed_at).getTime() > new Date(previous.assessed_at).getTime()) latest.set(item.device.id, item)
    }
    return latest
  }, [assessments])

  const visibleDevices = useMemo(() => {
    const term = query.trim().toLocaleLowerCase()
    return scopedDevices.filter((device) => {
      const displayName = displayDeviceName(device.name, language)
      const displayDept = displayDepartmentName(device.department_name, language)
      const matchesText = !term || `${device.name} ${displayName} ${device.device_code} ${device.department_name} ${displayDept}`.toLocaleLowerCase().includes(term)
      return matchesText && (!riskLevel || device.current_risk_level === riskLevel)
    }).sort((a, b) => displayDeviceName(a.name, language).localeCompare(displayDeviceName(b.name, language), language === 'en' ? 'en' : 'ar'))
  }, [scopedDevices, query, riskLevel, language])

  const visibleHistory = useMemo(() => {
    const term = historyQuery.trim().toLocaleLowerCase()
    return assessments.filter((item) => {
      const displayName = displayDeviceName(item.device.name, language)
      const displayAssessor = displayDemoPersonName(item.assessed_by.name, language)
      const matchesText = !term || `${item.device.name} ${displayName} ${item.device.device_code} ${item.id} ${item.assessed_by.name} ${displayAssessor}`.toLocaleLowerCase().includes(term)
      return matchesText
    }).sort((a, b) => new Date(b.assessed_at).getTime() - new Date(a.assessed_at).getTime())
  }, [assessments, historyQuery, language])

  const pageCount = Math.max(1, Math.ceil(visibleHistory.length / PAGE_SIZE))
  const historyItems = visibleHistory.slice((historyPage - 1) * PAGE_SIZE, historyPage * PAGE_SIZE)
  const inputClass = 'h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-100'
  const needsAssessmentDevices = visibleDevices.filter((device) => !assessedDeviceIds.has(device.id))

  return <main dir={getLanguageDirection(language)} className="risk-management-page mx-auto flex min-h-full w-full min-w-0 max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('إدارة المخاطر', 'Risk management')}
      title={text('إدارة مخاطر الأجهزة الطبية', 'Medical device risk management')}
      description={text('تابع حالة تقييم الأجهزة الطبية، واعرف الأجهزة التي تحتاج إلى تقييم أو مراجعة.', 'Track device risk assessments and identify devices requiring evaluation or review.')}
      actions={canWrite ? <Link to="/risk-management/assessments/new" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#149978] px-4 text-sm font-bold text-white shadow-sm transition hover:bg-[#0e7560]"><Plus size={16} aria-hidden="true" />{text('تقييم جهاز', 'Assess device')}</Link> : undefined}
    />
    {!canRead ? <section role="alert" className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-10 text-center"><ShieldCheck size={28} className="mx-auto mb-3 text-amber-700" aria-hidden="true" /><h2 className="font-bold text-amber-950">{text('لا تملك صلاحية عرض إدارة المخاطر', 'You do not have permission to view risk management')}</h2><p className="mt-1 text-sm text-amber-900">{text('تتوفر بيانات المخاطر للموظفين المخولين فقط.', 'Risk management data is available to authorized staff only.')}</p></section> : <>
      {caller?.role === 'admin' && <div className="flex justify-start"><label className="inline-flex min-h-9 items-center gap-2 text-xs font-semibold text-slate-500"><input type="checkbox" checked={includeArchived} onChange={(event) => setIncludeArchived(event.target.checked)} className="h-4 w-4 accent-teal-700" />{text('تضمين الأجهزة المؤرشفة', 'Include archived devices')}</label></div>}

      <section aria-label={text('ملخص الأجهزة', 'Devices summary')} className="space-y-3">
        <div><h2 className="text-base font-extrabold text-[#173b50]">{text('ملخص الأجهزة', 'Devices summary')}</h2></div>
        <div className="grid min-w-0 grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6">
          <SummaryCard label={text('إجمالي الأجهزة', 'Total devices')} count={loading ? '—' : scopedDevices.length} icon={ClipboardCheck} tone="bg-sky-50 text-sky-700" />
          <SummaryCard label={text('لم يتم تقييمها', 'Unassessed')} count={loading ? '—' : unassessedCount} icon={CircleHelp} tone="bg-slate-100 text-slate-600" />
          <SummaryCard label={text('خطورة منخفضة', 'Low risk')} count={loading ? '—' : countsByRisk.low} icon={ShieldCheck} tone="bg-emerald-50 text-emerald-700" />
          <SummaryCard label={text('خطورة متوسطة', 'Medium risk')} count={loading ? '—' : countsByRisk.medium} icon={CircleAlert} tone="bg-amber-50 text-amber-800" />
          <SummaryCard label={text('خطورة عالية', 'High risk')} count={loading ? '—' : countsByRisk.high} icon={ShieldAlert} tone="bg-orange-50 text-orange-800" />
          <SummaryCard label={text('خطورة حرجة', 'Critical risk')} count={loading ? '—' : countsByRisk.critical} icon={AlertTriangle} tone="bg-rose-50 text-rose-800" />
        </div>
        <p className="text-[11px] text-slate-500">{text('مستويات الخطورة حسب بيانات الأجهزة الحالية. حالة التقييم تعتمد على وجود تقييم محفوظ.', 'Risk levels reflect current device records. Assessment status depends on whether a saved assessment exists.')}</p>
      </section>

      <section className="min-w-0 rounded-2xl border border-amber-200 bg-amber-50/50 shadow-sm" aria-labelledby="risk-needs-assessment-heading">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-100 px-4 py-4 sm:px-5"><div><h2 id="risk-needs-assessment-heading" className="text-base font-extrabold text-[#173b50]">{text('الأجهزة التي تحتاج إلى تقييم', 'Devices needing assessment')}</h2><p className="mt-1 text-xs text-slate-600">{text('هذه الأجهزة ليس لها تقييم محفوظ حتى الآن.', 'These devices do not have a saved risk assessment yet.')}</p></div><span className="rounded-full bg-white px-3 py-1 text-xs font-bold text-slate-700">{loading ? '—' : text(`${needsAssessmentDevices.length} جهاز`, `${needsAssessmentDevices.length} device(s)`)}</span></div>
        {loading ? <p role="status" className="p-6 text-center text-sm text-slate-500">{text('جارٍ تحميل الأجهزة...', 'Loading devices...')}</p> : error ? <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm text-rose-800"><span>{text('تعذر تحميل قائمة الأجهزة.', 'Could not load devices list.')}</span><button type="button" onClick={reload} className="font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div> : needsAssessmentDevices.length === 0 ? <div className="px-4 py-7 text-center"><ShieldCheck size={25} className="mx-auto mb-2 text-emerald-700" aria-hidden="true" /><p className="text-sm font-bold text-slate-700">{text('لا توجد أجهزة تحتاج إلى تقييم حاليًا.', 'No devices currently need an assessment.')}</p><p className="mt-1 text-xs text-slate-500">{text('الأجهزة المعروضة في القائمة أدناه لديها تقييم محفوظ.', 'The devices listed below already have saved assessments.')}</p></div> : <ul className="grid min-w-0 grid-cols-1 gap-3 p-3 sm:grid-cols-2 xl:grid-cols-3">{needsAssessmentDevices.map((device) => <li key={device.id} className="flex min-w-0 flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4"><div><h3 className="break-words text-sm font-extrabold text-slate-800">{displayDeviceName(device.name, language)}</h3><p dir="ltr" className="mt-1 text-start font-mono text-xs text-slate-500">{device.device_code}</p><p className="mt-2 text-xs text-slate-600">{displayDepartmentName(device.department_name, language) || displayLocation(device.location ?? '', language) || text('القسم غير محدد', 'Department not specified')}</p><span className="mt-3 inline-flex rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-600">{text('لم يتم التقييم', 'Not assessed')}</span></div>{canWrite && !device.is_archived ? <Link to={`/risk-management/assessments/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white hover:bg-[#0e7560]"><Plus size={15} aria-hidden="true" />{text('قيّم الجهاز', 'Assess device')}</Link> : device.is_archived ? <span className="text-xs text-slate-500">{text('جهاز مؤرشف', 'Archived device')}</span> : null}</li>)}</ul>}
      </section>

      <section className="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]" aria-labelledby="risk-devices-heading">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div><h2 id="risk-devices-heading" className="text-base font-extrabold text-[#173b50]">{text('الأجهزة وحالة تقييم المخاطر', 'Devices & risk assessment status')}</h2><p className="mt-1 text-xs text-slate-500">{text('تظهر جميع الأجهزة المصرح بها، حتى إن لم يكن لها تقييم سابق.', 'All authorized devices are shown, even if they have no prior assessment.')}</p></div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">{loading ? '—' : text(`${visibleDevices.length} جهاز`, `${visibleDevices.length} device(s)`)}</span>
        </div>
        <div className="grid min-w-0 grid-cols-1 gap-3 border-b border-slate-100 p-3 sm:grid-cols-[minmax(220px,1fr)_minmax(180px,260px)_auto] sm:items-end sm:p-4">
          <label className="min-w-0 text-xs font-semibold text-slate-600">{text('ابحث باسم الجهاز أو رمزه', 'Search by device name or code')}<div className="relative mt-1"><Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={text('اسم الجهاز أو الرمز', 'Device name or code')} className={`${inputClass} ps-9`} /></div></label>
          <label className="min-w-0 text-xs font-semibold text-slate-600">{text('مستوى الخطورة الحالي', 'Current risk level')}<select value={riskLevel} onChange={(event) => setRiskLevel(event.target.value as RiskLevel | '')} className={`${inputClass} mt-1`}><option value="">{text('كل المستويات', 'All levels')}</option>{riskLevels.map((level) => <option key={level} value={level}>{getRiskLabel(level, language)}</option>)}</select></label>
          {(query || riskLevel) && <button type="button" onClick={() => { setQuery(''); setRiskLevel('') }} className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-bold text-slate-600 hover:bg-slate-50"><X size={14} />{text('مسح البحث', 'Clear filters')}</button>}
        </div>
        {error ? <div role="alert" className="m-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-rose-50 p-4 text-sm text-rose-800"><span className="inline-flex items-center gap-2"><AlertTriangle size={16} />{text('تعذر تحميل الأجهزة وسجل التقييمات.', 'Could not load devices and assessment history.')}</span><button type="button" onClick={reload} className="inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div> : loading ? <div role="status" className="p-12 text-center text-sm text-slate-500">{text('جارٍ تحميل الأجهزة...', 'Loading devices...')}</div> : visibleDevices.length === 0 ? <div className="px-5 py-12 text-center"><FileSearch size={28} className="mx-auto mb-3 text-slate-400" aria-hidden="true" /><h3 className="font-bold text-slate-700">{text('لا توجد أجهزة مطابقة', 'No matching devices')}</h3><p className="mt-1 text-sm text-slate-500">{text('جرّب تغيير البحث أو مستوى الخطورة.', 'Try changing your search query or risk level.')}</p><button type="button" onClick={() => { setQuery(''); setRiskLevel('') }} className="mt-3 text-sm font-bold text-teal-800 underline">{text('عرض كل الأجهزة', 'Show all devices')}</button></div> : <>
          <div className="hidden overflow-x-auto xl:block"><table className="w-full min-w-[860px] table-fixed text-start text-sm"><thead className="bg-slate-50 text-[11px] font-bold text-slate-500"><tr><th className="w-[21%] px-4 py-3">{text('الجهاز', 'Device')}</th><th className="w-[12%] px-4 py-3">{text('كود الجهاز', 'Device code')}</th><th className="w-[15%] px-4 py-3">{text('القسم', 'Department')}</th><th className="w-[17%] px-4 py-3">{text('مستوى الخطورة', 'Risk level')}</th><th className="w-[15%] px-4 py-3">{text('آخر تقييم', 'Last assessed')}</th><th className="w-[13%] px-4 py-3">{text('حالة التقييم', 'Assessment status')}</th><th className="px-4 py-3">{text('الإجراء', 'Action')}</th></tr></thead><tbody className="divide-y divide-slate-100">{visibleDevices.map((device) => {
            const latest = latestAssessmentByDevice.get(device.id)
            const assessed = assessedDeviceIds.has(device.id)
            const devName = displayDeviceName(device.name, language)
            const deptName = displayDepartmentName(device.department_name, language) || displayLocation(device.location ?? '', language) || text('غير محدد', 'Not specified')
            return <tr key={device.id} className="align-middle hover:bg-slate-50/70"><td className="px-4 py-3"><p className="truncate font-bold text-slate-800" title={devName}>{devName}</p></td><td dir="ltr" className="px-4 py-3 text-start font-mono text-xs text-slate-500">{device.device_code}</td><td className="px-4 py-3 text-xs text-slate-600">{deptName}</td><td className="px-4 py-3">{device.current_risk_level ? <RiskLevelBadge level={device.current_risk_level} /> : <span className="text-xs text-slate-400">{text('غير محدد', 'Not set')}</span>}</td><td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">{formatDate(latest?.assessed_at, locale)}</td><td className="px-4 py-3"><span className={`inline-flex rounded-full px-2.5 py-1 text-[11px] font-bold ${assessed ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-600'}`}>{assessed ? text('تم التقييم', 'Assessed') : text('لم يتم التقييم', 'Not assessed')}</span></td><td className="px-4 py-3">{assessed ? <Link to={`/risk-management/devices/${encodeURIComponent(device.id)}`} className="inline-flex min-h-8 items-center justify-center whitespace-nowrap rounded-md border border-slate-200 px-2.5 text-[11px] font-bold text-[#173b50] hover:bg-slate-50">{text('تفاصيل الجهاز', 'Device details')}</Link> : canWrite && !device.is_archived ? <Link to={`/risk-management/assessments/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex min-h-8 items-center justify-center gap-1 whitespace-nowrap rounded-md bg-[#149978] px-2.5 text-[11px] font-bold text-white hover:bg-[#0e7560]">{text('قيّم الجهاز', 'Assess')}</Link> : <span className="text-xs text-slate-500">{device.is_archived ? text('مؤرشف', 'Archived') : '—'}</span>}</td></tr>
          })}</tbody></table></div>
          <ul className="space-y-3 p-3 xl:hidden">{visibleDevices.map((device) => {
            const latest = latestAssessmentByDevice.get(device.id)
            const assessed = assessedDeviceIds.has(device.id)
            const devName = displayDeviceName(device.name, language)
            const deptName = displayDepartmentName(device.department_name, language) || displayLocation(device.location ?? '', language) || text('غير محدد', 'Not specified')
            return <li key={device.id} className="rounded-xl border border-slate-200 p-4"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><h3 className="break-words text-sm font-extrabold text-slate-800">{devName}</h3><p dir="ltr" className="mt-1 text-start font-mono text-[11px] text-slate-500">{device.device_code}</p></div>{device.current_risk_level ? <RiskLevelBadge level={device.current_risk_level} /> : <span className="text-xs text-slate-400">{text('غير محدد', 'Not set')}</span>}</div><dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs"><div><dt className="text-slate-400">{text('القسم', 'Department')}</dt><dd className="mt-0.5 text-slate-700">{deptName}</dd></div><div><dt className="text-slate-400">{text('حالة التقييم', 'Status')}</dt><dd className="mt-0.5 font-semibold text-slate-700">{assessed ? text('تم التقييم', 'Assessed') : text('لم يتم التقييم', 'Not assessed')}</dd></div><div className="col-span-2"><dt className="text-slate-400">{text('آخر تقييم', 'Last assessed')}</dt><dd className="mt-0.5 text-slate-700">{formatDate(latest?.assessed_at, locale)}</dd></div></dl><div className="mt-3">{assessed ? <Link to={`/risk-management/devices/${encodeURIComponent(device.id)}`} className="inline-flex min-h-9 w-full items-center justify-center rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50]">{text('تفاصيل الجهاز', 'Device details')}</Link> : canWrite && !device.is_archived ? <Link to={`/risk-management/assessments/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex min-h-9 w-full items-center justify-center gap-2 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white"><Plus size={14} />{text('قيّم الجهاز', 'Assess device')}</Link> : <span className="text-xs text-slate-500">{device.is_archived ? text('جهاز مؤرشف', 'Archived device') : '—'}</span>}</div></li>
          })}</ul>
        </>}
      </section>

      <section className="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.025]" aria-labelledby="risk-assessment-history-heading">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5"><div><h2 id="risk-assessment-history-heading" className="text-base font-extrabold text-[#173b50]">{text('التقييمات السابقة', 'Previous assessments')}</h2><p className="mt-1 text-xs text-slate-500">{text('هنا يمكنك مراجعة التقييمات التي تم تسجيلها للأجهزة.', 'Review risk assessments recorded for devices.')}</p></div><span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">{loading ? '—' : text(`${assessments.length} تقييم`, `${assessments.length} assessment(s)`)}</span></div>
        <div className="border-b border-slate-100 p-3 sm:p-4">
          <div className="mb-4 grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-[minmax(220px,1fr)_minmax(180px,260px)]">
            <label className="min-w-0 text-xs font-semibold text-slate-600">{text('ابحث باسم الجهاز أو رقم التقييم', 'Search by device name or assessment ID')}<input value={historyQuery} onChange={(event) => { setHistoryQuery(event.target.value); setHistoryPage(1) }} placeholder={text('اسم الجهاز أو المعرّف', 'Device name or ID')} className={`${inputClass} mt-1`} /></label>
          </div>
          {loading ? <div role="status" className="py-8 text-center text-sm text-slate-500">{text('جارٍ تحميل التقييمات...', 'Loading assessments...')}</div> : error ? <div role="alert" className="p-5 text-center text-sm text-rose-700">{text('تعذر تحميل التقييمات.', 'Could not load assessments.')} <button type="button" onClick={reload} className="font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div> : visibleHistory.length === 0 ? <div className="px-5 py-10 text-center"><FileSearch size={26} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm font-bold text-slate-700">{assessments.length === 0 ? text('لا توجد تقييمات محفوظة حتى الآن.', 'No saved assessments yet.') : text('لا توجد تقييمات تطابق البحث.', 'No assessments match your search.')}</p><p className="mt-1 text-xs text-slate-500">{text('يمكنك بدء تقييم من قسم الأجهزة أعلاه.', 'You can start an assessment from the devices section above.')}</p></div> : <>
            <div className="hidden overflow-x-auto xl:block"><table className="w-full min-w-[760px] table-fixed text-start text-sm"><thead className="bg-slate-50 text-[11px] font-bold text-slate-500"><tr><th className="w-[16%] px-4 py-3">{text('رقم التقييم', 'Assessment ID')}</th><th className="w-[25%] px-4 py-3">{text('الجهاز', 'Device')}</th><th className="w-[17%] px-4 py-3">{text('مستوى الخطورة', 'Risk level')}</th><th className="w-[17%] px-4 py-3">{text('تاريخ التقييم', 'Assessed at')}</th><th className="w-[17%] px-4 py-3">{text('سجّله', 'Recorded by')}</th><th className="px-4 py-3">{text('الإجراء', 'Action')}</th></tr></thead><tbody className="divide-y divide-slate-100">{historyItems.map((item) => {
              const devName = displayDeviceName(item.device.name, language)
              const assessorName = displayDemoPersonName(item.assessed_by.name, language)
              return <tr key={item.id} className="hover:bg-slate-50/70"><td dir="ltr" title={item.id} className="px-4 py-3 text-start font-mono text-xs text-slate-500">{item.id.slice(0, 8).toUpperCase()}</td><td className="px-4 py-3"><p className="truncate text-xs font-bold text-slate-800" title={devName}>{devName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[10px] text-slate-400">{item.device.device_code}</p></td><td className="px-4 py-3"><RiskLevelBadge level={item.risk_level} /></td><td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">{formatDate(item.assessed_at, locale)}</td><td className="truncate px-4 py-3 text-xs text-slate-600" title={assessorName}>{assessorName}</td><td className="px-4 py-3"><Link to={`/risk-management/assessments/${encodeURIComponent(item.id)}`} className="inline-flex min-h-8 items-center justify-center whitespace-nowrap rounded-md border border-slate-200 px-2.5 text-[11px] font-bold text-[#173b50] hover:bg-slate-50">{text('عرض التفاصيل', 'View details')}</Link></td></tr>
            })}</tbody></table></div>
            <ul className="space-y-3 p-3 xl:hidden">{historyItems.map((item) => {
              const devName = displayDeviceName(item.device.name, language)
              const assessorName = displayDemoPersonName(item.assessed_by.name, language)
              return <li key={item.id} className="rounded-xl border border-slate-200 p-4"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><p dir="ltr" title={item.id} className="text-start font-mono text-[10px] text-slate-400">{item.id.slice(0, 8).toUpperCase()}</p><p className="mt-1 break-words text-sm font-bold text-slate-800">{devName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[10px] text-slate-500">{item.device.device_code}</p></div><RiskLevelBadge level={item.risk_level} /></div><dl className="mt-3 grid grid-cols-2 gap-3 text-xs"><div><dt className="text-slate-400">{text('تاريخ التقييم', 'Assessed at')}</dt><dd className="mt-1 text-slate-700">{formatDate(item.assessed_at, locale)}</dd></div><div><dt className="text-slate-400">{text('سجّله', 'Recorded by')}</dt><dd className="mt-1 break-words text-slate-700">{assessorName}</dd></div></dl><Link to={`/risk-management/assessments/${encodeURIComponent(item.id)}`} className="mt-3 inline-flex min-h-9 w-full items-center justify-center rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50]">{text('عرض التفاصيل', 'View details')}</Link></li>
            })}</ul>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-xs text-slate-500"><span>{text(`الصفحة ${historyPage} من ${pageCount}`, `Page ${historyPage} of ${pageCount}`)}</span><div className="flex gap-2"><button type="button" disabled={historyPage <= 1} onClick={() => setHistoryPage((value) => Math.max(1, value - 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-40">{text('السابق', 'Previous')}</button><button type="button" disabled={historyPage >= pageCount} onClick={() => setHistoryPage((value) => Math.min(pageCount, value + 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-40">{text('التالي', 'Next')}</button></div></div>
          </>}
        </div>
      </section>
    </>}
  </main>
}

