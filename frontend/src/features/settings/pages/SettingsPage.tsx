import { useEffect, useState, type ComponentType } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bell, Building2, Languages, ShieldCheck, UserRound, type LucideProps } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import UnsavedChanges, { LeaveDialog } from '../../../components/ui/UnsavedChanges'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { canManageSystemSettings } from '../../adminPermissions'
import { useAuth } from '../../auth/context/AuthContext'
import AccountSection from '../components/AccountSection'
import DisplaySection from '../components/DisplaySection'
import NotificationsSection from '../components/NotificationsSection'
import OrganizationSection from '../components/OrganizationSection'
import SecuritySection from '../components/SecuritySection'

interface Section { id: string; icon: ComponentType<LucideProps>; ar: string; en: string; body: ComponentType<{ onDirty: (dirty: boolean) => void }> }
const sections: Section[] = [
  { id: 'account', icon: UserRound, ar: 'الحساب', en: 'Account', body: AccountSection },
  { id: 'security', icon: ShieldCheck, ar: 'الأمان', en: 'Security', body: SecuritySection },
  { id: 'display', icon: Languages, ar: 'اللغة والعرض', en: 'Language and display', body: DisplaySection },
  { id: 'notifications', icon: Bell, ar: 'الإشعارات', en: 'Notifications', body: NotificationsSection },
  { id: 'organization', icon: Building2, ar: 'المؤسسة', en: 'Organization', body: OrganizationSection },
]

export default function SettingsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const [dirty, setDirty] = useState(false)
  const [leavingTo, setLeavingTo] = useState<string | null>(null)
  const shown = sections.filter((section) => section.id !== 'organization' || canManageSystemSettings(user?.role))
  const current = shown.find((section) => section.id === params.get('section')) ?? shown[0]
  const Body = current.body

  // On a phone the tabs scroll sideways: keep the open one in view.
  useEffect(() => { document.getElementById(`settings-tab-${current.id}`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [current.id])

  function open(id: string) { setDirty(false); setLeavingTo(null); setParams({ section: id }, { replace: true }) }
  function onTabKey(event: React.KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1, ArrowRight: language === 'ar' ? -1 : 1, ArrowLeft: language === 'ar' ? 1 : -1 }[event.key]
    if (!step) return
    event.preventDefault()
    const tabs = [...event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]')]
    tabs[(tabs.indexOf(document.activeElement as HTMLElement) + step + tabs.length) % tabs.length]?.focus()
  }

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1200px] flex-col gap-5 pb-24 text-slate-800 sm:gap-6">
      <PageHeader section={text('إدارة النظام', 'System')} current={text('الإعدادات', 'Settings')} title={text('الإعدادات', 'Settings')} description={text('حسابك وطريقة عمل التطبيق معك.', 'Your account and how the app works for you.')} />
      <div className="grid min-w-0 items-start gap-5 lg:grid-cols-[230px_minmax(0,1fr)]">
        <div role="tablist" aria-label={text('أقسام الإعدادات', 'Settings sections')} onKeyDown={onTabKey} className="flex min-w-0 gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-2 shadow-sm lg:sticky lg:top-4 lg:flex-col">
          {shown.map(({ id, icon: Icon, ar, en }) => (
            <button key={id} type="button" role="tab" id={`settings-tab-${id}`} aria-controls="settings-panel" aria-selected={current.id === id} tabIndex={current.id === id ? 0 : -1}
              onClick={() => { if (id === current.id) return; if (dirty) setLeavingTo(id); else open(id) }}
              className={`inline-flex min-h-11 shrink-0 items-center gap-2.5 rounded-lg px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700 ${current.id === id ? 'bg-teal-50 text-teal-900' : 'text-slate-600 hover:bg-slate-50'}`}>
              <Icon size={18} aria-hidden="true" />{text(ar, en)}
            </button>
          ))}
        </div>
        <div role="tabpanel" id="settings-panel" aria-labelledby={`settings-tab-${current.id}`} className="min-w-0"><Body key={current.id} onDirty={setDirty} /></div>
      </div>
      <UnsavedChanges when={dirty} />
      {leavingTo && <LeaveDialog onStay={() => setLeavingTo(null)} onLeave={() => open(leavingTo)} />}
    </main>
  )
}
