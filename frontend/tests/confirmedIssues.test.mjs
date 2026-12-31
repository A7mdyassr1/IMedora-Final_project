// Faults seen in the running system on 2026-12-26: the assistant's introduction, archived devices in the figures, contract
// permission wording, English ticket history on Arabic pages, and sign-out.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, before, beforeEach, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { startLoader } from './load.mjs'

let loader, session, labels, live, auth, analytics, dashboard, LanguageContext, Panel, NoAccess, calls, respond
const caller = { user_id: 'u1', full_name: 'Test User', organization_id: 'o1', hospital_id: 'h1', department_id: null, role: 'biomedical_engineer' }
before(async () => {
  loader = await startLoader()
  session = await loader.load('/src/services/session.ts')
  labels = await loader.load('/src/locales/displayLabels.ts')
  live = await loader.load('/src/utils/liveDevices.ts')
  auth = (await loader.load('/src/services/auth.service.ts')).authService
  analytics = await loader.load('/src/services/analytics.service.ts')
  dashboard = await loader.load('/src/services/dashboard.service.ts')
  LanguageContext = (await loader.load('/src/locales/languageStore.ts')).LanguageContext
  Panel = (await loader.load('/src/features/ai-assistant/components/SuggestedQuestionsPanel.tsx')).default
  NoAccess = (await loader.load('/src/features/contracts/components/bits.tsx')).NoAccess
})
after(() => loader.close())
beforeEach(() => {
  session.clearSession()
  calls = []
  respond = () => new Response(null, { status: 204 })
  globalThis.fetch = async (url, init = {}) => {
    const call = { url: String(url), ...init, headers: new Headers(init.headers) }
    calls.push(call)
    return respond(call)
  }
})

function show(component, props, language) {
  const value = { language, setLanguage() {}, t: (key) => key, text: (ar, en) => (language === 'ar' ? ar : en) }
  return renderToStaticMarkup(createElement(LanguageContext.Provider, { value }, createElement(component, props))).replace(/<[^>]*>/g, ' ')
}

test('the introduction no longer denies access to hospital records, and does not promise it either', () => {
  const props = { questions: [], onSelect() {} }
  const en = show(Panel, props, 'en'), ar = show(Panel, props, 'ar')
  assert.match(en, /hospital records your account may read, when that access is switched on/)
  assert.doesNotMatch(en, /does not currently/)
  assert.match(ar, /سجلات المستشفى التي يحق لحسابك الاطلاع عليها، عندما يكون هذا الوصول مفعّلًا/)
  assert.doesNotMatch(ar, /لا يقرأ/)
})

test('a technician is not told that technicians may open a page for managers', () => {
  assert.match(show(NoAccess, { managersOnly: true }, 'en'), /biomedical engineers and administrators only/)
  assert.doesNotMatch(show(NoAccess, { managersOnly: true }, 'en'), /technician/i)
  assert.doesNotMatch(show(NoAccess, { managersOnly: true }, 'ar'), /للفنيين/)
  assert.match(show(NoAccess, {}, 'en'), /technicians, engineers and administrators only/)  // department users: unchanged
  for (const [page, managers] of [['ContractFormPage', true], ['ProtocolTemplatePage', true], ['ContractsPage', false], ['CompaniesPage', false]]) {
    const source = readFileSync(new URL(`../src/features/contracts/pages/${page}.tsx`, import.meta.url), 'utf8')
    assert.equal(source.includes('<NoAccess managersOnly />'), managers, page)
    assert.equal(/canManage\(user\.role\)\)\s+[\s\S]*<NoAccess/.test(source), managers, page)
  }
})

// Every sentence of backend/app/services/ticket_timeline.py
const STATUSES = { Open: 'مفتوح', Assigned: 'مسند', 'In Progress': 'قيد التنفيذ', 'Waiting for Parts': 'بانتظار قطع الغيار', Resolved: 'تم الحل', Closed: 'مغلق', Cancelled: 'ملغي' }
const TIMELINE = [
  ['created', 'Ticket created.', 'تم إنشاء البلاغ.'], ['deleted', 'Ticket deleted.', 'تم حذف البلاغ.'],
  ['assigned', 'Assigned to Mona Ali.', 'تم إسناد البلاغ إلى Mona Ali.'], ['assigned', 'Assigned to Technician.', 'تم إسناد البلاغ إلى فني.'],
  ['assigned', 'Assigned to a staff member.', 'تم إسناد البلاغ إلى أحد الموظفين.'],
  ['unassigned', 'Technician unassigned.', 'تم إلغاء إسناد البلاغ إلى فني.'],
  ['priority_changed', 'Priority changed from Low to Critical.', 'تم تغيير الأولوية من «منخفضة» إلى «حرجة».'],
  ['priority_changed', 'Priority changed to High.', 'تم تغيير الأولوية إلى «مرتفعة».'],
  ...Object.entries(STATUSES).map(([en, ar]) => ['status_changed', `Status changed to ${en}.`, `تم تغيير حالة البلاغ إلى «${ar}».`]),
]
test('every ticket history sentence is shown in the language of the page', () => {
  for (const [kind, english, arabic] of TIMELINE) {
    assert.equal(labels.displayTicketTimelineMessage(english, 'ar', kind), arabic)
    assert.equal(labels.displayTicketTimelineMessage(english, 'en', kind), english)
  }
  const backend = readFileSync(new URL('../../backend/app/services/ticket_timeline.py', import.meta.url), 'utf8')
  for (const label of Object.keys(STATUSES)) assert.ok(backend.includes(`"${label}"`), label)
})

test('what staff wrote is kept as written, also when it looks like a system sentence', () => {
  const written = 'Status changed to Closed.\nReplaced the fuse'
  assert.equal(labels.displayTicketTimelineMessage(`Work performed: ${written}`, 'ar', 'work_performed'), `العمل المنفذ: ${written}`)
  assert.equal(labels.displayTicketTimelineMessage('Something new.', 'ar', 'status_changed'), 'Something new.')
})

// ---- archived devices ----
const device = (id, is_archived = false) => ({ id, organization_id: 'o1', hospital_id: 'h1', department_id: 'd1', department_name: 'ICU', device_code: id, name: id, status: 'active', criticality: 'high', current_risk_level: 'low', is_archived })
const LIVE = device('live'), OLD = device('old', true)
const page = (items) => (params) => Promise.resolve({ items: items.slice((params.page - 1) * params.page_size, params.page * params.page_size), total: items.length, page: params.page, page_size: params.page_size })
const at = '2026-12-24T10:00:00Z'
const person = { id: 'u1', name: 'T', role: 'technician' }
const ticket = (id, on, status) => ({ id, number: id, hospital_id: 'h1', is_deleted: false, status, priority: 'high', category: 'Other', description: id, created_at: at, resolved_at: status === 'resolved' ? at : null, device: { id: on.id, device_code: on.id, name: on.name, department_id: 'd1', department_name: 'ICU' }, assignees: [], reported_by: person })
const record = (id, on) => ({ id, hospital_id: 'h1', device: on, maintenance_type: { id: 'c', name: 'corrective' }, performed_at: at, performed_by: person, description: id, parts: [] })
const qa = (id, on, status) => ({ id, hospital_id: 'h1', device: on, record_type: 'inspection', status, performed_at: at, next_due_date: null, performed_by: person, findings: null })
const data = {
  tickets: [ticket('t1', LIVE, 'open'), ticket('t2', LIVE, 'resolved'), ticket('t3', OLD, 'resolved'), ticket('t4', OLD, 'open')],
  records: [...Array.from({ length: 30 }, (_, n) => record(`old-${n}`, OLD)), record('r1', LIVE), record('r2', LIVE)],
  qa: [qa('q1', LIVE, 'pass'), qa('q2', LIVE, 'pass'), qa('q3', OLD, 'pending')],
}
const deps = { listDevices: page([LIVE]), listTickets: page(data.tickets), listMaintenanceSchedules: page([]), listSchedules: page([]), listMaintenanceRecords: page(data.records), listRecords: page(data.records), listInventory: async () => [], listRiskAssessments: page([]), listQARecords: page(data.qa), getRiskSummary: async () => ({ total: 1, by_level: { low: 1, medium: 0, high: 0, critical: 0, unassessed: 0 } }), today: () => '2026-12-26' }

test('dashboard, analytics and lists count the same records: those of devices in use', async () => {
  const board = await dashboard.createDashboardService(deps).getDashboardData(caller)
  assert.equal(board.stats.openTickets, 1)
  assert.deepEqual(board.recentTickets.map((t) => t.id), ['t1', 't2'])
  assert.deepEqual(board.recentMaintenance.map((r) => r.id), ['r1', 'r2'])  // behind 30 records of an archived device
  assert.equal(live.onLiveDevices(data.records).length, 2)                    // the Maintenance records list
  assert.equal(live.onLiveDevices(data.qa).length, 2)                         // the Quality list and its cards
  const { kpis } = await analytics.createAnalyticsService(deps).getAnalyticsSnapshot({}, caller, 'en')
  assert.deepEqual([kpis.total_devices, kpis.total_tickets, kpis.open_tickets, kpis.resolved_tickets, kpis.maintenance_records, kpis.qa_records, kpis.qa_pass_count],
    [1, 2, 1, 1, 2, 2, 2])
})

test('department users keep their own tickets, whatever device they are on', async () => {
  const board = await dashboard.createDashboardService(deps).getDashboardData({ ...caller, role: 'department_user' })
  assert.equal(board.recentTickets.length, 4)
})

test('further pages are read only when needed', async () => {
  const pages = []
  const fetchPage = (items) => (number, size) => { pages.push(number); return page(items)({ page: number, page_size: size }) }
  assert.equal((await live.firstOnLiveDevices(fetchPage(data.records), 5)).length, 2)
  assert.deepEqual(pages.splice(0), [1, 2])
  assert.equal((await live.firstOnLiveDevices(fetchPage(Array.from({ length: 60 }, (_, n) => record(`r${n}`, LIVE))), 5)).length, 5)
  assert.deepEqual(pages.splice(0), [1])
  assert.deepEqual(await live.firstOnLiveDevices(fetchPage([]), 5), [])
})

// ---- sign-out ----
test('signing out tells the server which sign-in ends, also when the token is removed right after', async () => {
  session.saveAccessToken('token-1')
  auth.logout()
  session.clearSession()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, '/api/v1/auth/logout')
  assert.equal(calls[0].method, 'POST')
  assert.equal(calls[0].keepalive, true)
  assert.equal(calls[0].headers.get('authorization'), 'Bearer token-1')
  auth.logout()  // nobody is signed in
  assert.equal(calls.length, 1)
})

test('a late refusal of the old token does not end a new sign-in, and an unreachable server is no error', async () => {
  let ended = 0
  const stop = session.onSessionEnded(() => { ended += 1 })
  respond = async () => { await new Promise((done) => setTimeout(done, 5)); return new Response('{}', { status: 401 }) }
  session.saveAccessToken('token-1')
  auth.logout()
  session.clearSession()
  session.saveAccessToken('token-2')
  await new Promise((done) => setTimeout(done, 20))
  assert.equal(ended, 0)
  assert.equal(session.getAccessToken(), 'token-2')
  respond = () => { throw new TypeError('offline') }
  auth.logout()
  await new Promise((done) => setTimeout(done, 5))
  stop()
})

test('the sign-out button calls the server before the token is removed', () => {
  const source = readFileSync(new URL('../src/features/auth/context/AuthProvider.tsx', import.meta.url), 'utf8')
  assert.match(source, /authService\.logout\(\)[^\n]*\n\s+clearSession\(\)/)
})
