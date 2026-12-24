import { Bell, CalendarClock, Languages, Palette, Shield, UserRound } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayRoleLabel } from '../../../locales/displayLabels'
import { usePreferences } from '../context/usePreferences'
import { formatRegionalPreview, type NotificationPreferenceKey, type ThemePreference } from '../context/preferencesStore'

const sections = [
  { id: 'appearance', icon: Palette, ar: 'المظهر', en: 'Appearance' },
  { id: 'language', icon: Languages, ar: 'اللغة', en: 'Language' },
  { id: 'notifications', icon: Bell, ar: 'الإشعارات', en: 'Notifications' },
  { id: 'account', icon: UserRound, ar: 'الحساب الشخصي', en: 'Personal account' },
  { id: 'regional', icon: CalendarClock, ar: 'التفضيلات الإقليمية', en: 'Regional preferences' },
  { id: 'security', icon: Shield, ar: 'الأمان والخصوصية', en: 'Security & privacy' },
] as const

const notificationOptions: { key: NotificationPreferenceKey; ar: string; en: string }[] = [
  { key: 'maintenanceReminders', ar: 'تذكيرات الصيانة', en: 'Maintenance reminders' },
  { key: 'ticketAssignments', ar: 'تنبيهات إسناد البلاغات', en: 'Ticket assignment alerts' },
  { key: 'overdueMaintenance', ar: 'تنبيهات الصيانة المتأخرة', en: 'Overdue maintenance alerts' },
  { key: 'qaReminders', ar: 'تذكيرات ضمان الجودة', en: 'QA reminders' },
  { key: 'riskAlerts', ar: 'تنبيهات المخاطر', en: 'Risk alerts' },
  { key: 'systemNotifications', ar: 'إشعارات النظام العامة', en: 'General system notifications' },
]

const themeOptions: { value: ThemePreference; ar: string; en: string; surface: string; panel: string; line: string; ink: string }[] = [
  { value: 'light', ar: 'فاتح', en: 'Light', surface: '#f4f7f8', panel: '#ffffff', line: '#dbe5e8', ink: '#173b50' },
  { value: 'dark', ar: 'داكن', en: 'Dark', surface: '#102a35', panel: '#173b50', line: '#35515c', ink: '#f3f8f9' },
  { value: 'system', ar: 'حسب النظام', en: 'System default', surface: 'linear-gradient(90deg,#f4f7f8 50%,#102a35 50%)', panel: 'linear-gradient(90deg,#fff 50%,#173b50 50%)', line: '#8da1a8', ink: 'linear-gradient(90deg,#173b50 50%,#f3f8f9 50%)' },
]

export default function SettingsPage() {
  const { user } = useAuth()
  const { language, setLanguage, text } = useLanguage()
  const { theme, setTheme, notifications, setNotification, regional, setRegional } = usePreferences()
  const direction = getLanguageDirection(language)
  const regionalPreview = formatRegionalPreview(regional, language)

  return <main dir={direction} className="mx-auto flex min-h-full w-full max-w-[1500px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader section={text('حسابي', 'My account')} current={text('الإعدادات', 'Settings')} title={text('تفضيلات التطبيق', 'Application preferences')} description={text('خصّص طريقة عرض التطبيق واللغة والإشعارات والتنسيقات الإقليمية.', 'Set your appearance, language, notification, and regional preferences.')} />

    <div className="grid items-start gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <nav aria-label={text('أقسام الإعدادات', 'Settings sections')} className="flex gap-2 overflow-x-auto rounded-xl border border-slate-200 bg-white p-2 lg:sticky lg:top-4 lg:flex-col">
        {sections.map(({ id, icon: Icon, ar, en }) => <a key={id} href={`#${id}`} className="inline-flex min-h-10 shrink-0 items-center gap-2 rounded-lg px-3 text-sm font-semibold text-slate-700 hover:bg-teal-50 hover:text-teal-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700"><Icon size={17} aria-hidden="true" />{text(ar, en)}</a>)}
      </nav>

      <div className="min-w-0 space-y-5">
        <section id="appearance" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={Palette} title={text('المظهر', 'Appearance')} description={text('يُطبّق المظهر على جميع صفحات التطبيق.', 'The selected theme applies across the entire application.')} />
          <div className="grid gap-3 sm:grid-cols-3">
            {themeOptions.map((option) => <button key={option.value} type="button" aria-pressed={theme === option.value} onClick={() => setTheme(option.value)} className={`rounded-xl border-2 p-3 text-start transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700 ${theme === option.value ? 'border-teal-600' : 'border-slate-200 hover:border-slate-300'}`}>
              <div aria-hidden="true" className="mb-3 h-20 overflow-hidden rounded-lg border" style={{ background: option.surface, borderColor: option.line }}><div className="m-2 h-4 w-1/2 rounded" style={{ background: option.panel, border: `1px solid ${option.line}` }} /><div className="mx-2 flex gap-1"><span className="h-8 w-1/3 rounded" style={{ background: option.panel, border: `1px solid ${option.line}` }} /><span className="h-8 w-1/2 rounded" style={{ background: option.panel, border: `1px solid ${option.line}` }} /></div></div>
              <span className="block text-sm font-bold text-slate-800">{text(option.ar, option.en)}</span>
              <span className="mt-1 block text-xs text-slate-500">{theme === option.value ? text('محدد', 'Selected') : text('معاينة وتطبيق', 'Preview and apply')}</span>
            </button>)}
          </div>
        </section>

        <section id="language" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={Languages} title={text('اللغة', 'Language')} description={text('يتزامن هذا الاختيار فوراً مع مبدّل اللغة في الترويسة.', 'This choice immediately syncs with the header language switcher.')} />
          <div className="grid gap-3 sm:grid-cols-2">
            <ChoiceCard selected={language === 'ar'} title="العربية" detail="RTL · Cairo" onClick={() => setLanguage('ar')} />
            <ChoiceCard selected={language === 'en'} title="English" detail="LTR · Inter" onClick={() => setLanguage('en')} />
          </div>
        </section>

        <section id="notifications" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={Bell} title={text('الإشعارات', 'Notifications')} description={text('تُحفظ هذه الاختيارات كتفضيلات محلية لهذا المتصفح.', 'These choices are saved as local preferences in this browser.')} />
          <div className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-4">
            {notificationOptions.map(({ key, ar, en }) => <PreferenceSwitch key={key} label={text(ar, en)} checked={notifications[key]} onChange={(value) => setNotification(key, value)} />)}
          </div>
        </section>

        <section id="account" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={UserRound} title={text('الحساب الشخصي', 'Personal account')} description={text('بيانات الحساب الحالي للعرض فقط.', 'Current account details are read-only.')} />
          <dl className="grid gap-4 sm:grid-cols-3">
            <AccountField label={text('الاسم', 'Name')} value={user?.full_name ?? '—'} />
            <AccountField label={text('البريد الإلكتروني', 'Email')} value={user?.email ?? '—'} />
            <AccountField label={text('الدور', 'Role')} value={user ? displayRoleLabel(user.role, language) : '—'} />
          </dl>
        </section>

        <section id="regional" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={CalendarClock} title={text('التفضيلات الإقليمية', 'Regional preferences')} description={text('تُحفظ التنسيقات محلياً لتستخدمها واجهات التاريخ والوقت عند عرضها.', 'Formats are saved locally for date and time displays that support these preferences.')} />
          <div className="grid gap-4 sm:grid-cols-3">
            <label className="block text-sm font-semibold text-slate-700">{text('تنسيق التاريخ', 'Date format')}<select value={regional.dateFormat} onChange={(event) => setRegional({ dateFormat: event.target.value as typeof regional.dateFormat })} className="mt-2 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm"><option value="DD/MM/YYYY">DD/MM/YYYY</option><option value="MM/DD/YYYY">MM/DD/YYYY</option><option value="YYYY-MM-DD">YYYY-MM-DD</option></select></label>
            <label className="block text-sm font-semibold text-slate-700">{text('تنسيق الوقت', 'Time format')}<select value={regional.hourCycle} onChange={(event) => setRegional({ hourCycle: event.target.value as '12' | '24' })} className="mt-2 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm"><option value="24">24 {text('ساعة', 'hour')}</option><option value="12">12 {text('ساعة', 'hour')}</option></select></label>
            <label className="block text-sm font-semibold text-slate-700">{text('أول يوم في الأسبوع', 'First day of the week')}<select value={regional.weekStartsOn} onChange={(event) => setRegional({ weekStartsOn: event.target.value as typeof regional.weekStartsOn })} className="mt-2 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm"><option value="saturday">{text('السبت', 'Saturday')}</option><option value="sunday">{text('الأحد', 'Sunday')}</option><option value="monday">{text('الإثنين', 'Monday')}</option></select></label>
          </div>
          <p className="mt-4 rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-700">{text('معاينة:', 'Preview:')} <span dir="auto" className="font-semibold">{regionalPreview.date} · {regionalPreview.time}</span></p>
        </section>

        <section id="security" className="scroll-mt-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <SectionTitle icon={Shield} title={text('الأمان والخصوصية', 'Security & privacy')} description={text('تعرض هذه الصفحة معلومات الوصول الحالية ولا تغيّر أذونات الحساب.', 'This section shows current access information and does not change account permissions.')} />
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <p className="text-sm font-bold text-slate-800">{text('الدور الحالي', 'Current role')}: {user ? displayRoleLabel(user.role, language) : '—'}</p>
            <p className="mt-2 text-sm text-slate-600">{user?.role === 'admin'
              ? text('يمكنك إدارة المستخدمين والفنيين وإعدادات النظام.', 'You can manage users, technicians, and system administration.')
              : user?.role === 'biomedical_engineer'
                ? text('يمكنك إدارة الفنيين ضمن صلاحيات المستشفى.', 'You can manage technicians within your hospital permissions.')
                : text('تتوفر لك وظائف التطبيق وفق صلاحيات دورك.', 'Application access follows the permissions assigned to your role.')}</p>
            <p className="mt-2 text-xs text-slate-500">{text('تغيير الأذونات أو كلمات المرور غير متاح من تفضيلات التطبيق.', 'Permission changes and password management are not available in application preferences.')}</p>
          </div>
        </section>
      </div>
    </div>
  </main>
}

function SectionTitle({ icon: Icon, title, description }: { icon: typeof Palette; title: string; description: string }) {
  return <header className="mb-5"><h2 className="flex items-center gap-2 text-lg font-extrabold text-[#173b50]"><Icon size={19} aria-hidden="true" />{title}</h2><p className="mt-1 text-sm leading-6 text-slate-500">{description}</p></header>
}

function ChoiceCard({ selected, title, detail, onClick }: { selected: boolean; title: string; detail: string; onClick: () => void }) {
  return <button type="button" aria-pressed={selected} onClick={onClick} className={`flex min-h-16 items-center justify-between rounded-lg border px-4 py-3 text-start focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700 ${selected ? 'border-teal-600 bg-teal-50' : 'border-slate-200 hover:border-slate-300'}`}><span><span className="block text-sm font-bold text-slate-800">{title}</span><span className="mt-1 block text-xs text-slate-500">{detail}</span></span><span aria-hidden="true" className={`size-4 rounded-full border-2 ${selected ? 'border-teal-700 bg-teal-600 ring-2 ring-teal-100' : 'border-slate-300'}`} /></button>
}

function PreferenceSwitch({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <div className="flex min-h-14 items-center justify-between gap-4 py-2"><span className="text-sm font-medium text-slate-700">{label}</span><button type="button" role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)} className={`relative h-6 w-11 shrink-0 rounded-full transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700 ${checked ? 'bg-teal-700' : 'bg-slate-300'}`}><span className={`absolute top-1 size-4 rounded-full bg-white shadow-sm transition-transform ${checked ? 'translate-x-1' : 'translate-x-6'}`} /></button></div>
}

function AccountField({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-xs font-bold text-slate-500">{label}</dt><dd className="mt-1 truncate rounded-lg bg-slate-50 px-3 py-2.5 text-sm text-slate-800" dir="auto">{value}</dd></div>
}
