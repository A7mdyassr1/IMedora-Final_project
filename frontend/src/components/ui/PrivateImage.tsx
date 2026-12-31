import { useEffect, useState, type ReactNode } from 'react'

import { apiBlob } from '../../services/apiClient'

/** A picture that needs the sign-in token. `version` changes with the picture; null = there is none. */
export default function PrivateImage({ path, version, alt, className, fallback }: {
  path: string; version: string | null | undefined; alt: string; className?: string; fallback: ReactNode
}) {
  const key = version ? `${path}#${version}` : null
  const [loaded, setLoaded] = useState<{ key: string; url: string | null } | null>(null)
  useEffect(() => {
    if (!key) return
    let url: string | null = null
    let active = true
    apiBlob(path)
      .then((blob) => { if (active) { url = URL.createObjectURL(blob); setLoaded({ key, url }) } })
      .catch(() => { if (active) setLoaded({ key, url: null }) })
    return () => { active = false; if (url) URL.revokeObjectURL(url) }
  }, [path, key])
  if (!key || loaded?.key !== key || !loaded.url) return <>{fallback}</>
  return <img src={loaded.url} alt={alt} className={className} />
}
