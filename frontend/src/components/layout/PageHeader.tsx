import type { ReactNode } from 'react'
import { useLanguage } from '../../locales/languageStore'

interface PageHeaderProps {
  section: string
  current: string
  title: string
  description: string
  actions?: ReactNode
}

function PageHeader({
  section,
  current,
  title,
  description,
  actions,
}: PageHeaderProps) {
  const { t } = useLanguage()
  return (
    <header className="flex flex-col gap-4 border-b border-slate-200 pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <nav
          aria-label={t('breadcrumbNavigation')}
          className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-400"
        >
          <span>{section}</span>
          <span aria-hidden="true">/</span>
          <span aria-current="page" className="font-semibold text-teal-700">
            {current}
          </span>
        </nav>

        <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-[1.75rem]">
          {title}
        </h1>
        <p className="mt-1.5 max-w-3xl text-sm leading-6 text-slate-500">
          {description}
        </p>
      </div>

      {actions && <div className="flex shrink-0 items-center">{actions}</div>}
    </header>
  )
}

export default PageHeader
