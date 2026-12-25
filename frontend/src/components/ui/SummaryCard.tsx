import type { ComponentType } from 'react'
import type { LucideProps } from 'lucide-react'

const tones = { teal: 'bg-teal-50 text-teal-700', amber: 'bg-amber-50 text-amber-800', rose: 'bg-rose-50 text-rose-700', slate: 'bg-slate-100 text-slate-600', sky: 'bg-sky-50 text-sky-800' }

/** One figure. With onClick it is a filter button. */
export default function SummaryCard({ label, value, hint, icon: Icon, tone, active, onClick, small = false, className = '' }: {
  label: string; value: string; hint?: string; icon: ComponentType<LucideProps>; tone: keyof typeof tones; active?: boolean; onClick?: () => void; small?: boolean; className?: string
}) {
  const look = `flex min-w-0 items-center gap-3 rounded-xl border bg-white p-4 text-start shadow-sm ${active ? 'border-teal-600 ring-1 ring-teal-600' : 'border-slate-200'} ${className}`
  const body = <>
    <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-lg ${tones[tone]}`}><Icon size={20} aria-hidden="true" /></span>
    <span className="min-w-0"><span className="block text-xs font-semibold text-slate-500">{label}</span><span className={`mt-0.5 block break-words font-extrabold text-[#173b50] ${small ? 'text-base' : 'text-2xl'}`}>{value}</span>{hint && <span className="mt-0.5 block text-xs text-slate-500">{hint}</span>}</span>
  </>
  return onClick ? <button type="button" aria-pressed={active} onClick={onClick} className={`${look} hover:border-teal-300 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700`}>{body}</button> : <div className={look}>{body}</div>
}
