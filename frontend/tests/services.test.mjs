import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import { startLoader } from './load.mjs'

let loader, api, session, calls, respond
const services = {}
const caller = { user_id: 'u1', full_name: 'Test User', organization_id: 'o1', hospital_id: 'h1', department_id: null, role: 'admin' }
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
const page = (items, total = items.length) => ({ items, total, page: 1, page_size: 100 })

before(async () => {
  loader = await startLoader()
  api = await loader.load('/src/services/apiClient.ts')
  session = await loader.load('/src/services/session.ts')
  for (const name of ['device', 'ticket', 'inventory', 'notification', 'attachment', 'dashboard', 'analytics']) {
    Object.assign(services, await loader.load(`/src/services/${name}.service.ts`))
  }
  Object.assign(services, await loader.load('/src/features/ai-assistant/services/aiAssistant.service.ts'))
})
after(() => loader.close())
beforeEach(() => {
  session.clearSession()
  calls = []
  respond = () => json({})
  globalThis.fetch = async (url, init = {}) => {
    const call = { url: String(url), method: init.method ?? 'GET', headers: new Headers(init.headers), body: init.body }
    calls.push(call)
    return respond(call)
  }
})

test('requests carry the token and repeat list filters', async () => {
  session.saveAccessToken('token-1')
  await services.ticketService.listTickets({ status: ['open', 'assigned'], page: 1, q: '' }, caller)
  assert.equal(calls[0].url, '/api/v1/tickets?status=open&status=assigned&page=1')
  assert.equal(calls[0].headers.get('authorization'), 'Bearer token-1')
})

test('backend error messages and validation details are readable', async () => {
  respond = () => json({ error: { code: 'validation_error', message: 'Request validation failed.', details: [{ field: 'body.name', message: 'Too long' }] } }, 422)
  await assert.rejects(api.apiGet('/devices'), (error) =>
    error.status === 422 && error.code === 'validation_error' && error.message === 'Request validation failed. name: Too long')
})

test('an unreachable server and a non-JSON error page are reported, not hidden', async () => {
  respond = () => { throw new TypeError('fetch failed') }
  await assert.rejects(api.apiGet('/devices'), (error) => error.status === 0)
  respond = () => new Response('<html>', { status: 500 })
  await assert.rejects(api.apiGet('/devices'), (error) => error.status === 500)
  respond = () => new Response('<html>', { status: 200, headers: { 'content-type': 'text/html' } })
  await assert.rejects(api.apiGet('/devices'), (error) => error.code === 'unexpected_response')
})

test('a rejected token ends the session and removes its data; a failed login or an old request does not', async () => {
  let ended = 0
  const stop = session.onSessionEnded(() => { ended += 1 })
  respond = () => json({ error: { code: 'unauthorized', message: 'Authentication required.' } }, 401)
  await assert.rejects(api.apiGet('/auth/me'))
  assert.equal(ended, 0, 'no token: nothing to end')

  session.saveAccessToken('old')
  respond = () => { session.saveAccessToken('new'); return json({ error: { code: 'unauthorized', message: 'x' } }, 401) }
  await assert.rejects(api.apiGet('/devices'))
  assert.equal(session.getAccessToken(), 'new')
  assert.equal(ended, 0)

  sessionStorage.setItem('imedora.session.ai-conversations.u1', '[]')
  respond = () => json({ error: { code: 'unauthorized', message: 'x' } }, 401)
  await assert.rejects(api.apiGet('/devices'))
  assert.equal(ended, 1)
  assert.equal(sessionStorage.length, 0)
  stop()
})

test('a 403 is shown to the caller and keeps the session', async () => {
  session.saveAccessToken('t')
  respond = () => json({ error: { code: 'forbidden', message: 'Not allowed.' } }, 403)
  await assert.rejects(api.apiGet('/users'), (error) => error.status === 403 && error.message === 'Not allowed.')
  assert.equal(session.getAccessToken(), 't')
})

test('all pages of a list are read', async () => {
  respond = ({ url }) => json(page([Number(new URL(url, 'http://x').searchParams.get('page'))], 250))
  assert.deepEqual(await api.apiGetAll('/devices'), [1, 2, 3])
})

test('uploads are multipart and leave the content type to the browser', async () => {
  respond = () => json({ id: 'a1' }, 201)
  await services.ticketService.uploadAttachment('t1', new File(['x'], 'a.png', { type: 'image/png' }), caller)
  assert.equal(calls[0].headers.has('content-type'), false)
  assert.equal(calls[0].body.get('file').name, 'a.png')
})

test('is_admin is never sent and archived devices are asked for only when wanted', async () => {
  respond = () => json(page([]))
  await services.deviceService.listDevices({ is_admin: true, include_archived: false, page: 1 })
  assert.equal(calls[0].url, '/api/v1/devices?page=1')
})

test('a technician can only pick themself; engineers get the staff list of the ticket hospital', async () => {
  const technician = { ...caller, role: 'technician' }
  assert.deepEqual(await services.ticketService.listAssignableStaff('t1', technician), [{ id: 'u1', name: 'Test User', role: 'technician' }])
  assert.equal(calls.length, 0)
  respond = ({ url }) => url.includes('/staff') ? json(page([{ id: 's1', full_name: 'Sam', role: 'technician', email: 'x' }])) : json({ hospital_id: 'h9' })
  assert.deepEqual(await services.ticketService.listAssignableStaff('t1', caller), [{ id: 's1', name: 'Sam', role: 'technician' }])
  assert.match(calls[1].url, /hospital_id=h9/)
})

test('stock status comes from quantity and the backend low-stock flag', async () => {
  const row = (quantity_on_hand, is_low_stock) => ({ hospital: { id: 'h1', name: 'H', code: 'H' }, part: { id: 'p' }, quantity_on_hand, reorder_threshold: 5, is_low_stock })
  respond = () => json(page([row(0, true), row(3, true), row(9, false)]))
  assert.deepEqual((await services.inventoryService.listInventory(caller)).map((item) => item.status), ['out_of_stock', 'low_stock', 'available'])
})

test('notifications map known types, link tickets and filter by category', async () => {
  const item = (id, type, ticket = null) => ({ id, type, title: id, body: null, related_ticket_id: ticket, is_read: false, read_at: null, created_at: '2026-01-01T00:00:00Z' })
  respond = () => json({ ...page([item('a', 'ticket_assigned', 't1'), item('b', 'qa_due'), item('c', 'something_new')]), unread_count: 3 })
  const all = await services.notificationService.listNotifications({ page: 1 }, caller)
  assert.deepEqual(all.items.map((entry) => [entry.category, entry.link_path]), [['ticket', '/tickets/t1'], ['quality_assurance', null], ['system', null]])
  const qa = await services.notificationService.listNotifications({ category: 'quality_assurance' }, caller)
  assert.deepEqual([qa.total, qa.unread_count], [1, 3])
})

test('a department user never asks for maintenance attachments', async () => {
  respond = () => json(page([]))
  await services.attachmentService.listAttachments({}, { ...caller, role: 'department_user', department_id: 'd1' })
  assert.equal(calls.some((call) => call.url.includes('maintenance-records')), false)
})

test('the dashboard of a department user asks only for data the role may read', async () => {
  respond = () => json(page([]))
  const data = await services.dashboardService.getDashboardData({ ...caller, role: 'department_user' })
  assert.equal(data.stats.totalDevices, 0)
  assert.equal(calls.every((call) => /\/(devices|tickets)\?/.test(call.url)), true)
})

test('the assistant sends only question and history, and keeps the check result with the answer', async () => {
  const answer = (outcome) => json({ text: `answer ${outcome}`, follow_ups: ['next?'], source_type: 'general_knowledge', data_available: true, verification: { outcome, checked: true } })
  respond = () => answer('REVIEW_REQUIRED')
  const assistant = services.aiAssistantService
  const { id } = await assistant.createConversation(caller, undefined, 'en')
  const first = await assistant.sendMessage(id, 'one', caller, 'en')
  assert.deepEqual(JSON.parse(calls[0].body), { question: 'one', structured_notice: true, history: [] })
  assert.equal(first.reply.info.outcome, 'REVIEW_REQUIRED')
  respond = () => answer('BLOCK')
  const second = await assistant.sendMessage(id, 'two', caller, 'en')
  assert.deepEqual(JSON.parse(calls[1].body).history, [{ role: 'user', text: 'one' }, { role: 'assistant', text: 'answer REVIEW_REQUIRED' }])
  assert.equal(second.reply.info.outcome, 'BLOCK')
  assert.equal((await assistant.listConversations(caller))[0].messages.length, 4)
  assert.deepEqual(await assistant.listConversations({ ...caller, user_id: 'someone-else' }), [])
})

test('an answer without a verification is kept as not verified', async () => {
  respond = () => json({ text: 'x', follow_ups: [], source_type: 'structured_data', data_available: true })
  const { reply } = await services.aiAssistantService.sendMessage('new', 'one', caller, 'en')
  assert.equal(reply.info.outcome, 'REVIEW_REQUIRED')
  assert.equal(reply.info.checked, false)
})

test('a question asked on a device page names that device, and only then', async () => {
  respond = () => json({ text: 'x', follow_ups: [], source_type: 'general_knowledge', data_available: true, verification: { outcome: 'PASS', checked: true } })
  await services.aiAssistantService.sendMessage('new', 'one', caller, 'en', 'device-1')
  await services.aiAssistantService.sendMessage('new', 'two', caller, 'en')
  assert.equal(JSON.parse(calls[0].body).device_id, 'device-1')
  assert.equal('device_id' in JSON.parse(calls[1].body), false)
})

test('an answer that arrives after signing out is not stored', async () => {
  sessionStorage.setItem('imedora.session.token', 'token-1')
  respond = () => {
    sessionStorage.removeItem('imedora.session.token') // the user signs out while the assistant is working
    return json({ text: 'late', follow_ups: [], source_type: 'general_knowledge', data_available: true, verification: { outcome: 'PASS', checked: true } })
  }
  await assert.rejects(services.aiAssistantService.sendMessage('new', 'one', caller, 'en'))
  assert.equal(sessionStorage.length, 0)
})

test('an unavailable assistant is an error, never an invented answer', async () => {
  respond = () => json({ error: { code: 'ai_unavailable', message: 'x' } }, 503)
  await assert.rejects(services.aiAssistantService.sendMessage('new', 'one', caller, 'en'), (error) => {
    assert.match(error.message, /not available right now/)
    assert.equal(services.isDataAccessDisabled(error), false)
    return true
  })
  respond = () => json({ error: { code: 'ai_data_access_disabled', message: 'x' } }, 503)
  for (const [language, wording] of [['en', /no access to live hospital records/], ['ar', /سجلات المستشفى المباشرة/]]) {
    await assert.rejects(services.aiAssistantService.sendMessage('new', 'one', caller, language), (error) => {
      assert.match(error.message, wording)
      assert.equal(services.isDataAccessDisabled(error), true)
      return true
    })
  }
  assert.deepEqual(await services.aiAssistantService.listConversations(caller), [])
})
