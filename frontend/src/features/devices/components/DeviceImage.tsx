import { useState } from 'react'
import { Activity } from 'lucide-react'

const modelImages: Record<string, string> = {
  'Mobilett Elara Max': '/device-images/mobile-xray.svg',
  'IntelliVue MX450': '/device-images/patient-monitor.svg',
  'MAC 2000': '/device-images/ecg.svg',
  'Atlan A350': '/device-images/anesthesia.svg',
  HS66: '/device-images/sterilizer.svg',
}

function getDeviceImage(modelName: string) {
  return modelImages[modelName]
}

export default function DeviceImage({ modelName, alt, className = '' }: { modelName: string; alt: string; className?: string }) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const src = getDeviceImage(modelName)

  return src && failedSrc !== src
    ? <img src={src} alt={alt} loading="lazy" onError={() => setFailedSrc(src)} className={className} />
    : <div role="img" aria-label={alt} className={`flex items-center justify-center bg-teal-50 text-teal-700 ${className}`}><Activity size={48} strokeWidth={1.4} /></div>
}
