import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const read = (path) => readFileSync(new URL('../' + path, import.meta.url), 'utf8').replaceAll('\r\n', '\n')
const nginx = read('nginx.conf')
/** The part of nginx.conf of one location. */
const location = (start) => {
  const from = nginx.indexOf(`location ${start} {`)
  assert.notEqual(from, -1, `no location ${start}`)
  return nginx.slice(from, nginx.indexOf('\n    }', from))
}

test('sign-in, password requests and AI questions are limited, and still reach the backend', () => {
  const signIn = location('~ ^/api/v1/auth/(login|forgot-password)/?$')
  const chat = location('~ ^/api/v1/ai/chat/?$')
  assert.match(nginx, /limit_req_zone \$binary_remote_addr zone=signin:\w+ rate=10r\/m;/)
  assert.match(nginx, /limit_req_zone \$http_authorization zone=ai:\w+ rate=6r\/m;/)
  assert.match(signIn, /limit_req zone=signin /)
  assert.match(chat, /limit_req zone=ai /)
  for (const part of [signIn, chat, location('/api/')]) assert.match(part, /proxy_pass \$imedora_backend;/)
})

test('a refused request gets the error format of the API', () => {
  assert.match(nginx, /error_page 429 = @too_many;/)
  const body = JSON.parse(location('@too_many').match(/return 429 '(.*)';/)[1])
  assert.deepEqual(Object.keys(body.error), ['code', 'message', 'details'])
})

test('the visitor address comes from the tunnel container only, and is never a list a client can extend', () => {
  assert.deepEqual(nginx.match(/set_real_ip_from .*;/g), ['set_real_ip_from 172.30.50.10;'])
  assert.match(nginx, /real_ip_header CF-Connecting-IP;/)
  assert.match(nginx, /proxy_set_header X-Forwarded-For \$remote_addr;/)
  assert.doesNotMatch(nginx.replace(/#.*/g, ''), /proxy_add_x_forwarded_for/)
})

test('no location adds a header of its own: nginx would drop the security headers there', () => {
  for (const [part] of nginx.matchAll(/\n    location [\s\S]*?\n    }/g)) assert.doesNotMatch(part, /add_header|proxy_set_header/)
  for (const name of ['Content-Security-Policy', 'X-Content-Type-Options', 'Referrer-Policy', 'Permissions-Policy'])
    assert.match(nginx, new RegExp(`\n    add_header ${name} .* always;|\n    add_header ${name} .*always;`))
})

test('the tunnel reaches the web app only, at the address nginx believes, and never starts by itself', () => {
  const file = read('../docker-compose.tunnel.yml')
  const tunnel = file.slice(file.indexOf('\n  cloudflared:'), file.indexOf('\nnetworks:'))
  assert.match(tunnel, /profiles: \["tunnel"\]/)
  assert.match(tunnel, /restart: "no"/)
  assert.match(tunnel, /image: cloudflare\/cloudflared:\d{4}\.\d+\.\d+\n/)
  assert.match(tunnel, /networks:\n      edge:[^\n]*\n        ipv4_address: 172\.30\.50\.10 /)
  assert.doesNotMatch(tunnel, /ports:|default|ai_internal|--token|TUNNEL_TOKEN:/)
  assert.doesNotMatch(file, /\n  (backend|database|ai):/)
})

test('the restricted role replaces the connection of the API only, not of the migrations', () => {
  const file = read('../docker-compose.app-role.yml')
  assert.match(file, /\n  backend:\n    secrets: !override\n      - jwt_secret_key\n      - source: app_database_url\n        target: database_url\n/)
  assert.doesNotMatch(file, /\n  migrate:/)
})
