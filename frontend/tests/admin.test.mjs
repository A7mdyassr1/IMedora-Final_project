import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { startLoader } from './load.mjs'

const src = fileURLToPath(new URL('../src/', import.meta.url))
let loader, apiErrorText, ApiError
before(async () => {
  loader = await startLoader()
  apiErrorText = (await loader.load('/src/locales/apiErrors.ts')).apiErrorText
  ApiError = (await loader.load('/src/services/apiClient.ts')).ApiError
})
after(() => loader.close())

test('an administrator sets a new password through the existing route', async () => {
  const { usersService } = await loader.load('/src/features/users/services/usersService.ts')
  const calls = []
  const real = globalThis.fetch
  globalThis.fetch = async (url, init) => { calls.push([String(url), init.method, JSON.parse(init.body)]); return new Response(null, { status: 204 }) }
  try { await usersService.resetPassword('a/b', 'a-new-password') } finally { globalThis.fetch = real }
  assert.equal(calls.length, 1)
  assert.match(calls[0][0], /\/users\/a%2Fb\/reset-password$/)
  assert.deepEqual(calls[0].slice(1), ['POST', { new_password: 'a-new-password' }])
})

test('a refused ticket change says why, instead of blaming permissions', () => {
  const missing = new ApiError('Add a maintenance record for this ticket before resolving it.', 409, 'maintenance_record_required')
  assert.match(apiErrorText(missing, 'ar'), /سجل صيانة/)
  assert.match(apiErrorText(missing, 'en'), /maintenance record/)
  assert.match(apiErrorText(new ApiError('This status change is not allowed.', 409, 'invalid_status_transition'), 'ar'), /حالة البلاغ/)
  assert.match(apiErrorText(new ApiError('A user with this email already exists.', 409, 'conflict'), 'ar'), /البريد/)
})

test('there is one route guard', () => {
  const files = readdirSync(src, { recursive: true }).filter((name) => name.endsWith('.tsx'))
  const guards = files.filter((name) => /function ProtectedRoute/.test(readFileSync(src + name, 'utf8')))
  assert.equal(guards.length, 1)
})
