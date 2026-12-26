
import type { LucideIcon } from 'lucide-react'

type StatCardProps = {
  title: string
  value: number
  icon: LucideIcon
  description: string
  iconColor: string
  iconBackground: string
}

function StatCard({
  title,
  value,
  icon: Icon,
  description,
  iconColor,
  iconBackground,
}: StatCardProps) {
  return (
    <div className="rounded-2xl border border-[#79a5b1]/20 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-500">
            {title}
          </p>

          <h2 className="mt-3 text-3xl font-extrabold text-[#173b50]">
            {value}
          </h2>
        </div>

        <div className={`flex h-12 w-12 items-center justify-center rounded-xl ${iconBackground} ${iconColor}`}>
          <Icon size={24} />
        </div>
      </div>

      <p className="mt-4 text-xs text-slate-500">
        {description}
      </p>
    </div>
  )
}

export default StatCard
