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

test('text colours reach 4.5:1 on their surface in both themes', () => {
  const channel = (value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4)
  const luminance = (hex) => [1, 3, 5].map((i) => channel(parseInt(hex.slice(i, i + 2), 16) / 255))
    .reduce((sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i], 0)
  const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
  const index = read('index.css')
  const value = (css, name) => css.match(new RegExp(`${name}: (#[0-9a-f]{6})`))[1]
  const light = index.slice(index.indexOf(':root {'), index.indexOf('.dark {'))
  const dark = index.slice(index.indexOf('.dark {'))
  const greys = index.slice(index.indexOf('@theme {'))
  const darkPalette = read('theme-dark.css')
  for (const name of ['--color-slate-400', '--color-slate-500']) {
    for (const surface of ['#ffffff', '#f7fafb', '#f1f5f9']) assert.ok(contrast(value(greys, name), surface) >= 4.5, `light ${name} on ${surface}`)
    for (const surface of ['#173b50', '#102a35', '#21404c']) assert.ok(contrast(value(darkPalette, name), surface) >= 4.5, `dark ${name} on ${surface}`)
  }
  for (const css of [light, dark]) {
    for (const surface of ['--background', '--surface']) assert.ok(contrast(value(css, '--muted-text'), value(css, surface)) >= 4.5)
    assert.ok(contrast(value(css, '--primary'), value(css, '--primary-foreground')) >= 4.5)
    assert.ok(contrast(value(css, '--separator'), value(css, '--surface')) >= 1.2, 'separators are visible')
  }
  assert.ok(contrast(value(light, '--brand-strong'), '#ffffff') >= 4.5)
})
