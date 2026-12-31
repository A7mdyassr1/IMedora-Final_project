/** Which sidebar groups are open, remembered on this device. */
const STORAGE_KEY = 'imedora.sidebar.groups.v1'

export function readOpenGroups(): Record<string, boolean> {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}')
    return value && typeof value === 'object' ? value as Record<string, boolean> : {}
  } catch {
    return {}
  }
}

export function saveOpenGroup(id: string, open: boolean) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readOpenGroups(), [id]: open }))
  } catch { /* storage is unavailable: the group still opens and closes */ }
}

/** Is `pathname` this item's page (or, unless `end`, a page below it)? */
export function isInside(pathname: string, item: { path: string; end?: boolean }): boolean {
  return pathname === item.path || (!item.end && pathname.startsWith(`${item.path}/`))
}
