import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, readFile, rename, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { createServer, host } from './server.mjs';

const CLIENT = '11111111-1111-4111-8111-111111111111';

test('a phone receives its screen audio and separately receives only its own strip audio', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-relay-http-'));
  const statePath = join(directory, 'website-state.json');
  await writeFile(statePath, JSON.stringify({ text: 'Relay', background: '#000000', led_strip: { color_min: 0.2, color_max: 0.6 } }));
  const server = createServer({ statePath });
  const abort = new AbortController();
  t.after(async () => { abort.abort(); server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); await rm(directory, { recursive: true, force: true }); });
  server.listen(0, host); await once(server, 'listening');
  const url = `http://${host}:${server.address().port}`;
  const signal = AbortSignal.any([abort.signal, AbortSignal.timeout(10000)]);
  async function post(path, body, cookie, origin = url) {
    return fetch(url + path, { method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json', ...(cookie ? { Cookie: cookie } : {}) }, body: JSON.stringify(body), signal });
  }
  async function register() {
    const response = await post('/device', {});
    return { record: await response.json(), cookie: response.headers.get('set-cookie').split(';')[0] };
  }
  async function events(cookie) {
    const response = await fetch(url + '/events', { headers: { Cookie: cookie }, signal });
    const reader = response.body.getReader(), decoder = new TextDecoder(); let buffer = '';
    return async function next(name, accept = () => true) {
      for (;;) {
        const end = buffer.indexOf('\n\n');
        if (end >= 0) {
          const frame = buffer.slice(0, end); buffer = buffer.slice(end + 2);
          if (frame.startsWith(`event: ${name}\ndata: `)) { const value = JSON.parse(frame.slice(frame.indexOf('data: ') + 6)); if (accept(value)) return value; }
        } else { const chunk = await reader.read(); assert.equal(chunk.done, false); buffer += decoder.decode(chunk.value, { stream: true }); }
      }
    };
  }
  const phone = await register(), other = await register();
  const first = await events(phone.cookie), second = await events(other.cookie);
  await first('audio'); await second('audio');
  const response = await post('/strip/connect', { key: 'private-ble-key', client: CLIENT, name: 'BJ_LED_M' }, phone.cookie);
  assert.equal(response.status, 200);
  const strip = await response.json();
  assert.equal(strip.tag, 'L1'); assert.notEqual(strip.id, phone.record.id);
  assert.equal((await post('/strip/heartbeat', { id: strip.id, client: CLIENT }, other.cookie)).status, 403);
  assert.equal((await post('/strip/disconnect', { id: strip.id, client: CLIENT }, phone.cookie, 'http://foreign.example')).status, 403);
  const base = { playing: true, volume: 0.1, bass: 0.2, tracks: 1 };
  const stripPacket = { ...base, volume: 0.9, color: '#ff0000', palette: { low: '#110000', high: '#ff0000' } };
  const otherPacket = { ...base, volume: 0.3 };
  await writeFile(join(directory, 'next.tmp'), JSON.stringify({ ...base, devices: { [phone.record.id]: base, [other.record.id]: otherPacket, [strip.id]: stripPacket } }));
  await rename(join(directory, 'next.tmp'), join(directory, '.audio-state.json'));
  assert.deepEqual(await first('audio', value => value.playing), base);
  assert.deepEqual((await first('strips', value => value[strip.id]?.playing))[strip.id], stripPacket);
  assert.deepEqual(await second('audio', value => value.playing), otherPacket);
  assert.deepEqual(await second('strips'), {});
  const stopped = await first('strips', value => value[strip.id]?.playing === false);
  assert.equal(stopped[strip.id].color, '#110000');
  await post('/strip/disconnect', { id: strip.id, client: CLIENT }, phone.cookie);
  const devices = await (await fetch(url + '/devices', { signal })).json();
  assert.ok(devices.some(d => d.id === phone.record.id && d.connected));
  assert.ok(!devices.some(d => d.id === strip.id));
  assert.equal((await fetch(url + '/root-ca-key.pem', { signal })).status, 404);
});
