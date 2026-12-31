// READ-ONLY check of the web app's services against a running local backend, for the four demo roles.
// Needs IMEDORA_DEMO_EMAIL_<ROLE> / IMEDORA_DEMO_PASSWORD_<ROLE>; optional IMEDORA_LIVE_AI=1 asks the assistant once.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'

process.env.VITE_API_BASE_URL = 'http://127.0.0.1:8000'
const { startLoader } = await import('../tests/load.mjs')
const ROLES = ['admin', 'biomedical_engineer', 'technician', 'department_user']
let loader
const s = {}
let session

before(async () => {
  loader = await startLoader()
  session = await loader.load('/src/services/session.ts')
  for (const name of ['auth', 'device', 'reference', 'ticket', 'maintenance', 'inventory', 'risk', 'qualityAssurance', 'notification', 'attachment', 'dashboard', 'analytics']) {
    Object.assign(s, await loader.load(`/src/services/${name}.service.ts`))
  }
  Object.assign(s, await loader.load('/src/features/users/services/usersService.ts'))
  Object.assign(s, await loader.load('/src/features/technicians/services/staffService.ts'))
  Object.assign(s, await loader.load('/src/features/settings/services/settingsService.ts'))
  Object.assign(s, await loader.load('/src/features/ai-assistant/services/aiAssistant.service.ts'))
})
after(() => loader.close())

async function signIn(role) {
  session.clearSession()
  const { access_token, user } = await s.authService.login({
    identifier: process.env[`IMEDORA_DEMO_EMAIL_${role.toUpperCase()}`], password: process.env[`IMEDORA_DEMO_PASSWORD_${role.toUpperCase()}`],
  })
  session.saveAccessToken(access_token)
  assert.equal(user.role, role)
  return { ...user, user_id: user.id }
}
const forbidden = (error) => error.status === 403

test('a wrong password is 401', async () => {
  session.clearSession()
  await assert.rejects(s.authService.login({ identifier: 'nobody@synthetic-aichat.imedora.example', password: 'wrong-password-1' }), (error) => error.status === 401)
})

test('a rejected token ends the session', async () => {
  let ended = false
  const stop = session.onSessionEnded(() => { ended = true })
  session.saveAccessToken('not-a-token')
  await assert.rejects(s.authService.currentUser(), (error) => error.status === 401)
  assert.equal(ended && session.getAccessToken() === null, true)
  stop()
})

for (const role of ROLES) {
  test(`${role}: every service the role uses`, async () => {
    const me = await signIn(role)
    const current = await s.authService.currentUser()
    assert.equal(current.hospital_id, me.hospital_id)
    const devices = await s.deviceService.listDevices({ hospital_id: me.hospital_id, page: 1, page_size: 100 })
    assert.ok(devices.total >= 1)
    const device = await s.deviceService.getDeviceById(devices.items[0].id)
    assert.equal(device.hospital_id, me.hospital_id)
    assert.ok((await s.deviceService.listDevices({ q: device.device_code })).items.some((item) => item.id === device.id))
    const tickets = await s.ticketService.listTickets({ page: 1, page_size: 20 }, me)
    const ticket = await s.ticketService.getTicket(tickets.items[0].id, me)
    assert.ok(ticket.timeline.length >= 1)
    await s.notificationService.listNotifications({ page: 1 }, me)
    await s.attachmentService.listAttachments({}, me)
    const dashboard = await s.dashboardService.getDashboardData(me)
    assert.equal(dashboard.stats.totalDevices, devices.total)

    if (role === 'department_user') {
      for (const denied of [() => s.maintenanceService.listRecords({}, me), () => s.inventoryService.listInventory(me), () => s.riskService.listAssessments({}, me), () => s.qualityAssuranceService.listRecords({}, me), () => s.staffService.list({ page: 1, page_size: 10 }), () => s.usersService.list({ page: 1, page_size: 10 })]) await assert.rejects(denied, forbidden)
      return
    }
    const records = await s.maintenanceService.listRecords({ page: 1, page_size: 100 }, me)
    assert.equal((await s.maintenanceService.getRecord(records.items[0].id, me)).id, records.items[0].id)
    await s.maintenanceService.listSchedules({ page: 1, page_size: 20 }, me)
    assert.ok((await s.maintenanceService.listTypes(me)).length >= 1)
    assert.ok((await s.inventoryService.listInventory(me)).length >= 1)
    assert.ok((await s.inventoryService.listParts(me)).length >= 1)
    const risks = await s.riskService.listAssessments({ page: 1 }, me)
    await s.riskService.getAssessment(risks.items[0].id, me)
    await s.riskService.listDeviceHistory(device.id, 1, 20, me)
    assert.equal(typeof (await s.riskService.getSummary(me.hospital_id, false, me)).by_level.critical, 'number')
    const qa = await s.qualityAssuranceService.listRecords({ page: 1 }, me)
    await s.qualityAssuranceService.getRecord(qa.items[0].id, me)
    await s.qualityAssuranceService.listDue({ within_days: 30 }, me)
    assert.equal(typeof (await s.qualityAssuranceService.getSummary(me.hospital_id, false, me)).by_status.pass, 'number')
    const analytics = await s.analyticsService.getAnalyticsSnapshot({ date_preset: 'all' }, me, 'en')
    assert.equal(analytics.kpis.total_devices, devices.total)
    assert.equal(analytics.kpis.maintenance_records, records.items.filter((item) => !item.device.is_archived).length) // archived devices are left out
    assert.ok((await s.ticketService.listAssignableStaff(ticket.id, me)).length >= 1)

    if (role === 'admin') {
      const users = await s.usersService.list({ page: 1, page_size: 10 })
      assert.equal(users.summary.active + users.summary.inactive, users.total)
      assert.ok((await s.settingsService.getOrganization()).code)
      assert.ok((await s.settingsService.listDepartments()).length >= 1)
      await s.settingsService.listLocations()
      await s.deviceService.listDevices({ include_archived: true })
    } else {
      await assert.rejects(() => s.usersService.list({ page: 1, page_size: 10 }), forbidden)
      await assert.rejects(() => s.deviceService.listDevices({ include_archived: true }), forbidden)
    }
    if (role === 'technician') await assert.rejects(() => s.staffService.list({ page: 1, page_size: 10 }), forbidden)
    else assert.ok((await s.staffService.list({ page: 1, page_size: 10 })).total >= 1)
  })
}

test('the assistant answers through the backend', { skip: process.env.IMEDORA_LIVE_AI !== '1' }, async (t) => {
  const me = await signIn('biomedical_engineer')
  const { reply } = await s.aiAssistantService.sendMessage('live', 'What is the difference between preventive and corrective maintenance?', me, 'en')
  assert.ok(reply.content.length > 0)
  assert.ok(['PASS', 'REVIEW_REQUIRED', 'BLOCK'].includes(reply.info.outcome))
  t.diagnostic(`outcome=${reply.info.outcome} checked=${reply.info.checked} source=${reply.info.source}`)
})
