import { endSession, getAccessToken } from './session'

export interface ApiErrorDetail {
  field?: string
  message?: string
}

/** Any failed call. `status` 0 = the server could not be reached. `code` is the backend's stable error code. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: ApiErrorDetail[]

  constructor(message: string, status: number, code = 'unknown', details: ApiErrorDetail[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

const env = (import.meta as ImportMeta & { env?: { VITE_API_BASE_URL?: string } }).env
const API_ROOT = `${(env?.VITE_API_BASE_URL ?? '').replace(/\/$/, '')}/api/v1`

export type QueryValue = string | number | boolean | null | undefined | readonly string[]

export function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) value.forEach((item) => search.append(key, item))
    else search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

/** Backend errors are `{"error": {"code", "message", "details"}}`. */
async function toApiError(response: Response): Promise<ApiError> {
  const payload: unknown = await response.json().catch(() => null)
  const error = payload && typeof payload === 'object' && 'error' in payload
    ? (payload as { error?: { code?: string; message?: string; details?: ApiErrorDetail[] } }).error
    : undefined
  if (!error) return new ApiError(`Request failed (${response.status}).`, response.status, 'unexpected_response')
  const details = Array.isArray(error.details) ? error.details : []
  const reasons = details.flatMap((item) => item?.message
    ? [item.field ? `${item.field.replace(/^(body|query|path)\./, '')}: ${item.message}` : item.message]
    : [])
  const message = [error.message ?? `Request failed (${response.status}).`, ...reasons].join(' ')
  return new ApiError(message, response.status, error.code, details)
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  // The browser sets the multipart boundary itself.
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const token = getAccessToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_ROOT}${path}`, { ...init, headers })
  } catch {
    throw new ApiError('The server could not be reached.', 0, 'network_error')
  }
  if (!response.ok) {
    if (response.status === 401 && token) endSession(token)
    throw await toApiError(response)
  }
  return response
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await send(path, init)
  if (response.status === 204) return undefined as T
  if (!(response.headers.get('content-type') ?? '').includes('application/json')) {
    throw new ApiError('The server returned an unexpected response.', response.status, 'unexpected_response')
  }
  return await response.json() as T
}

export const apiGet = <T>(path: string, params: Record<string, QueryValue> = {}) =>
  apiRequest<T>(`${path}${buildQuery(params)}`)

export const apiSend = <T>(method: 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body?: unknown) =>
  apiRequest<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) })

export function apiUpload<T>(path: string, file: File, fields: Record<string, string> = {}, method: 'POST' | 'PUT' = 'POST'): Promise<T> {
  const form = new FormData()
  form.append('file', file, file.name)
  for (const [name, value] of Object.entries(fields)) form.append(name, value)
  return apiRequest<T>(path, { method, body: form })
}

/** Private files need the Authorization header, so they are fetched and shown as object URLs. */
export async function apiBlob(path: string): Promise<Blob> {
  return (await send(path, { headers: { Accept: '*/*' } })).blob()
}

/** A file made on request (a report). It is named after its number. */
export async function apiFile(path: string, body: unknown): Promise<File> {
  const response = await send(path, { method: 'POST', body: JSON.stringify(body), headers: { Accept: '*/*' } })
  const blob = await response.blob()
  const name = `${response.headers.get('X-Report-Number') ?? 'report'}.${blob.type.includes('pdf') ? 'pdf' : 'xlsx'}`
  return new File([blob], name, { type: blob.type })
}

export const MAX_PAGE_SIZE = 100

/** Every item of a paginated list. */
export async function fetchAllPages<T>(
  fetchPage: (page: number, pageSize: number) => Promise<{ items: T[]; total: number }>,
): Promise<T[]> {
  const first = await fetchPage(1, MAX_PAGE_SIZE)
  const rest: T[][] = []
  for (let page = 2; page <= Math.ceil(first.total / MAX_PAGE_SIZE); page += 1) {
    rest.push((await fetchPage(page, MAX_PAGE_SIZE)).items)
  }
  return [first.items, ...rest].flat()
}

export const apiGetAll = <T>(path: string, params: Record<string, QueryValue> = {}) =>
  fetchAllPages<T>((page, page_size) => apiGet(path, { ...params, page, page_size }))

/** Runs `task` for every item, at most `limit` at a time. */
export async function mapLimited<T, R>(items: readonly T[], limit: number, task: (item: T) => Promise<R>): Promise<R[]> {
  const results = new Array<R>(items.length)
  let next = 0
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length) {
      const index = next
      next += 1
      results[index] = await task(items[index])
    }
  }))
  return results
}
