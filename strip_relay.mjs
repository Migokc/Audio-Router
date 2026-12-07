import { defaults, reaction, blendColor, smoothingAmount } from './reactive.mjs';

export const STRIP_SERVICE = '0000eea0-0000-1000-8000-00805f9b34fb';
export const STRIP_CHARACTERISTIC = '0000ee01-0000-1000-8000-00805f9b34fb';

export function rgbPacket(values) {
  if (!Array.isArray(values) || values.length !== 3 || values.some(v => !Number.isFinite(v) || v < 0 || v > 255)) throw new Error('Invalid strip RGB color.');
  // Eight-byte frame verified in this strip's successful MohuanLED capture.
  return Uint8Array.of(0x69, 0x96, 0x05, 0x02, ...values.map(Math.round), 0x7f);
}

function deadline(promise, ms, message) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(message)), ms);
    promise.then(value => { clearTimeout(timer); resolve(value); }, error => { clearTimeout(timer); reject(error); });
  });
}

export class LatestColorWriter {
  constructor(characteristic, onError, now = () => performance.now()) {
    this.characteristic = characteristic;
    this.onError = onError;
    this.now = now;
    this.lastWrite = -Infinity;
    this.lastSent = null;
    this.pending = null;
    this.busy = false;
    this.closed = false;
  }
  offer(rgb) {
    if (this.closed) return;
    this.pending = rgbPacket(rgb);
    this.pump();
  }
  async pump() {
    if (this.closed || this.busy || !this.pending || this.now() - this.lastWrite < 50) return;
    const packet = this.pending;
    this.pending = null;
    const key = Array.from(packet).join(',');
    if (key === this.lastSent) return;
    this.busy = true;
    this.lastWrite = this.now();
    try {
      await deadline(this.characteristic.writeValueWithoutResponse(packet), 3000, 'LED strip write timed out.');
      this.lastSent = key;
    } catch (error) { this.closed = true; this.onError(error); }
    finally { this.busy = false; this.pump(); }
  }
  close() { this.closed = true; this.pending = null; }
}

async function request(path, body) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body), keepalive: true, signal: AbortSignal.timeout(5000) });
  const result = await response.json();
  if (!response.ok) { const error = new Error(result.error || 'The room did not accept the LED relay.'); error.status = response.status; throw error; }
  return result;
}

function components(color) { return color.slice(1).match(/../g).map(value => parseInt(value, 16)); }

export class StripRelay {
  constructor({ bluetooth = globalThis.navigator?.bluetooth, api = request, now = () => performance.now(), onChange = () => {}, onError = () => {}, client = null } = {}) {
    this.bluetooth = bluetooth;
    this.api = api;
    this.now = now;
    this.onChange = onChange;
    this.onError = onError;
    this.client = client;
    this.channels = new Map();
    this.packets = {};
    this.lastPackets = -Infinity;
    this.heartbeatBusy = false;
  }

  async connect() {
    // requestDevice runs immediately in the user's click handler.
    const device = await this.bluetooth.requestDevice({ filters: [{ name: 'BJ_LED_M' }], optionalServices: [STRIP_SERVICE] });
    const existing = [...this.channels.values()].find(channel => channel.device.id === device.id);
    if (existing) return existing.record;
    this.client ??= crypto.randomUUID();
    let channel, disconnected = false;
    const onDisconnect = () => { disconnected = true; if (channel) this.disconnect(channel.record.id); };
    device.addEventListener('gattserverdisconnected', onDisconnect, { once: true });
    try {
      const server = await deadline(device.gatt.connect(), 65000, 'Bluetooth connection timed out. Close MohuanLED and try again.');
      const service = await deadline(server.getPrimaryService(STRIP_SERVICE), 15000, 'LED strip service discovery timed out.');
      const characteristic = await deadline(service.getCharacteristic(STRIP_CHARACTERISTIC), 10000, 'LED strip color channel timed out.');
      if (!characteristic.properties.writeWithoutResponse) throw new Error('This strip does not support the tested color protocol.');
      const record = await this.api('/strip/connect', { key: device.id, name: 'BJ_LED_M', client: this.client });
      channel = { record, device, display: null, lastRender: this.now(), onDisconnect,
        writer: new LatestColorWriter(characteristic, error => { this.onError(error); this.disconnect(record.id); }, this.now) };
      this.channels.set(record.id, channel);
      if (disconnected || !device.gatt.connected) { await this.disconnect(record.id); throw new Error('Strip disconnected during setup.'); }
      this.onChange();
      return record;
    } catch (error) {
      device.removeEventListener('gattserverdisconnected', onDisconnect);
      device.gatt.disconnect();
      throw error;
    }
  }

  async disconnect(id) {
    const channel = this.channels.get(id);
    if (!channel) return;
    this.channels.delete(id);
    channel.writer.close();
    channel.device.removeEventListener('gattserverdisconnected', channel.onDisconnect);
    channel.device.gatt.disconnect();
    this.onChange();
    try { await this.api('/strip/disconnect', { id, client: this.client }); } catch { /* The server lease also expires. */ }
  }

  async heartbeat() {
    if (this.heartbeatBusy) return;
    this.heartbeatBusy = true;
    try {
      for (const [id, channel] of this.channels) {
        try { channel.record = await this.api('/strip/heartbeat', { id, client: this.client }); }
        catch (error) {
          if ([401, 403, 409].includes(error.status)) await this.disconnect(id);
          this.onError(error);
        }
      }
    } finally { this.heartbeatBusy = false; }
  }

  setPackets(packets) { this.packets = packets; this.lastPackets = this.now(); }

  render(now, settings, low, high, range = {}) {
    const reactive = { ...defaults, ...settings, color_min: range.color_min ?? 0, color_max: range.color_max ?? 1 };
    for (const [id, channel] of this.channels) {
      const incoming = this.packets[id];
      if (incoming) channel.lastPacket = incoming;
      const packet = incoming || { playing: false, volume: 0, bass: 0, tracks: 0,
        ...(channel.lastPacket?.palette ? { palette: channel.lastPacket.palette, color: channel.lastPacket.palette.low } : {}) };
      const palette = packet.palette || { low, high };
      const current = now - this.lastPackets < 650 ? packet : { playing: false, volume: 0, bass: 0, color: palette.low };
      const goal = current.color ? components(current.color) : blendColor(palette.low, palette.high, reaction(current, reactive)).match(/\d+/g).map(Number);
      const smoothing = smoothingAmount(Math.min(100, Math.max(0, now - channel.lastRender)), reactive.color_smoothing_ms);
      channel.lastRender = now;
      channel.display ??= components(palette.low);
      channel.display = channel.display.map((value, index) => value + (goal[index] - value) * smoothing);
      channel.writer.offer(channel.display);
    }
  }
}

export function stripControls({ button, status, list, api, client }) {
  let busy = false;
  const relay = new StripRelay({ api, onChange: show, onError: error => { status.textContent = error.message; } });
  function show() {
    list.replaceChildren();
    for (const [id, channel] of relay.channels) {
      const row = document.createElement('div'); row.className = 'strip-device';
      const label = document.createElement('span'); label.textContent = `${channel.record.tag} · BJ_LED_M`;
      const disconnect = document.createElement('button'); disconnect.className = 'secondary'; disconnect.type = 'button'; disconnect.textContent = 'Disconnect';
      disconnect.addEventListener('click', () => relay.disconnect(id));
      row.append(label, disconnect); list.append(row);
    }
    status.textContent = relay.channels.size ? `${relay.channels.size} LED strip${relay.channels.size === 1 ? '' : 's'} connected. Keep this page visible.` : 'Pair a BJ_LED_M strip to relay its own color signal.';
    button.textContent = relay.channels.size ? 'Connect another LED strip' : 'Connect LED strip';
  }
  button.addEventListener('click', async () => {
    if (busy) return;
    if (!window.isSecureContext) {
      busy = true; button.disabled = true;
      try {
        const link = await api('/hosted/link', {});
        window.location.assign(link.url);
      } catch (error) { status.textContent = error.message; }
      finally { busy = false; button.disabled = false; }
      return;
    }
    if (!navigator.bluetooth) { status.textContent = 'Bluetooth pairing needs Chrome on Android. Phone visuals still work here.'; return; }
    if (!client.connected) { status.textContent = 'Connect to the PC first, then pair the strip.'; return; }
    busy = true; button.disabled = true;
    status.textContent = 'Choose BJ_LED_M. Initial connection can take about 30 seconds.';
    try { const record = await relay.connect(); status.textContent = `${record.tag} connected · the phone stays active too.`; }
    catch (error) { status.textContent = error.name === 'NotFoundError' ? 'No strip selected.' : error.message; }
    finally { busy = false; button.disabled = false; }
  });
  const timer = setInterval(() => relay.heartbeat(), 1500);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) relay.heartbeat(); });
  window.addEventListener('pagehide', () => { clearInterval(timer); for (const id of relay.channels.keys()) relay.disconnect(id); });
  show();
  return relay;
}
