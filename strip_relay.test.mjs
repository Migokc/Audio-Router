import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import { LatestColorWriter, StripRelay, STRIP_SERVICE, STRIP_CHARACTERISTIC, rgbPacket } from './strip_relay.mjs';

test('slow BLE writes keep only the newest color and never overlap', async () => {
  let now = 0, release;
  const writes = [];
  const characteristic = { writeValueWithoutResponse(packet) {
    writes.push([...packet]);
    return writes.length === 1 ? new Promise(resolve => { release = resolve; }) : Promise.resolve();
  } };
  const writer = new LatestColorWriter(characteristic, error => { throw error; }, () => now);
  writer.offer([255, 0, 0]);
  now = 20; writer.offer([0, 255, 0]);
  now = 100; writer.offer([0, 0, 255]);
  assert.equal(writes.length, 1);
  release(); await setImmediate();
  assert.deepEqual(writes, [[...rgbPacket([255, 0, 0])], [...rgbPacket([0, 0, 255])]]);
  now = 200; writer.offer([0, 0, 255]); await setImmediate();
  assert.equal(writes.length, 2);
  writer.close(); writer.offer([255, 255, 255]);
  assert.equal(writes.length, 2);
});

test('BLE rejection closes the writer instead of building a delayed queue', async () => {
  let error;
  const writer = new LatestColorWriter({ writeValueWithoutResponse: () => Promise.reject(new Error('Disconnected')) }, value => { error = value; });
  writer.offer([0, 0, 0]); await setImmediate();
  assert.equal(error.message, 'Disconnected');
  assert.equal(writer.closed, true);
});

test('browser relay discovers the captured interface, registers a separate strip, and relays only its own color', async () => {
  let now = 0;
  const calls = [], writes = [];
  const device = new EventTarget(); device.id = 'browser-private-key';
  device.gatt = { connected: false, disconnect() { this.connected = false; }, async connect() {
    this.connected = true;
    return { async getPrimaryService(uuid) {
      assert.equal(uuid, STRIP_SERVICE);
      return { async getCharacteristic(uuid) {
        assert.equal(uuid, STRIP_CHARACTERISTIC);
        return { properties: { writeWithoutResponse: true }, writeValueWithoutResponse: async packet => { writes.push([...packet]); } };
      } };
    } };
  } };
  const id = 'strip:11111111-1111-4111-8111-111111111111';
  const relay = new StripRelay({ now: () => now, client: '22222222-2222-4222-8222-222222222222',
    bluetooth: { async requestDevice(options) { assert.deepEqual(options.filters, [{ name: 'BJ_LED_M' }]); return device; } },
    api: async (path, body) => { calls.push({ path, body }); return { id, kind: 'strip', tag: 'L1' }; } });
  const record = await relay.connect();
  assert.equal(record.tag, 'L1');
  assert.equal(calls[0].path, '/strip/connect');
  assert.equal(calls[0].body.key, device.id);
  const settings = { mode: 'volume', sensitivity: 1, color_min: 0, color_max: 1 };
  for (let index = 0; index < 20; index++) {
    now += 100;
    relay.setPackets({ [id]: { playing: true, volume: 1, bass: 0, color: '#ff0000' }, phone: { playing: true, color: '#00ff00' } });
    relay.render(now, settings, '#000000', '#0000ff', { color_min: 0.2, color_max: 0.6 });
    await setImmediate();
  }
  assert.deepEqual(writes.at(-1), [...rgbPacket([255, 0, 0])]);
  assert.deepEqual(settings, { mode: 'volume', sensitivity: 1, color_min: 0, color_max: 1 });
  await relay.heartbeat();
  assert.equal(calls.at(-1).path, '/strip/heartbeat');
  await relay.disconnect(id);
  assert.equal(calls.at(-1).path, '/strip/disconnect');
  assert.equal(relay.channels.size, 0);
  assert.equal(device.gatt.connected, false);
});
