import type { DeviceListParams, DevicePage, DeviceResponse, DeviceService } from '../types/device.types'
import { apiGet, apiSend } from './apiClient'
import { emitDomainEvent } from './domainEvents'

function toQuery(params: DeviceListParams) {
  const { is_admin: _isAdmin, include_archived, ...query } = params // the role comes from the token
  return { ...query, include_archived: include_archived || undefined }
}

export const deviceService: DeviceService = {
  listDevices: (params = {}) => apiGet<DevicePage>('/devices', toQuery(params)),
  getDeviceById: (deviceId) => apiGet<DeviceResponse>(`/devices/${encodeURIComponent(deviceId)}`),
  getDeviceByQr: (qr) => apiGet<DeviceResponse>(`/devices/qr/${encodeURIComponent(qr)}`),
  async createDevice(input) {
    const device = await apiSend<DeviceResponse>('POST', '/devices', input)
    emitDomainEvent('devices', 'notifications')
    return device
  },
  async updateDevice(deviceId, input) {
    const device = await apiSend<DeviceResponse>('PATCH', `/devices/${encodeURIComponent(deviceId)}`, input)
    emitDomainEvent('devices', 'notifications')
    return device
  },
  async archiveDevice(deviceId) {
    const device = await apiSend<DeviceResponse>('DELETE', `/devices/${encodeURIComponent(deviceId)}`)
    emitDomainEvent('devices', 'maintenance', 'notifications')
    return device
  },
}
