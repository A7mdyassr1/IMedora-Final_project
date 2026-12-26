import { apiBlob } from '../services/apiClient'

export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Saves a private file (it needs the sign-in token) under its name. */
export async function downloadFile(path: string, name: string): Promise<void> {
  saveBlob(await apiBlob(path), name)
}
