import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, rename, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { createServer, host, isAllowed, validateState, validateAudio } from './server.mjs';
import { Haptics, defaults, reaction, blendColor, remapColor, smoothingAmount, renderMeters } from './reactive.mjs';

test('all three website meters show their own levels and clear missing or stale beats', () => {
  const meters = Object.fromEntries(['volume', 'bass', 'beat'].map(name => [name, {bar: {style: {}}, value: {}}]));
  renderMeters({volume: 0.2, bass: 0.4, beat: 0.75}, meters);
  assert.equal(meters.volume.bar.style.transform, 'scaleX(0.2)');
  assert.equal(meters.bass.value.textContent, '40%');
  assert.equal(meters.beat.bar.style.transform, 'scaleX(0.75)');
  assert.equal(meters.beat.value.textContent, '75%');
  renderMeters({volume: 0, bass: 0}, meters);
  assert.equal(meters.beat.bar.style.transform, 'scaleX(0)');
  assert.equal(meters.beat.value.textContent, '00%');
});

test('access is restricted to the current Wi-Fi subnet', () => {
  assert.equal(isAllowed(host), true);
  const [network, bits] = (process.env.AUDIO_ROUTER_SUBNET || '192.168.0.0/24').split('/');
  const integer = network.split('.').reduce((value, part) => ((value << 8) | Number(part)) >>> 0, 0);
  const mask = Number(bits) === 0 ? 0 : (0xffffffff << (32 - Number(bits))) >>> 0;
  const first = (integer & mask) >>> 0, last = (first | ~mask) >>> 0;
  const address = value => [24, 16, 8, 0].map(shift => (value >>> shift) & 255).join('.');
  assert.equal(isAllowed(address(first)), true);
  assert.equal(isAllowed(address(last)), true);
  if (last < 0xffffffff) assert.equal(isAllowed(address(last + 1)), false);
  else if (first > 0) assert.equal(isAllowed(address(first - 1)), false);
  for (const address of ['8.8.8.8', '1.1.1.1', '::1', '::ffff:' + host, '', undefined]) {
    assert.equal(isAllowed(address), false, `must deny ${address}`);
  }
});

test('track-selected beat and vibration survive validation and override legacy global choices', () => {
  const settings = { ...defaults, mode: 'bass', haptics: 'bass', sensitivity: 1 };
  const packet = validateAudio({ volume: 0.9, bass: 0.8, beat: 0.2, color_level: 0.2, vibration_level: 0.7, playing: true, tracks: 1 });
  assert.equal(reaction(packet, settings), 0.2);
  const pulses = [], haptics = new Haptics(value => pulses.push(value));
  haptics.setEnabled(true); assert.equal(haptics.update(packet, settings, 0, true), true);
  assert.equal(pulses[0], 48);
  assert.equal(smoothingAmount(16, 0), 1);
  assert.ok(smoothingAmount(16, 500) < smoothingAmount(16, 50));
  for (const change of [{ color_smoothing_ms: -1 }, { vibration_smoothing_ms: 501 }, { gain_stabilizer: 1 }]) {
    assert.throws(() => validateState({ text: '', background: '#000000', reactive: { ...settings, ...change } }));
  }
  for (const key of ['beat', 'color_level', 'vibration_level']) assert.throws(() => validateAudio({ ...packet, [key]: Infinity }));
});

test('invalid local settings are rejected before being broadcast', () => {
  for (const state of [null, {}, { text: 123, background: '#ffffff' },
    { text: 'x'.repeat(10001), background: '#ffffff' },
    { text: 'hello', background: 'url(https://example.com)' }]) {
    assert.throws(() => validateState(state));
  }
});

test('audio settings and levels cannot inject invalid browser values', () => {
  assert.deepEqual(validateAudio({ volume: 0.4, bass: 0.7, playing: true, tracks: 2 }),
    { volume: 0.4, bass: 0.7, playing: true, tracks: 2 });
  for (const value of [null, {}, { volume: NaN, bass: 0, playing: true, tracks: 1 },
    { volume: 3, bass: 0, playing: true, tracks: 1 }]) assert.throws(() => validateAudio(value));
  assert.throws(() => validateState({ text: '', background: '#ffffff',
    reactive: { mode: 'bad', sensitivity: 2, haptics: 'bass', threshold: 0.3 } }));
});

test('selected gradient reaches both endpoints and rejects invalid high colors', () => {
  assert.equal(blendColor('#ff0000', '#00ff00', 0), 'rgb(255, 0, 0)');
  assert.equal(blendColor('#ff0000', '#00ff00', 1), 'rgb(0, 255, 0)');
  assert.equal(blendColor('#000000', '#ffffff', 0.5), 'rgb(128, 128, 128)');
  assert.throws(() => validateState({ text: '', background: '#ffffff', background_high: 'purple' }));
  assert.equal(validateState({ text: '', background: '#ffffff', background_high: '#ff5500' }).background_high, '#ff5500');
});

test('color range rescales independently of routed phone vibration', () => {
  assert.ok(Math.abs(remapColor(0.4, 0.2, 0.6) - 0.5) < 1e-9);
  const settings = { ...defaults, sensitivity: 1, color_min: 0.2, color_max: 0.6 };
  assert.ok(Math.abs(reaction({ playing: true, volume: 0.4 }, settings) - 0.5) < 1e-9);
  assert.equal(reaction({ playing: true, color_playing: false, volume: 1 }, settings), 0);
  const pulses = [];
  const haptics = new Haptics(duration => pulses.push(duration));
  haptics.setEnabled(true);
  const packet = { playing: true, tracks: 2, color_playing: false, volume: 0, bass: 0, vibration_playing: true, vibration_bass: 0.8, vibration_volume: 0.9 };
  assert.equal(haptics.update(packet, settings, 0, true), true);
  assert.equal(haptics.update({ ...packet, vibration_playing: false, bass: 1 }, settings, 200, true), false);
  assert.equal(pulses.length, 1);
  assert.equal(validateAudio(packet).vibration_bass, 0.8);
  assert.throws(() => validateAudio({ ...packet, tracks: 1, vibration_bass: 2 }));
  for (const range of [[0.5, 0.5], [0.8, 0.2]]) {
    assert.throws(() => validateState({ text: '', background: '#000000', reactive: { ...settings, color_min: range[0], color_max: range[1] } }));
  }
});

test('phone pulses require opt-in, visible playback, threshold and a cooldown', () => {
  const pulses = [];
  const haptics = new Haptics(duration => pulses.push(duration));
  const audio = { volume: 0.7, bass: 0.8, playing: true };
  assert.equal(haptics.update(audio, defaults, 0, true), false);
  haptics.setEnabled(true);
  assert.equal(haptics.update(audio, defaults, 0, true), true);
  assert.equal(haptics.update(audio, defaults, 50, true), false);
  assert.equal(haptics.update(audio, defaults, 200, false), false);
  assert.equal(haptics.update({ ...audio, playing: false }, defaults, 200, true), false);
  assert.equal(haptics.update({ ...audio, bass: 0 }, defaults, 200, true), false);
  assert.equal(haptics.update(audio, defaults, 200, true), true);
  haptics.setEnabled(false);
  assert.deepEqual(pulses, [60, 60, 0]);
  assert.equal(reaction(audio, { ...defaults, mode: 'off' }), 0);
});

test('local edits reach two viewers and reconnecting viewers; files stay private', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'hello-live-'));
  const statePath = join(directory, 'website-state.json');
  const initial = { text: 'Hello World!', background: '#ffffff' };
  await writeFile(statePath, JSON.stringify(initial));
  const server = createServer({ statePath });
  const controller = new AbortController();
  t.after(async () => {
    controller.abort();
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
    await rm(directory, { recursive: true, force: true });
  });
  server.listen(0, host);
  await once(server, 'listening');
  const url = `http://${host}:${server.address().port}`;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
  async function viewer() {
    const response = await fetch(`${url}/events`, { signal });
    assert.equal(response.status, 200);
    assert.match(response.headers.get('content-type'), /text\/event-stream/);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    return async function nextState() {
      for (;;) {
        const end = buffer.indexOf('\n\n');
        if (end >= 0) {
          const frame = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          if (frame.startsWith('data: ')) return JSON.parse(frame.slice(6));
        } else {
          const chunk = await reader.read();
          assert.equal(chunk.done, false);
          buffer += decoder.decode(chunk.value, { stream: true });
        }
      }
    };
  }
  const first = await viewer();
  const second = await viewer();
  assert.deepEqual(await first(), initial);
  assert.deepEqual(await second(), initial);
  const updated = { text: '<script>literal text</script>\nNew line 🌎', background: '#123456', background_high: '#fedcba' };
  await writeFile(`${statePath}.tmp`, JSON.stringify(updated));
  await rename(`${statePath}.tmp`, statePath);
  assert.deepEqual(await first(), updated);
  assert.deepEqual(await second(), updated);
  const reconnected = await viewer();
  assert.deepEqual(await reconnected(), updated);
  const audioClient = await fetch(`${url}/events`, { signal });
  const audioReader = audioClient.body.getReader();
  const decoder = new TextDecoder();
  let audioBuffer = '';
  const metrics = { volume: 0.4, bass: 0.6, playing: true, tracks: 2, color_playing: true, vibration_playing: true, vibration_volume: 0.9, vibration_bass: 0.8 };
  await writeFile(join(directory, '.audio-state.json.tmp'), JSON.stringify(metrics));
  await rename(join(directory, '.audio-state.json.tmp'), join(directory, '.audio-state.json'));
  while (!audioBuffer.includes('event: audio\n')) {
    const chunk = await audioReader.read();
    assert.equal(chunk.done, false);
    audioBuffer += decoder.decode(chunk.value);
  }
  const audioFrame = audioBuffer.split('\n\n').find(frame => frame.startsWith('event: audio\n') && frame.includes('"playing":true'));
  if (!audioFrame) {
    // The initial audio snapshot can arrive before the file update.
    while (!audioBuffer.includes('"playing":true')) {
      const chunk = await audioReader.read();
      assert.equal(chunk.done, false);
      audioBuffer += decoder.decode(chunk.value);
    }
  }
  assert.ok(audioBuffer.includes(JSON.stringify(metrics)));
  assert.equal((await fetch(`${url}/state`, { method: 'POST', signal })).status, 405);
  assert.equal((await fetch(`${url}/website-state.json`, { signal })).status, 404);
  assert.equal((await fetch(`${url}/editor.py`, { signal })).status, 404);
});
