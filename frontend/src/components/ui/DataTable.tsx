import type { ReactNode } from 'react'

export interface Column<T> {
  key: string
  label: string
  render: (row: T) => ReactNode
  /** Numbers and actions line up at the end. */
  end?: boolean
  /** Shown as the heading of the card on a phone. */
  heading?: boolean
}

/** A table on wide screens, cards on a phone. */
export default function DataTable<T>({ label, columns, rows, rowKey, footer }: {
  label: string; columns: Column<T>[]; rows: T[]; rowKey: (row: T) => string; footer?: ReactNode
}) {
  const heading = columns.find((column) => column.heading) ?? columns[0]
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table aria-label={label} className="w-full text-sm">
          <thead className="bg-[#e8f8f6] text-xs text-[#173b50]"><tr>{columns.map((c) => <th key={c.key} scope="col" className={`whitespace-nowrap px-4 py-3 font-semibold ${c.end ? 'text-end' : 'text-start'}`}>{c.label}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((row) => <tr key={rowKey(row)} className="hover:bg-slate-50/70">{columns.map((c) => <td key={c.key} className={`px-4 py-3 align-middle text-slate-700 ${c.end ? 'text-end' : 'text-start'}`}>{c.render(row)}</td>)}</tr>)}
          </tbody>
          {footer && <tfoot className="border-t-2 border-slate-200 bg-slate-50 font-bold text-[#173b50]">{footer}</tfoot>}
        </table>
      </div>
      <ul aria-label={label} className="divide-y divide-slate-100 md:hidden">
        {rows.map((row) => (
          <li key={rowKey(row)} className="p-4">
            <div className="mb-3 text-sm font-bold text-[#173b50]">{heading.render(row)}</div>
            <dl className="grid gap-2">
              {columns.filter((c) => c !== heading).map((c) => <div key={c.key} className="flex items-center justify-between gap-4 text-sm"><dt className="shrink-0 text-xs text-slate-500">{c.label}</dt><dd className="min-w-0 break-words text-end text-slate-700">{c.render(row)}</dd></div>)}
            </dl>
          </li>
        ))}
      </ul>
    </>
  )
}
