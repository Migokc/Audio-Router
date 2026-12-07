import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, rename, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { DeviceRegistry } from './device_registry.mjs';
import { createServer, host } from './server.mjs';

test('a restored local identity can open HTTPS pairing without its old cookie', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-resume-link-'));
  const statePath = join(directory, 'website-state.json');
  await writeFile(statePath, JSON.stringify({ text: 'Identity', background: '#000000' }));
  const server = createServer({ statePath });
  t.after(async () => { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); await rm(directory, { recursive: true, force: true }); });
  server.listen(0, host); await once(server, 'listening');
  const url = `http://${host}:${server.address().port}`;
  const post = (path, headers = {}, origin = url) => fetch(url + path, { method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json', ...headers }, body: '{}' });
  const original = await (await post('/device')).json();
  const auth = { Authorization: 'Bearer ' + original.credential };
  const resumed = await (await post('/device', auth)).json();
  assert.equal(resumed.id, original.id);
  const link = await post('/hosted/link', auth);
  assert.equal(link.status, 200);
  assert.ok(new URL((await link.json()).url).hash.includes('code='));
  assert.equal((await post('/hosted/link', auth, 'https://evil.example')).status, 403);
  assert.ok(!(await (await fetch(url + '/devices')).text()).includes(original.credential));
});

test('offline numeric tags can be reclaimed without changing either routing identity', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-reclaim-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const registry = new DeviceRegistry(directory);
  const old = registry.obtain(); registry.attach(old.id); registry.detach(old.id);
  const phone = registry.obtain(); registry.attach(phone.id);
  assert.equal(phone.tag, '1');
  assert.equal(registry.get(old.token).id, old.id);
  const returning = registry.obtain(old.token); registry.attach(returning.id);
  assert.equal(returning.id, old.id);
  assert.equal(returning.tag, '2');
  assert.equal(phone.tag, '1');
  assert.throws(() => registry.rename(returning.token, '1'), e => e.status === 409);
  registry.detach(phone.id);
  assert.equal(registry.rename(returning.token, '1').tag, '1');
});

test('fresh registrations reserve distinct tags until their streams attach', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-reserve-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  let now = 1000;
  const registry = new DeviceRegistry(directory, () => now);
  const first = registry.obtain(), second = registry.obtain();
  assert.equal(first.tag, '1'); assert.equal(second.tag, '2');
  now += 15000;
  const fresh = registry.obtain();
  assert.equal(fresh.tag, '1');
  assert.equal(registry.get(first.token).id, first.id);
});

test('tags survive reconnects; controllers get C tags; public files contain no credentials', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-tags-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const registry = new DeviceRegistry(directory);
  const first = registry.obtain(); registry.attach(first.id);
  const second = registry.obtain(); registry.attach(second.id);
  assert.equal(first.tag, '1'); assert.equal(second.tag, '2');
  registry.rename(first.token, 'Drum phone');
  assert.throws(() => registry.rename(second.token, 'Drum phone'));
  assert.throws(() => registry.rename(second.token, 'c1'));
  registry.detach(first.id); registry.attach(first.id);
  assert.equal(registry.obtain(first.token).tag, 'Drum phone');
  await writeFile(registry.controllerPath, JSON.stringify({ updated: Date.now(), devices: [{ id: 'controller:2', index: 2, rumble: true, led: false }] }));
  registry.refreshControllers();
  assert.equal(registry.devices().find(d => d.kind === 'controller').tag, 'C1');
  const projection = await readFile(registry.projectionPath, 'utf8');
  assert.ok(!projection.includes(first.token));
  assert.ok(!projection.includes('token'));
  const restarted = new DeviceRegistry(directory);
  assert.equal(restarted.obtain(first.token).id, first.id);
  assert.equal(restarted.obtain(first.token).tag, 'Drum phone');
});

test('a browser can rename only itself, and targeted frames stay on the selected device', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-targets-'));
  const statePath = join(directory, 'website-state.json');
  await writeFile(statePath, JSON.stringify({ text: 'test', background: '#000000' }));
  const server = createServer({ statePath });
  const controller = new AbortController();
  t.after(async () => {
    controller.abort(); server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
    await rm(directory, { recursive: true, force: true });
  });
  server.listen(0, host); await once(server, 'listening');
  const url = `http://${host}:${server.address().port}`;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
  async function register(cookie) {
    const response = await fetch(`${url}/device`, { method: 'POST', headers: { Origin: url, 'Content-Type': 'application/json', ...(cookie ? { Cookie: cookie } : {}) }, body: '{}', signal });
    assert.equal(response.status, 200);
    return { device: await response.json(), cookie: response.headers.get('set-cookie').split(';')[0] };
  }
  async function viewer(cookie) {
    const response = await fetch(`${url}/events`, { headers: { Cookie: cookie }, signal });
    const reader = response.body.getReader();
    const decoder = new TextDecoder(); let buffer = '';
    return async function nextAudio() {
      for (;;) {
        const end = buffer.indexOf('\n\n');
        if (end >= 0) {
          const frame = buffer.slice(0, end); buffer = buffer.slice(end + 2);
          if (frame.startsWith('event: audio\ndata: ')) return JSON.parse(frame.slice(19));
        } else {
          const next = await reader.read(); assert.equal(next.done, false);
          buffer += decoder.decode(next.value, { stream: true });
        }
      }
    };
  }
  const first = await register();
  const left = await viewer(first.cookie); await left();
  const second = await register();
  const right = await viewer(second.cookie); await right();
  assert.equal(first.device.tag, '1'); assert.equal(second.device.tag, '2');
  const headers = { Origin: url, Cookie: first.cookie, 'Content-Type': 'application/json' };
  const renamed = await fetch(`${url}/device/tag`, { method: 'POST', headers, body: JSON.stringify({ tag: 'Drums' }), signal });
  assert.equal(renamed.status, 200);
  assert.equal((await renamed.json()).id, first.device.id);
  const other = await register(second.cookie);
  assert.equal(other.device.tag, '2');
  assert.equal((await fetch(`${url}/device/tag`, { method: 'POST', headers: { ...headers, Origin: 'http://foreign.example' }, body: '{"tag":"wrong"}', signal })).status, 403);
  assert.equal((await fetch(`${url}/device/tag`, { method: 'POST', headers: { ...headers, Cookie: second.cookie }, body: JSON.stringify({ id: first.device.id, tag: 'wrong' }), signal })).status, 400);
  assert.equal((await fetch(`${url}/device/tag`, { method: 'POST', headers: { ...headers, Cookie: `live_room_device=${first.device.id}` }, body: '{"tag":"wrong"}', signal })).status, 401);
  assert.equal((await fetch(`${url}/.device-registry.json`, { signal })).status, 404);
  const common = { volume: 0, bass: 0, playing: false, tracks: 0 };
  const chosen = { volume: 0.9, bass: 0.6, playing: true, tracks: 1, color: '#ff5500', palette: { low: '#112233', high: '#ff5500' } };
  const payload = { ...common, devices: { [first.device.id]: chosen, [second.device.id]: common } };
  await writeFile(join(directory, '.audio-state.json.tmp'), JSON.stringify(payload));
  await rename(join(directory, '.audio-state.json.tmp'), join(directory, '.audio-state.json'));
  assert.deepEqual(await left(), chosen);
  assert.deepEqual(await right(), common);
  const stopped = await left();
  assert.equal(stopped.playing, false);
  assert.equal(stopped.volume, 0);
  assert.equal(stopped.color, chosen.palette.low);
  assert.deepEqual(stopped.palette, chosen.palette);
  const devices = await (await fetch(`${url}/devices`, { signal })).json();
  assert.equal(devices.find(d => d.id === first.device.id).tag, 'Drums');
  assert.equal(devices.length, 2);
  assert.ok(devices.every(d => !('token' in d)));
});
