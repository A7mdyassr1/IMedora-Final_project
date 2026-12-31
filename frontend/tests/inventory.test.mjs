import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startLoader } from './load.mjs'

let loader, decimal, notifications, labels
before(async () => {
  loader = await startLoader()
  decimal = await loader.load('/src/utils/decimal.ts')
  notifications = await loader.load('/src/services/notification.service.ts')
  labels = await loader.load('/src/locales/displayLabels.ts')
})
after(() => loader.close())

test('the average preview uses the backend formula, exactly', () => {
  assert.equal(decimal.blendedAverage(0, null, 10, '100'), '100.0000')
  assert.equal(decimal.blendedAverage(10, '100.0000', 10, '200'), '150.0000')
  assert.equal(decimal.blendedAverage(3, '0.1000', 4, '0.2'), '0.1571')
  assert.equal(decimal.blendedAverage(1, '999999999999.99', 1, '999999999999.98'), '999999999999.9850')
  assert.equal(decimal.multiply(3, '0.1'), '0.30')
  assert.equal(decimal.multiply(-4, '150.0000'), '-600.00')
})

test('prices: two decimals, above zero, Arabic digits accepted', () => {
  assert.equal(decimal.parsePrice(' 1250.5 '), '1250.5')
  assert.equal(decimal.parsePrice('١٬٢٥٠٫٧٥'), '1250.75')
  for (const wrong of ['', '0', '0.00', '-5', '1.234', '1e3', 'abc', '1,000']) assert.equal(decimal.parsePrice(wrong), null, wrong)
})

test('the target price warning gives the difference and the percent, and only above the target', () => {
  assert.deepEqual(decimal.abovePrice('200', '150.00'), { difference: '50.00', percent: '33.3' })
  assert.equal(decimal.abovePrice('150', '150.00'), null)
  assert.equal(decimal.abovePrice('150', null), null)
})

test('quantities are whole numbers in range', () => {
  assert.deepEqual(['5', '0', '1.5', '100001', '-1', ''].map((v) => decimal.parseQuantity(v)), [5, null, null, null, null, null])
  assert.equal(decimal.parseQuantity('0', 0), 0)
})

test('a low stock notification is an inventory one, leads to the purchase list and reads in Arabic', () => {
  const caller = { user_id: 'u', organization_id: 'o', hospital_id: 'h', role: 'biomedical_engineer' }
  const item = notifications.toNotificationItem({ id: 'n', type: 'part_low_stock', title: 'Low stock', body: 'Fuse (F-1) at H1: 2 on hand, minimum 3.', related_ticket_id: null, is_read: false, read_at: null, created_at: '2026-01-01T00:00:00Z' }, caller)
  assert.deepEqual([item.category, item.link_path], ['inventory', '/inventory/purchase-list'])
  assert.equal(labels.displayNotificationMessage(item.message, 'ar'), 'Fuse (F-1) في H1: المتاح 2، والحد الأدنى 3.')
  assert.equal(labels.displayPartUnitWithQuantity(5, 'metre', 'ar'), 'أمتار')
})
