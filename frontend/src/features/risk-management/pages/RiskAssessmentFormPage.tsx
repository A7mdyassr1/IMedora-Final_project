import { useMemo } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import type { RiskCallerContext } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import RiskAssessmentForm from '../components/RiskAssessmentForm'

export default function RiskAssessmentFormPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const caller = useMemo<RiskCallerContext | null>(() => user ? ({
    user_id: user.id, full_name: user.full_name, organization_id: user.organization_id,
    hospital_id: user.hospital_id, role: user.role,
  }) : null, [user])
  const canWrite = Boolean(caller && ['admin', 'biomedical_engineer'].includes(caller.role))
  const deviceId = params.get('deviceId') ?? undefined
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-4xl flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('تقييم جديد', 'New assessment')}
      title={text('تسجيل تقييم مخاطر', 'Record risk assessment')}
      description={text('سجّل مستوى الخطورة والملاحظات للجهاز المحدد. لا تُحسب درجة أو عوامل تلقائيًا.', 'Record the risk level and notes for the selected device. Scores or factors are not calculated automatically.')}
      actions={<Link to="/risk-management" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50]"><BackIcon size={16} aria-hidden="true" />{text('العودة لإدارة المخاطر', 'Back to risk management')}</Link>}
    />
    {!canWrite ? <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center text-sm text-amber-900">{text('لا تملك صلاحية تسجيل تقييمات المخاطر.', 'You do not have permission to record risk assessments.')}</section> : <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-6">
      <RiskAssessmentForm initialDeviceId={deviceId} onSaved={(assessment) => navigate(`/risk-management/assessments/${encodeURIComponent(assessment.id)}`, { replace: true, state: { noticeKey: 'created' } })} />
    </section>}
  </main>
}
