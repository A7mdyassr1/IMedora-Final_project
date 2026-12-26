import imedoraLogo from '../../assets/imedora-logo-png.png'

type LoadingStateProps = {
  /** Read by screen readers; the placeholder itself is decorative. */
  label: string
  /** `rows`: a table or list. `cards`: a grid of cards. `page`: a whole page. */
  variant?: 'rows' | 'cards' | 'page'
  count?: number
  className?: string
}

const items = (count: number) => Array.from({ length: count }, (_, index) => index)

function Rows({ count }: { count: number }) {
  return (
    <div className="divide-y divide-slate-100 px-5">
      {items(count).map((index) => (
        <div key={index} className="flex items-center gap-3 py-4">
          <span className="skeleton h-9 w-9 shrink-0" />
          <span className="flex min-w-0 flex-1 flex-col gap-2">
            <span className={`skeleton h-3 ${index % 2 ? 'w-2/5' : 'w-3/5'}`} />
            <span className="skeleton h-2.5 w-1/4" />
          </span>
          <span className="skeleton h-5 w-16 shrink-0" />
        </div>
      ))}
    </div>
  )
}

function Cards({ count }: { count: number }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {items(count).map((index) => (
        <div key={index} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="skeleton h-24 w-full" />
          <div className="skeleton h-3 w-3/5" />
          <div className="skeleton h-2.5 w-2/5" />
        </div>
      ))}
    </div>
  )
}

function LoadingState({ label, variant = 'rows', count = variant === 'rows' ? 4 : 3, className = '' }: LoadingStateProps) {
  return (
    <div role="status" aria-live="polite" className={`loading-state ${className}`}>
      <span className="sr-only">{label}</span>
      <div aria-hidden="true">
        {variant === 'rows' && <Rows count={count} />}
        {variant === 'cards' && <Cards count={count} />}
        {variant === 'page' && (
          <div className="space-y-6">
            <div className="space-y-3 border-b border-slate-200 pb-5">
              <div className="skeleton h-2.5 w-40" />
              <div className="skeleton h-7 w-64 max-w-full" />
              <div className="skeleton h-3 w-96 max-w-full" />
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white"><Rows count={5} /></div>
          </div>
        )}
      </div>
    </div>
  )
}

/** Full screen, while the saved session is checked. */
export function AppLoader({ label }: { label: string }) {
  return (
    <div role="status" className="app-loader flex min-h-dvh flex-col items-center justify-center gap-4 text-sm font-semibold text-slate-500">
      <img src={imedoraLogo} alt="" className="h-16 w-16 object-contain" />
      {label}
    </div>
  )
}

export default LoadingState
