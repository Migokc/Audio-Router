import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DeviceRegistry } from './device_registry.mjs';

const CLIENT = '11111111-1111-4111-8111-111111111111';
const OTHER_CLIENT = '22222222-2222-4222-8222-222222222222';

test('strips keep independent L identities, reconnect with the same tag, and expire without taking the phone offline', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-strips-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  let now = 1000;
  const registry = new DeviceRegistry(directory, () => now);
  const phone = registry.obtain(); registry.attach(phone.id);
  const body = { key: 'browser-local-bluetooth-key', name: 'BJ_LED_M', client: CLIENT };
  const strip = registry.connectStrip(phone.token, body);
  assert.equal(strip.tag, 'L1');
  assert.notEqual(strip.id, phone.id);
  assert.deepEqual(registry.devices().map(d => d.kind), ['browser', 'strip']);
  assert.equal(registry.stripsFor(phone.id)[0].id, strip.id);
  const projection = await readFile(registry.projectionPath, 'utf8');
  for (const secret of [phone.token, body.key, CLIENT, 'owner']) assert.ok(!projection.includes(secret));
  registry.disconnectStrip(phone.token, { id: strip.id, client: CLIENT });
  assert.equal(registry.devices().length, 1);
  assert.equal(registry.connectStrip(phone.token, body).id, strip.id);
  now += 11000; registry.refreshStrips();
  assert.deepEqual(registry.devices().map(d => d.id), [phone.id]);
  registry.heartbeatStrip(phone.token, { id: strip.id, client: CLIENT });
  assert.equal(registry.devices().length, 2);
  const restarted = new DeviceRegistry(directory, () => now);
  restarted.attach(phone.id);
  assert.equal(restarted.connectStrip(phone.token, body).tag, 'L1');
});

test('one browser cannot hijack, heartbeat, detach, or receive another phone’s strips', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-strip-auth-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const registry = new DeviceRegistry(directory);
  const owner = registry.obtain(), other = registry.obtain();
  registry.attach(owner.id); registry.attach(other.id);
  const strip = registry.connectStrip(owner.token, { key: 'key', name: 'BJ_LED_M', client: CLIENT });
  for (const method of ['heartbeatStrip', 'disconnectStrip']) {
    assert.throws(() => registry[method](other.token, { id: strip.id, client: CLIENT }), e => e.status === 403);
  }
  assert.deepEqual(registry.stripsFor(other.id), []);
  assert.throws(() => registry.connectStrip(owner.token, { key: 'key', name: 'BJ_LED_M', client: OTHER_CLIENT }), e => e.status === 409);
  assert.throws(() => registry.connectStrip(undefined, { key: 'x', name: 'BJ_LED_M', client: CLIENT }), e => e.status === 401);
  assert.throws(() => registry.connectStrip(owner.token, { key: 'x', name: 'unrelated device', client: CLIENT }));
  assert.throws(() => registry.rename(other.token, 'L99'));
  registry.detach(owner.id);
  assert.equal(registry.devices().filter(d => d.kind === 'strip').length, 0);
});

test('saved lowercase controller tags migrate to uppercase C without changing destination identities', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'room-C-tags-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(join(directory, '.device-registry.json'), JSON.stringify([{ id: 'controller:2', kind: 'controller', tag: 'c1' }]));
  const registry = new DeviceRegistry(directory);
  assert.equal(registry.entries.get('controller:2').tag, 'C1');
  assert.equal(JSON.parse(await readFile(registry.path, 'utf8'))[0].tag, 'C1');
});
