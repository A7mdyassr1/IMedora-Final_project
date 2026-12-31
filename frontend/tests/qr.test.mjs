import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startLoader } from './load.mjs'

let loader
let qrPath
before(async () => { loader = await startLoader(); ({ qrPath } = await loader.load('/src/utils/qrPath.ts')) })
after(() => loader.close())

test('a device identifier becomes a QR code with a quiet zone and three finder patterns', () => {
  const { path, size } = qrPath('QR-CAI-2024-0001')
  const dark = new Set([...path.matchAll(/M(\d+) (\d+)h1v1h-1z/g)].map((m) => `${m[1]},${m[2]}`))
  assert.ok(size >= 21 + 8)
  for (const module of dark) for (const at of module.split(',')) assert.ok(Number(at) >= 4 && Number(at) < size - 4)
  for (const [x, y] of [[4, 4], [size - 11, 4], [4, size - 11]]) {
    for (let i = 0; i < 7; i += 1) {
      assert.ok(dark.has(`${x + i},${y}`) && dark.has(`${x + i},${y + 6}`) && dark.has(`${x},${y + i}`) && dark.has(`${x + 6},${y + i}`))
    }
    assert.ok(!dark.has(`${x + 1},${y + 1}`) && dark.has(`${x + 3},${y + 3}`))
  }
})

test('different identifiers give different codes and the longest one fits', () => {
  assert.notEqual(qrPath('QR-1').path, qrPath('QR-2').path)
  assert.ok(qrPath('X'.repeat(255)).size > 0)
})
