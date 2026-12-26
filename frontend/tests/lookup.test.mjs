import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { startLoader } from './load.mjs'

const root = fileURLToPath(new URL('../', import.meta.url))
let loader, StockStatus, LanguageContext, INVENTORY_STATUSES
before(async () => {
  loader = await startLoader()
  StockStatus = (await loader.load('/src/features/inventory/components/bits.tsx')).StockStatus
  LanguageContext = (await loader.load('/src/locales/languageStore.ts')).LanguageContext
  INVENTORY_STATUSES = (await loader.load('/src/types/inventory.types.ts')).INVENTORY_STATUSES
})
after(() => loader.close())

/** The shown text and what was written to the console. */
function show(status, language) {
  const warnings = [], real = console.warn
  console.warn = (...args) => { warnings.push(args) }
  try {
    const value = { language, setLanguage() {}, t: (key) => key, text: (ar, en) => (language === 'ar' ? ar : en) }
    const html = renderToStaticMarkup(createElement(LanguageContext.Provider, { value }, createElement(StockStatus, { status })))
    return { html, text: html.replace(/<[^>]*>/g, ''), warnings }
  } finally { console.warn = real }
}

test('every valid stock status has its label and no warning', () => {
  const labels = { available: ['متوفر', 'In stock'], low_stock: ['مخزون منخفض', 'Low stock'], out_of_stock: ['نفد المخزون', 'Out of stock'] }
  assert.deepEqual([...INVENTORY_STATUSES].sort(), Object.keys(labels).sort())
  for (const status of INVENTORY_STATUSES) {
    for (const [i, language] of ['ar', 'en'].entries()) {
      const { text, warnings } = show(status, language)
      assert.equal(text, labels[status][i])
      assert.deepEqual(warnings, [])
    }
  }
})

test('a missing or unknown stock status shows a neutral label and is logged, instead of breaking the page', () => {
  for (const status of [undefined, null, 'reserved', 'toString']) {
    const arabic = show(status, 'ar')
    assert.equal(arabic.text, 'غير معروف', String(status))
    assert.match(arabic.html, /slate/)
    assert.ok(arabic.warnings.length > 0, String(status))
    assert.equal(show(status, 'en').text, 'Unknown')
  }
})

test('the web app and the backend use the same stock statuses', () => {
  const block = readFileSync(root + '../backend/app/core/enums.py', 'utf8').split('class StockStatus(StrEnum):')[1].split(/\r?\nclass /)[0]
  assert.deepEqual([...block.matchAll(/^ {4}[A-Z_]+ = "(\w+)"/gm)].map((m) => m[1]).sort(), [...INVENTORY_STATUSES].sort())
})

test('contracts, movements, counts and categories also accept values this version does not know', async () => {
  const real = console.warn
  console.warn = () => {}
  try {
    const contracts = await loader.load('/src/features/contracts/labels.ts')
    const stock = await loader.load('/src/features/inventory/labels.ts')
    const display = await loader.load('/src/locales/displayLabels.ts')
    for (const value of [undefined, 'new_value']) {
      for (const label of [contracts.statusText, contracts.typeText, stock.movementText, stock.countText, display.displayDeviceStatus,
        display.displayCriticality, display.displayRiskLevel, display.displayQAType, display.displayQAStatus]) {
        assert.equal(label(value, 'ar'), 'غير معروف')
        assert.equal(label(value, 'en'), 'Unknown')
      }
      assert.match(contracts.statusColor(value), /slate/)
      assert.match(stock.countColor(value), /slate/)
    }
    assert.equal(stock.categoryText('new_value', 'en'), 'Unknown')
    assert.ok(stock.categoryIcon('new_value'))
  } finally { console.warn = real }
})

test('a failing page is replaced inside the dashboard layout, with the details only while developing', () => {
  const router = readFileSync(root + 'src/app/router/AppRouter.tsx', 'utf8')
  assert.match(router, /<DashboardLayout \/>\s*<\/ProtectedRoute>\s*\}\s*>\s*<Route errorElement=\{<PageError \/>\}>/)
  assert.match(readFileSync(root + 'src/components/ui/PageError.tsx', 'utf8'), /import\.meta\.env\.DEV \?/)
})

test('a notification of an unknown category or severity is still shown', async () => {
  const Card = (await loader.load('/src/features/notifications/components/NotificationItemCard.tsx')).default
  const { MemoryRouter } = await import('react-router-dom')
  const value = { language: 'en', setLanguage() {}, t: (key) => key, text: (ar, en) => en }
  const notification = { id: '1', title: 'T', message: 'M', category: 'new_kind', severity: 'new_level', is_read: false, created_at: '2026-12-25T10:00:00Z' }
  const real = console.warn
  console.warn = () => {}
  try {
    const html = renderToStaticMarkup(createElement(LanguageContext.Provider, { value }, createElement(MemoryRouter, null, createElement(Card, { notification, onMarkRead() {} }))))
    assert.ok(html.includes('<svg') && !html.includes('undefined'))
  } finally { console.warn = real }
})
