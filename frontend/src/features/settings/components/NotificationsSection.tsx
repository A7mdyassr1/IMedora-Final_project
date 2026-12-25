import { useState } from 'react'

import { useLanguage } from '../../../locales/languageStore'
import type { NotificationPreferenceKey } from '../context/preferencesStore'
import { usePreferences } from '../context/usePreferences'
import SettingsSection, { type Feedback } from './SettingsSection'

const options: { key: NotificationPreferenceKey; ar: string; en: string; arHint: string; enHint: string }[] = [
  { key: 'ticketAssignments', ar: 'طلبات الصيانة', en: 'Maintenance tickets', arHint: 'الطلبات الجديدة والإسناد وتغيّر الحالة', enHint: 'New tickets, assignments and status changes' },
  { key: 'maintenanceReminders', ar: 'مواعيد الصيانة القادمة', en: 'Upcoming maintenance', arHint: 'صيانة دورية قرب موعدها', enHint: 'Scheduled maintenance that is due soon' },
  { key: 'overdueMaintenance', ar: 'الصيانة المتأخرة', en: 'Overdue maintenance', arHint: 'صيانة فات موعدها', enHint: 'Maintenance past its due date' },
  { key: 'qaReminders', ar: 'ضمان الجودة', en: 'Quality assurance', arHint: 'مواعيد الفحص والمعايرة', enHint: 'Inspections and calibrations that are due' },
  { key: 'riskAlerts', ar: 'المخاطر', en: 'Risk', arHint: 'تغيّر مستوى خطورة جهاز', enHint: 'A device changes its risk level' },
  { key: 'systemNotifications', ar: 'إشعارات أخرى', en: 'Other notifications', arHint: 'العقود وحالة الأجهزة وطلبات كلمة المرور', enHint: 'Contracts, device status and password requests' },
]

export default function NotificationsSection({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { text } = useLanguage()
  const { notifications, saveNotifications } = usePreferences()
  const [draft, setDraft] = useState(notifications)
  const [feedback, setFeedback] = useState<Feedback>(null)
  const differs = (value: typeof draft) => options.some(({ key }) => value[key] !== notifications[key])

  function toggle(key: NotificationPreferenceKey) {
    const next = { ...draft, [key]: !draft[key] }
    setDraft(next); setFeedback(null); onDirty(differs(next))
  }
  return (
    <SettingsSection title={text('الإشعارات', 'Notifications')} dirty={differs(draft)} busy={false} feedback={feedback}
      onSave={() => { saveNotifications(draft); onDirty(false); setFeedback({ tone: 'success', text: text('تم حفظ اختياراتك على هذا الجهاز.', 'Your choices were saved on this device.') }) }}
      description={text('اختر الإشعارات التي تظهر لك في هذا المتصفح. لا يُحذف أي إشعار من حسابك.', 'Choose which notifications this browser shows. Nothing is deleted from your account.')}>
      <ul className="divide-y divide-slate-100">
        {options.map(({ key, ar, en, arHint, enHint }) => (
          <li key={key} className="flex min-h-16 items-center justify-between gap-4 py-3">
            <span className="min-w-0"><span id={`pref-${key}`} className="block text-sm font-semibold text-slate-800">{text(ar, en)}</span><span className="mt-0.5 block text-xs leading-5 text-slate-500">{text(arHint, enHint)}</span></span>
            <button type="button" role="switch" aria-checked={draft[key]} aria-labelledby={`pref-${key}`} onClick={() => toggle(key)}
              className={`flex h-6 w-11 shrink-0 items-center rounded-full p-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700 ${draft[key] ? 'justify-end bg-teal-700' : 'justify-start bg-slate-400'}`}><span className="size-4 rounded-full bg-white shadow-sm" /></button>
          </li>
        ))}
      </ul>
    </SettingsSection>
  )
}
