import './AssistantRobotIcon.css'

interface Props {
  className?: string
  /** True while the assistant prepares an answer: the light pulses and the eyes look around. */
  thinking?: boolean
}

/** The assistant's filled robot. It is white: on a light background, put it inside a rounded #117D64 tile. */
export default function AssistantRobotIcon({ className = '', thinking = false }: Props) {
  return (
    <svg viewBox="0 0 48 48" fill="none" aria-hidden="true" className={`assistant-robot ${thinking ? 'is-thinking' : ''} ${className}`}>
      <g className="robot-body">
        <path d="M24 11V6.5" stroke="#fff" strokeWidth="2.6" />
        <circle className="robot-light" cx="24" cy="5.5" r="3" fill="#CF6F80" stroke="#fff" strokeWidth="1.4" />
        <rect x="2.5" y="20" width="6" height="11" rx="3" fill="#fff" />
        <rect x="39.5" y="20" width="6" height="11" rx="3" fill="#fff" />
        <rect x="7" y="11" width="34" height="29" rx="11" fill="#fff" />
        <rect x="11.5" y="18" width="25" height="14.5" rx="7.2" fill="#173B50" />
        <path className="robot-eyes" d="M16.5 26.3c.8-2.4 3.7-2.4 4.5 0M27 26.3c.8-2.4 3.7-2.4 4.5 0" stroke="#5EE0C0" strokeWidth="2.2" strokeLinecap="round" />
        <path d="M24 34.2v4M22 36.2h4" stroke="#117D64" strokeWidth="1.7" strokeLinecap="round" />
      </g>
    </svg>
  )
}
