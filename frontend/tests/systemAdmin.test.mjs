import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { memoryStorage, startLoader } from './load.mjs'

// The screens a new, empty installation needs before the first device or maintenance record can be saved.
const ENGINEERS = ['/admin/catalog', '/admin/import']
const ADMINS = [...ENGINEERS, '/admin/audit', '/admin/organization']
let loader, render, service
before(async () => {
  loader = await startLoader()
  Object.defineProperty(globalThis, 'localStorage', { value: memoryStorage(), configurable: true })
  globalThis.window = { matchMedia: () => ({ matches: true, addEventListener() {}, removeEventListener() {} }), localStorage: globalThis.localStorage }
  const { AuthContext } = await loader.load('/src/features/auth/context/authContextStore.ts')
  const { LanguageContext } = await loader.load('/src/locales/languageStore.ts')
  const { translations } = await loader.load('/src/locales/translations.ts')
  service = await loader.load('/src/features/settings/services/systemAdminService.ts')
  render = async (file, role, language = 'en', props = {}) => {
    const { default: View } = await loader.load(file)
    const user = { id: 'u1', full_name: 'Test', role, hospital_id: 'h1', hospital_name: 'H', department_id: 'd1', permissions: [] }
    const words = { language, setLanguage() {}, text: (ar, en) => (language === 'ar' ? ar : en), t: (key) => translations[language][key] ?? key }
    return renderToStaticMarkup(createElement(AuthContext.Provider, { value: { user, isAuthenticated: true, isLoading: false } },
      createElement(LanguageContext.Provider, { value: words }, createElement(MemoryRouter, null, createElement(View, props)))))
  }
})
after(() => { delete globalThis.window; return loader.close() })

async function calls(run, answer = () => new Response(null, { status: 204 })) {
  const seen = [], real = globalThis.fetch
  globalThis.fetch = async (url, init) => { seen.push([init.method ?? 'GET', String(url).replace('/api/v1', ''), init.body]); return answer() }
  try { await run() } finally { globalThis.fetch = real }
  return seen
}

test('the sidebar shows each role only the administration pages the backend allows', async () => {
  const props = { collapsed: false, mobileOpen: false, onToggle() {}, onClose() {} }
  for (const language of ['ar', 'en']) {
    for (const [role, expected] of [['admin', ADMINS], ['biomedical_engineer', ENGINEERS], ['technician', []], ['department_user', []]]) {
      const html = await render('/src/components/Sidebar.tsx', role, language, props)
      assert.deepEqual([...html.matchAll(/href="(\/admin\/[^"]+)"/g)].map((m) => m[1]).sort(), [...expected].sort(), role)
    }
  }
})

test('typing the address does not open the pages for other roles', async () => {
  for (const [page, refused, allowed] of [
    ['CatalogPage', ['technician', 'department_user'], ['admin', 'biomedical_engineer']],
    ['ImportPage', ['technician', 'department_user'], ['admin', 'biomedical_engineer']],
    ['AuditLogPage', ['biomedical_engineer', 'technician', 'department_user'], ['admin']],
  ]) {
    for (const role of refused) assert.match(await render(`/src/features/settings/pages/${page}.tsx`, role), /available to .* only/, `${page} ${role}`)
    for (const role of allowed) assert.doesNotMatch(await render(`/src/features/settings/pages/${page}.tsx`, role), /available to .* only/, `${page} ${role}`)
  }
})

test('only an administrator is offered a new maintenance type', async () => {
  assert.match(await render('/src/features/settings/pages/CatalogPage.tsx', 'admin'), /Add maintenance type/)
  assert.doesNotMatch(await render('/src/features/settings/pages/CatalogPage.tsx', 'biomedical_engineer'), /Add maintenance type/)
})

test('the catalog uses the existing routes', async () => {
  const { catalogService } = service
  const seen = await calls(async () => {
    await catalogService.createType('corrective')
    await catalogService.create('device-models', { name: 'M', manufacturer_id: 'a', device_category_id: 'b' })
    await catalogService.rename('manufacturers', 'x/y', 'New')
    await catalogService.remove('device-categories', 'c1')
  })
  assert.deepEqual(seen.map(([method, url]) => `${method} ${url}`),
    ['POST /maintenance-types', 'POST /device-models', 'PATCH /manufacturers/x%2Fy', 'DELETE /device-categories/c1'])
  assert.deepEqual(JSON.parse(seen[1][2]), { name: 'M', manufacturer_id: 'a', device_category_id: 'b' })
})

test('an import is previewed, then confirmed or discarded by its id', async () => {
  const { importService } = service
  const json = () => new Response(JSON.stringify({ id: 'p1', summary: {} }), { headers: { 'content-type': 'application/json' } })
  const seen = await calls(async () => {
    await importService.preview('devices', new File(['a'], 'd.csv'))
    await importService.confirm('p1')
    await importService.discard('p1')
  }, json)
  assert.deepEqual(seen.map(([method, url]) => `${method} ${url}`), ['POST /imports/devices/preview', 'POST /imports/p1/confirm', 'DELETE /imports/p1'])
  assert.equal(seen[0][2].get('file').name, 'd.csv')
})

test('the audit log sends only the filters that are set', async () => {
  const seen = await calls(() => service.auditService.list({ table_name: 'devices', action: '', page: 2, page_size: 20 }),
    () => new Response('{"items":[],"total":0}', { headers: { 'content-type': 'application/json' } }))
  assert.equal(seen[0][1], '/audit-logs?table_name=devices&page=2&page_size=20')
})

test('a hospital address can be filled in, because signing a contract needs it', async () => {
  const { settingsService } = await loader.load('/src/features/settings/services/settingsService.ts')
  const seen = await calls(() => settingsService.updateHospital('h1', { name: ' H ', address: ' Street 1 ' }))
  assert.deepEqual([seen[0][0], seen[0][1], JSON.parse(seen[0][2])], ['PATCH', '/hospitals/h1', { name: 'H', address: 'Street 1' }])
})

test('the graduation dataset has an English display text for every department, device, ticket and work description', async () => {
  const labels = await loader.load('/src/locales/displayLabels.ts')
  const seed = readFileSync(new URL('../../backend/scripts/demo/seed_graduation.py', import.meta.url), 'utf8')
  const block = (name) => seed.slice(seed.indexOf(`\n${name} = (`), seed.indexOf('\n)', seed.indexOf(`\n${name} = (`)))
  const strings = (text) => [...text.matchAll(/"([^"]*[\u0600-\u06ff][^"]*)"/g)].map((m) => m[1])
  const english = (value, show) => assert.doesNotMatch(show(value, 'en'), /[\u0600-\u06ff]/, value)
  strings(seed.match(/^DEPARTMENTS = .*$/m)[0]).forEach((name) => english(name, labels.displayDepartmentName))
  for (const [, name, category] of block('DEVICES').matchAll(/^ {4}\("([^"]+)", "([^"]+)"/gm)) { english(name, labels.displayDeviceName); english(category, labels.displayDeviceCategory) }
  const lines = block('TICKETS').split('\n').filter((line) => line.startsWith('    ('))
  assert.equal(lines.length, 14)
  for (const line of lines) { const [report, work] = strings(line); english(report, labels.displayDemoTicketText); if (work) english(work, labels.displayDemoMaintenanceText) }
  strings(seed.match(/^PREVENTIVE_WORK = .*\n^VISIT_WORK = .*$/m)[0]).forEach((work) => english(work, labels.displayDemoMaintenanceText))
})
