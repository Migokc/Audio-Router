import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { createServer, host } from './server.mjs';
import { HostedAccess } from './hosted_access.mjs';
import { DeviceRegistry } from './device_registry.mjs';

test('handoff codes are single-use and expire; insecure public hosting is rejected', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-code-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const registry = new DeviceRegistry(directory); let now = 1000;
  assert.throws(() => new HostedAccess(registry, 'http://public.example/'));
  const access = new HostedAccess(registry, 'https://ui.example/router/', () => now);
  const record = registry.obtain();
  const code = () => new URLSearchParams(new URL(access.link(record.token, 'http://192.168.1.2:8000/')).hash.slice(1)).get('code');
  const first = code(); assert.equal(access.exchange({ code: first }).device.id, record.id);
  assert.throws(() => access.exchange({ code: first }), /expired/);
  const expired = code(); now += 120001; assert.throws(() => access.exchange({ code: expired }), /expired/);
});

test('hosted handoff preserves identity and restricts CORS, tokens, replay and strip ownership', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-hosted-'));
  const statePath = join(directory, 'website-state.json');
  await writeFile(statePath, JSON.stringify({ text: 'Hosted', background: '#000000' }));
  const ui = 'https://ui.example';
  const server = createServer({ statePath, hostedUrl: ui + '/router/' });
  const abort = new AbortController();
  t.after(async () => { abort.abort(); server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); await rm(directory, { recursive: true, force: true }); });
  server.listen(0, host); await once(server, 'listening');
  const url = `http://${host}:${server.address().port}`;
  async function post(path, body, origin = url, headers = {}) {
    return fetch(url + path, { method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body), signal: abort.signal });
  }
  const registered = await post('/device', {});
  const phone = await registered.json(), cookie = registered.headers.get('set-cookie').split(';')[0];
  assert.ok(!('token' in phone));
  const link = await (await post('/hosted/link', {}, url, { Cookie: cookie })).json();
  const parsed = new URL(link.url), fragment = new URLSearchParams(parsed.hash.slice(1));
  assert.equal(parsed.origin, ui); assert.equal(parsed.pathname, '/router/'); assert.equal(parsed.search, '');
  assert.equal(fragment.get('room'), url + '/');
  const code = fragment.get('code');
  const preflight = await fetch(url + '/hosted/session', { method: 'OPTIONS', headers: { Origin: ui, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'authorization,content-type' } });
  assert.equal(preflight.status, 204); assert.equal(preflight.headers.get('access-control-allow-origin'), ui);
  const hostile = await post('/hosted/session', { code }, 'https://evil.example');
  assert.equal(hostile.status, 403); assert.equal(hostile.headers.get('access-control-allow-origin'), null);
  const response = await post('/hosted/session', { code }, ui), session = await response.json();
  assert.equal(response.status, 200); assert.equal(session.device.id, phone.id);
  assert.equal((await post('/hosted/session', { code }, ui)).status, 401);
  assert.equal((await post('/device', {}, ui, { Cookie: cookie })).status, 401);
  const auth = { Authorization: 'Bearer ' + session.token };
  const restored = await post('/device', {}, ui, auth);
  assert.equal((await restored.json()).id, phone.id); assert.equal(restored.headers.get('set-cookie'), null);
  assert.equal((await post('/device/tag', { tag: 'My phone' }, ui, auth)).status, 200);
  const stream = await fetch(url + '/events', { headers: { Origin: ui, ...auth }, signal: abort.signal });
  assert.equal(stream.status, 200); assert.equal(stream.headers.get('access-control-allow-origin'), ui);
  const first = await stream.body.getReader().read(); assert.match(new TextDecoder().decode(first.value), /Hosted/);
  const client = '11111111-1111-4111-8111-111111111111';
  const stripResponse = await post('/strip/connect', { key: 'hosted-strip', client, name: 'BJ_LED_M' }, ui, auth);
  assert.equal(stripResponse.status, 200); const strip = await stripResponse.json(); assert.equal(strip.tag, 'L1');
  const otherRegistration = await post('/device', {}), otherCookie = otherRegistration.headers.get('set-cookie').split(';')[0];
  const otherLink = await (await post('/hosted/link', {}, url, { Cookie: otherCookie })).json();
  const otherCode = new URLSearchParams(new URL(otherLink.url).hash.slice(1)).get('code');
  const other = await (await post('/hosted/session', { code: otherCode }, ui)).json();
  assert.equal((await post('/strip/disconnect', { id: strip.id, client }, ui, { Authorization: 'Bearer ' + other.token })).status, 403);
  for (const path of ['/devices', '/state', '/.device-registry.json', '/hosted/link']) {
    const denied = await fetch(url + path, { headers: { Origin: ui, ...auth }, signal: abort.signal });
    assert.equal(denied.status, 403);
  }
});
