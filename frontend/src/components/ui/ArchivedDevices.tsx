import { useLanguage } from '../../locales/languageStore'

/** Marks a record of an archived device in a list. */
export function ArchivedBadge() {
  const { text } = useLanguage()
  return <span className="mt-1 inline-block whitespace-nowrap rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold text-slate-600">{text('جهاز مؤرشف', 'Archived device')}</span>
}

export function IncludeArchivedSwitch({ checked, onChange, note }: { checked: boolean; onChange: (checked: boolean) => void; note?: string }) {
  const { text } = useLanguage()
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
      <label className="inline-flex min-h-9 items-center gap-2 font-semibold">
        <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} className="h-4 w-4 accent-teal-700" />
        {text('تضمين الأجهزة المؤرشفة', 'Include archived devices')}
      </label>
      {note && <span>{note}</span>}
    </div>
  )
}
