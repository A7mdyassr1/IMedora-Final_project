import { useEffect, useId, useRef, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, X } from 'lucide-react'

import { useLanguage } from '../../locales/languageStore'
import { getLanguageDirection } from '../../locales/direction.utils'
import { dangerButton, primaryButton, secondaryButton } from './form-styles'

export function Field({ label, hint, error, required, className = '', children }: {
  label: string; hint?: string; error?: string; required?: boolean; className?: string; children: ReactNode
}) {
  return (
    <label className={`block min-w-0 text-sm font-semibold text-slate-700 ${className}`}>
      {label}{required && <span aria-hidden="true" className="text-rose-700"> *</span>}
      {children}
      {hint && !error && <span className="mt-1 block text-xs font-normal leading-5 text-slate-500">{hint}</span>}
      {error && <span role="alert" className="mt-1 block text-xs font-semibold text-rose-700">{error}</span>}
    </label>
  )
}

export function Notice({ tone, children, action }: { tone: 'success' | 'error' | 'warning' | 'info'; children: ReactNode; action?: ReactNode }) {
  const look = {
    success: 'border-emerald-200 bg-emerald-50 text-emerald-800', error: 'border-rose-200 bg-rose-50 text-rose-800',
    warning: 'border-amber-200 bg-amber-50 text-amber-900', info: 'border-sky-200 bg-sky-50 text-sky-900',
  }[tone]
  const Icon = tone === 'success' ? CheckCircle2 : AlertTriangle
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border px-4 py-3 text-sm leading-6 ${look}`}>
      <div className="flex min-w-0 flex-1 items-start gap-2"><Icon size={18} aria-hidden="true" className="mt-0.5 shrink-0" /><div className="min-w-0">{children}</div></div>
      {action}
    </div>
  )
}

const FOCUSABLE = 'a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled)'

/** A modal window: keeps the focus inside, closes with Escape, gives the focus back. */
export function Dialog({ title, description, onClose, busy = false, wide = false, size, children }: {
  title: string; description?: string; onClose: () => void; busy?: boolean; wide?: boolean; size?: 'full'; children: ReactNode
}) {
  const { language, text } = useLanguage()
  const id = useId()
  const panel = useRef<HTMLElement>(null)
  const close = useRef(onClose)
  const locked = useRef(busy)
  useEffect(() => { close.current = onClose; locked.current = busy })

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    const body = panel.current?.querySelector<HTMLElement>('[data-dialog-body]')
    ;(body?.querySelector<HTMLElement>(FOCUSABLE) ?? panel.current)?.focus()
    function onKey(event: KeyboardEvent) {
      // Only the window on top reacts.
      if ([...document.querySelectorAll('[role="dialog"][aria-modal="true"]')].at(-1) !== panel.current) return
      if (event.key === 'Escape' && !locked.current) { event.stopPropagation(); close.current() }
      if (event.key !== 'Tab' || !panel.current) return
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((item) => item.offsetParent !== null)
      const edge = event.shiftKey ? items[0] : items.at(-1)
      if (document.activeElement === edge || !panel.current.contains(document.activeElement)) {
        event.preventDefault()
        ;(event.shiftKey ? items.at(-1) : items[0])?.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => { document.removeEventListener('keydown', onKey, true); before?.focus?.() }
  }, [])

  return (
    <div className="fixed inset-0 z-[150] flex items-center justify-center bg-slate-950/40 p-3 sm:p-5">
      <section ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} dir={getLanguageDirection(language)}
        className={`max-h-[92dvh] w-full ${size === 'full' ? 'max-w-6xl' : wide ? 'max-w-3xl' : 'max-w-xl'} overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-xl outline-none sm:p-6`}>
        <header className="mb-5 flex items-start justify-between gap-4">
          <div className="min-w-0"><h2 id={`${id}-title`} className="text-lg font-extrabold text-[#173b50]">{title}</h2>{description && <p className="mt-1 text-sm leading-6 text-slate-500">{description}</p>}</div>
          <button type="button" onClick={onClose} disabled={busy} aria-label={text('إغلاق', 'Close')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={18} /></button>
        </header>
        <div data-dialog-body>{children}</div>
      </section>
    </div>
  )
}

export function DialogActions({ submitLabel, busy, disabled, danger, onCancel, onSubmit }: {
  submitLabel: string; busy?: boolean; disabled?: boolean; danger?: boolean; onCancel: () => void; onSubmit?: () => void
}) {
  const { text } = useLanguage()
  return (
    <div className="flex flex-wrap justify-end gap-2 pt-4">
      <button type="button" className={secondaryButton} disabled={busy} onClick={onCancel}>{text('إلغاء', 'Cancel')}</button>
      <button type={onSubmit ? 'button' : 'submit'} className={danger ? dangerButton : primaryButton} disabled={busy || disabled} onClick={onSubmit}>{busy ? text('جارٍ الحفظ...', 'Saving...') : submitLabel}</button>
    </div>
  )
}

export function Pager({ page, pageSize, total, onChange }: { page: number; pageSize: number; total: number; onChange: (page: number) => void }) {
  const { text } = useLanguage()
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500">
      <span>{text('النتائج', 'Results')}: {total}</span>
      <div className="flex items-center gap-2">
        <button type="button" className={secondaryButton} disabled={page <= 1} onClick={() => onChange(page - 1)}>{text('السابق', 'Previous')}</button>
        <span dir="ltr">{page} / {pages}</span>
        <button type="button" className={secondaryButton} disabled={page >= pages} onClick={() => onChange(page + 1)}>{text('التالي', 'Next')}</button>
      </div>
    </div>
  )
}

export function Card({ title, icon, actions, children, className = '' }: { title?: string; icon?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {(title || actions) && <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
        {title && <h2 className="flex items-center gap-2 text-base font-extrabold text-[#173b50]">{icon}{title}</h2>}{actions}
      </header>}
      {children}
    </section>
  )
}

export function EmptyState({ icon, title, hint, action }: { icon?: ReactNode; title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-5 py-12 text-center">
      {icon && <span className="mb-3 grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-slate-500">{icon}</span>}
      <p className="text-sm font-bold text-slate-700">{title}</p>{hint && <p className="mt-1 max-w-md text-sm leading-6 text-slate-500">{hint}</p>}{action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function Facts({ items, columns = 3 }: { items: (readonly [string, ReactNode] | false)[]; columns?: 2 | 3 }) {
  return (
    <dl className={`grid gap-x-6 gap-y-5 p-5 sm:grid-cols-2 ${columns === 3 ? 'xl:grid-cols-3' : ''}`}>
      {items.map((item) => item && <div key={item[0]} className="min-w-0"><dt className="text-xs font-bold text-slate-500">{item[0]}</dt><dd className="mt-1 whitespace-pre-wrap break-words text-sm font-semibold leading-6 text-slate-800">{item[1] ?? '—'}</dd></div>)}
    </dl>
  )
}

export function Tabs<T extends string>({ label, tabs, value, onChange }: { label: string; tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (id: T) => void }) {
  const { language } = useLanguage()
  const strip = useRef<HTMLDivElement>(null)
  useEffect(() => {  // narrow screens: bring the chosen tab into view, without moving the page
    const box = strip.current, tab = box?.querySelector<HTMLElement>('[aria-selected="true"]')
    if (box && tab) box.scrollLeft += tab.getBoundingClientRect().left - box.getBoundingClientRect().left - (box.clientWidth - tab.offsetWidth) / 2
  }, [value])
  function onKey(event: React.KeyboardEvent) {
    const step = { ArrowRight: language === 'ar' ? -1 : 1, ArrowLeft: language === 'ar' ? 1 : -1 }[event.key]
    if (!step) return
    event.preventDefault()
    const next = tabs[(tabs.findIndex((tab) => tab.id === value) + step + tabs.length) % tabs.length]
    onChange(next.id)
    event.currentTarget.querySelector<HTMLElement>(`[data-tab="${next.id}"]`)?.focus()
  }
  return (
    <div ref={strip} role="tablist" aria-label={label} onKeyDown={onKey} className="flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((tab) => <button key={tab.id} type="button" role="tab" data-tab={tab.id} aria-selected={tab.id === value} tabIndex={tab.id === value ? 0 : -1} onClick={() => onChange(tab.id)}
        className={`min-h-11 shrink-0 border-b-2 px-4 text-sm font-bold ${tab.id === value ? 'border-teal-700 text-teal-800' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>{tab.label}{tab.count !== undefined && <span className="ms-1.5 text-xs font-semibold text-slate-500">({tab.count})</span>}</button>)}
    </div>
  )
}
