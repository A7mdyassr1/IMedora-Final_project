import { qrPath } from '../../../utils/qrPath'

/** Always black on white, also in the dark theme: a scanner needs the contrast. */
export default function QrImage({ value, label }: { value: string; label: string }) {
  const { path, size } = qrPath(value)
  return (
    <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label} shapeRendering="crispEdges" className="h-44 w-44 rounded-lg">
      <rect width={size} height={size} fill="#ffffff" />
      <path d={path} fill="#000000" />
    </svg>
  )
}
