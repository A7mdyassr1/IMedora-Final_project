import type { LucideProps } from 'lucide-react'

/** The assistant's robot as a line icon, with the size and stroke of the Lucide icons beside it in the sidebar. */
export default function AssistantRobotLineIcon({ size = 24, strokeWidth = 2, className }: LucideProps) {
  return (
    <svg
      viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={strokeWidth}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className}
    >
      <path d="M12 6.5V3.2" />
      <circle cx="12" cy="2.6" r=".7" />
      <rect x="4.5" y="6.5" width="15" height="13.5" rx="4.5" />
      <path d="M2 12v3M22 12v3M9.2 11.4v1.2M14.8 11.4v1.2M9.6 15.7c1.4 1.1 3.4 1.1 4.8 0" />
    </svg>
  )
}
