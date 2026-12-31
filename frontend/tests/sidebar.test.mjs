import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { memoryStorage, startLoader } from './load.mjs'

const MAINTENANCE = ['/maintenance', '/maintenance/schedules', '/maintenance/records', '/maintenance/contracts', '/maintenance/companies']
const RESTRICTED = [...MAINTENANCE, '/quality-assurance']
const STAFF = ['admin', 'biomedical_engineer', 'technician']
let loader, withRole, sidebar
before(async () => {
  loader = await startLoader()
  Object.defineProperty(globalThis, 'localStorage', { value: memoryStorage(), configurable: true })
  globalThis.window = { matchMedia: () => ({ matches: true, addEventListener() {}, removeEventListener() {} }), localStorage: globalThis.localStorage }
  const { AuthContext } = await loader.load('/src/features/auth/context/authContextStore.ts')
  const { LanguageContext } = await loader.load('/src/locales/languageStore.ts')
  const { translations } = await loader.load('/src/locales/translations.ts')
  const { default: Sidebar } = await loader.load('/src/components/Sidebar.tsx')
  withRole = (role, language, at, element) => {
    const user = role && { id: 'u1', full_name: 'Test', role, hospital_id: 'h1', hospital_name: 'H', department_id: 'd1', permissions: [] }
    const auth = { user, isAuthenticated: Boolean(role), isLoading: false }
    const words = { language, setLanguage() {}, text: (ar, en) => (language === 'ar' ? ar : en), t: (key) => translations?.[language]?.[key] ?? key }
    return renderToStaticMarkup(createElement(AuthContext.Provider, { value: auth },
      createElement(LanguageContext.Provider, { value: words }, createElement(MemoryRouter, { initialEntries: [at] }, element))))
  }
  // Opened at a maintenance page, where the group shows its links.
  sidebar = (role, language) => [...withRole(role, language, '/maintenance/records',
    createElement(Sidebar, { collapsed: false, mobileOpen: false, onToggle() {}, onClose() {} })).matchAll(/href="([^"]+)"/g)].map((m) => m[1])
})
after(() => { delete globalThis.window; return loader.close() })

for (const language of ['ar', 'en']) {
  test(`a nurse sees only links that open (${language})`, () => {
    assert.deepEqual(sidebar('department_user', language).sort(),
      ['/attachments', '/dashboard', '/devices', '/notifications', '/settings', '/tickets'])
  })

  test(`staff still see maintenance and quality assurance (${language})`, () => {
    for (const role of STAFF) {
      const links = sidebar(role, language)
      for (const path of RESTRICTED) assert.ok(links.includes(path), `${role} ${path}`)
    }
  })
}

test('nothing restricted is shown before the role is known', () => {
  assert.deepEqual(sidebar(null, 'en').filter((path) => RESTRICTED.includes(path)), [])
})

test('typing the address does not open the pages for a nurse', async () => {
  const pages = {
    '/maintenance': 'maintenance/dashboard/pages/MaintenanceDashboardPage',
    '/maintenance/schedules': 'maintenance/schedules/pages/MaintenanceSchedulesPage',
    '/maintenance/records': 'maintenance/records/pages/MaintenanceRecordsPage',
    '/quality-assurance': 'quality-assurance/pages/QualityAssurancePage',
  }
  for (const [path, file] of Object.entries(pages)) {
    const { default: Page } = await loader.load(`/src/features/${file}.tsx`)
    const open = (role) => withRole(role, 'en', path, createElement(Routes, null, createElement(Route, { path, element: createElement(Page) })))
    assert.match(open('department_user'), /do not have permission/i, path)
    assert.doesNotMatch(open('biomedical_engineer'), /do not have permission/i, path)
  }
})

test('each test file has a Vite cache of its own, outside node_modules', () => {
  const load = readFileSync(new URL('./load.mjs', import.meta.url), 'utf8')
  assert.match(load, /cacheDir = mkdtempSync\(join\(tmpdir\(\)/)
})
