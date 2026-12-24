import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { startLoader } from './load.mjs'

const src = fileURLToPath(new URL('../src/', import.meta.url))
const read = (path) => readFileSync(src + path, 'utf8')
let loader
before(async () => { loader = await startLoader() })
after(() => loader.close())

test('the theme preference sets the dark class; "system" follows the device', async () => {
  const { applyThemePreference } = await loader.load('/src/features/settings/context/preferencesStore.ts')
  const apply = (theme, systemDark) => {
    const classes = new Set()
    const root = { classList: { toggle: (name, on) => { if (on) classes.add(name) } }, dataset: {}, style: {} }
    applyThemePreference(theme, systemDark, root)
    return [classes.has('dark'), root.style.colorScheme]
  }
  assert.deepEqual(apply('light', true), [false, 'light'])
  assert.deepEqual(apply('dark', false), [true, 'dark'])
  assert.deepEqual(apply('system', true), [true, 'dark'])
  assert.deepEqual(apply('system', false), [false, 'light'])
})

test('light is the default without a saved preference', () => {
  assert.match(read('features/settings/context/PreferencesProvider.tsx'), /: 'light'\)/)
})

test('every hex colour in a class name has a dark counterpart', () => {
  // Same in both themes: status dots, and the dark brand gradients behind white text.
  const shared = ['bg-[#E87979]', 'bg-[#F0B94C]', 'from-[#167F75]', 'to-[#105B61]', 'from-[#176B66]', 'to-[#214E5B]',
    'hover:bg-[#0e7560]', 'hover:bg-[#117d64]']
  const dark = read('theme-dark.css')
  const missing = new Set()
  for (const file of readdirSync(src, { recursive: true }).filter((name) => name.endsWith('.tsx') || name.endsWith('.ts'))) {
    for (const [name] of read(file).matchAll(/(?:hover:)?(?:bg|text|from|to)-\[#[0-9a-fA-F]{6}\]/g)) {
      if (!shared.includes(name) && !dark.includes(`"${name}"`)) missing.add(name)
    }
  }
  assert.deepEqual([...missing], [])
})
