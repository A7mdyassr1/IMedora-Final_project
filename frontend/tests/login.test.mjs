import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { startLoader } from './load.mjs'

const folder = fileURLToPath(new URL('../src/pages/Login/', import.meta.url))
let loader, scene, ApiError
before(async () => {
  loader = await startLoader()
  scene = await loader.load('/src/pages/Login/loginScene.ts')
  ApiError = (await loader.load('/src/services/apiClient.ts')).ApiError
})
after(() => loader.close())

test('a failed sign-in names its real cause', () => {
  const key = (status, code) => scene.loginErrorKey(new ApiError('x', status, code))
  assert.equal(key(401, 'invalid_credentials'), 'loginErrorCredentials')
  assert.equal(key(429, 'rate_limited'), 'loginErrorTooMany')
  assert.equal(key(0, 'network_error'), 'loginErrorConnection')
  assert.equal(key(502, 'unexpected_response'), 'loginErrorConnection') // the proxy answered, not the backend
  assert.equal(key(500, 'internal_error'), 'loginErrorServer')
  assert.equal(scene.loginErrorKey(new Error('x')), 'loginErrorOther')
})

test('sign-in accepts an email or a username; the password request still needs an email', () => {
  for (const ok of ['admin', 'Engineer', ' nurse ', 'name@example.com']) assert.equal(scene.identifierProblem(ok), null, ok)
  assert.equal(scene.identifierProblem('  '), 'loginIdentifierMissing')
  for (const bad of ['two words', 'name@', '@example.com', 'a@b@c']) assert.equal(scene.identifierProblem(bad), 'loginIdentifierInvalid', bad)
  assert.equal(scene.emailProblem('admin'), 'loginEmailInvalid')
})

test('every login text exists in Arabic and English', async () => {
  const { translations } = await loader.load('/src/locales/translations.ts')
  const keys = Object.keys(translations.ar).filter((key) => /^(login|forgot)/.test(key))
  assert.ok(keys.length > 20)
  for (const key of keys) assert.ok(translations.en[key]?.trim(), key)
})

test('the cable stays outside the field, in both directions and in the compact layout', () => {
  const field = { left: 100, right: 400, top: 200, bottom: 252 }
  for (const [port, section, side] of [
    [{ x: 20, y: 500 }, { left: 40, right: 460, top: 0, bottom: 640 }, 'left'],
    [{ x: 480, y: 500 }, { left: 40, right: 460, top: 0, bottom: 640 }, 'right'],
    [{ x: 380, y: 100 }, { left: 0, right: 428, top: 130, bottom: 700 }, 'right'],
  ]) {
    const { points } = scene.cableRoute(port, section, field, 226)
    const below = points.filter((p) => p.y > section.top)
    assert.ok(below.length >= 2)
    for (const p of below) assert.ok(side === 'left' ? p.x < field.left : p.x > field.right, JSON.stringify(p))
    assert.equal(points.at(-1).y, 226)
  }
})

test('the login page never logs or stores anything', () => {
  for (const file of readdirSync(folder)) {
    assert.doesNotMatch(readFileSync(folder + file, 'utf8'), /console\.|localStorage|sessionStorage/, file)
  }
})
