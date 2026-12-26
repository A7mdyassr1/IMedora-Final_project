/**
 * One rule for every figure and default list: records of archived devices are left out, as in the backend's own summaries.
 * They stay readable behind the "Include archived devices" switches and on the device's page.
 */
interface OnDevice { device: { is_archived: boolean } }

export const onLiveDevices = <T extends OnDevice>(records: readonly T[]): T[] => records.filter((record) => !record.device.is_archived)

/** The first `count` records of a sorted list that belong to devices in use. Reads further pages only when it must. */
export async function firstOnLiveDevices<T extends OnDevice>(
  fetchPage: (page: number, pageSize: number) => Promise<{ items: T[]; total: number }>, count: number, pageSize = 25,
): Promise<T[]> {
  const found: T[] = []
  for (let page = 1; ; page += 1) {
    const { items, total } = await fetchPage(page, pageSize)
    found.push(...onLiveDevices(items))
    if (found.length >= count || items.length === 0 || page * pageSize >= total) return found.slice(0, count)
  }
}
