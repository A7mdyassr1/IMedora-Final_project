import PageHeader from '../../../components/layout/PageHeader'
import LoadingState from '../../../components/ui/loading-state'
import { Card, Notice } from '../../../components/ui/form'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import { canCorrectMaintenanceRecord as canManage } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import ClausesEditor from '../components/ClausesEditor'
import { NoAccess } from '../components/bits'

/** The organization's own clauses: every new contract starts with them. */
export default function ProtocolTemplatePage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const allowed = Boolean(user && canManage(user.role))
  const { data, error } = useLoad(allowed ? 'template' : null, contractService.template)
  if (!allowed) return <NoAccess managersOnly />
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1000px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('عقود الصيانة', 'Maintenance contracts')} current={text('قالب البروتوكول', 'Protocol template')} title={text('قالب بروتوكول الصيانة', 'Maintenance protocol template')} description={text('تبدأ كل مسودة بهذه البنود، ويمكن تغييرها داخل المسودة.', 'Every draft starts with these clauses. They can be changed inside the draft.')} />
      <Notice tone="warning">{text('راجع نص البنود مع المستشار القانوني لمؤسستك قبل استخدامها.', 'Have your organization’s legal adviser review the clauses before you use them.')}</Notice>
      <Card><div className="p-5">{error ? <Notice tone="error">{apiErrorText(error, language)}</Notice> : !data ? <LoadingState label={text('جارٍ تحميل القالب...', 'Loading the template...')} count={4} />
        : <ClausesEditor data={data} onSave={contractService.setTemplate} onReset={async () => contractService.setTemplate((await contractService.defaultTemplate()).clauses)} resetLabel={text('استعادة النص الأصلي', 'Restore the original text')} />}</div></Card>
    </main>
  )
}
