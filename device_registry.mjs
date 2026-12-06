import { randomBytes, randomUUID } from 'node:crypto';
import { readFileSync, writeFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';

export class DeviceError extends Error {
  constructor(message, status = 400) { super(message); this.status = status; }
}

export class DeviceRegistry {
  constructor(directory) {
    this.path = join(directory, '.device-registry.json');
    this.projectionPath = join(directory, '.connected-devices.json');
    this.controllerPath = join(directory, '.controller-devices.json');
    this.entries = new Map();
    this.tokens = new Map();
    this.controllers = new Map();
    this.connections = new Map();
    this.onChange = () => {};
    try {
      const records = JSON.parse(readFileSync(this.path, 'utf8'));
      if (!Array.isArray(records) || records.length > 132) throw new Error('Invalid device registry.');
      for (const record of records) {
        if (!record || typeof record.id !== 'string' || typeof record.tag !== 'string' || !['browser', 'controller'].includes(record.kind)) throw new Error('Invalid device registry.');
        if (record.kind === 'browser' && !/^[a-f0-9]{64}$/.test(record.token)) throw new Error('Invalid browser identity.');
        this.entries.set(record.id, record);
        if (record.token) this.tokens.set(record.token, record.id);
      }
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
    this.project();
  }

  atomic(path, value, mode) {
    const temporary = `${path}.${process.pid}.tmp`;
    writeFileSync(temporary, JSON.stringify(value), { encoding: 'utf8', mode });
    renameSync(temporary, path);
  }

  changed(persist = false) {
    if (persist) this.atomic(this.path, [...this.entries.values()], 0o600);
    this.project();
    this.onChange();
  }

  number(kind) {
    const prefix = kind === 'controller' ? 'c' : '';
    let number = this.devices().filter(d => d.kind === kind).length + 1;
    const tags = new Set([...this.entries.values()].map(d => d.tag.toLocaleLowerCase()));
    while (tags.has(prefix + number)) number++;
    return prefix + number;
  }

  get(token) { return this.entries.get(this.tokens.get(token)); }

  obtain(token) {
    const existing = this.get(token);
    if (existing) return existing;
    if ([...this.entries.values()].filter(d => d.kind === 'browser').length >= 128) throw new DeviceError('Device limit reached.', 503);
    const record = { id: randomUUID(), token: randomBytes(32).toString('hex'), tag: this.number('browser'), kind: 'browser' };
    this.entries.set(record.id, record);
    this.tokens.set(record.token, record.id);
    this.changed(true);
    return record;
  }

  attach(id) { this.connections.set(id, (this.connections.get(id) || 0) + 1); this.changed(); }
  detach(id) { this.connections.set(id, Math.max(0, (this.connections.get(id) || 0) - 1)); this.changed(); }

  public(record) {
    const controller = this.controllers.get(record.id);
    return { id: record.id, tag: record.tag, kind: record.kind,
      ...(record.kind === 'controller' ? { index: Number(record.id.split(':')[1]) } : {}),
      connected: record.kind === 'browser' ? (this.connections.get(record.id) || 0) > 0 : Boolean(controller),
      ...(controller ? { index: controller.index, led: controller.led, rumble: controller.rumble } : {}) };
  }

  devices() { return [...this.entries.values()].map(d => this.public(d)).filter(d => d.connected); }

  project() {
    const data = { devices: this.devices(), known: [...this.entries.values()].map(d => this.public(d)) };
    const serialized = JSON.stringify(data);
    if (serialized !== this.lastProjection) {
      this.atomic(this.projectionPath, data);
      this.lastProjection = serialized;
    }
  }

  rename(token, tag) {
    const record = this.get(token);
    if (!record) throw new DeviceError('Reconnect this page before editing its tag.', 401);
    if (typeof tag !== 'string') throw new DeviceError('Enter a device tag.');
    tag = tag.trim();
    if (!tag || [...tag].length > 24 || /[\x00-\x1f\x7f]/.test(tag)) throw new DeviceError('Use 1–24 characters without line breaks.');
    if (/^c\d+$/i.test(tag)) throw new DeviceError('Tags such as c1 are reserved for controllers.');
    if ([...this.entries.values()].some(d => d.id !== record.id && d.tag.toLocaleLowerCase() === tag.toLocaleLowerCase())) throw new DeviceError('That tag is already in use.', 409);
    record.tag = tag;
    this.changed(true);
    return record;
  }

  refreshControllers() {
    let active = [];
    try {
      const data = JSON.parse(readFileSync(this.controllerPath, 'utf8'));
      if (Number.isFinite(data.updated) && Math.abs(Date.now() - data.updated) < 3500 && Array.isArray(data.devices)) {
        active = data.devices.filter(d => Number.isInteger(d.index) && d.index >= 0 && d.index < 4 && d.id === `controller:${d.index}`).slice(0, 4);
      }
    } catch (error) { if (error.code !== 'ENOENT' && !(error instanceof SyntaxError)) throw error; }
    const next = new Map();
    let persist = false;
    for (const device of active) {
      if (!this.entries.has(device.id)) {
        const record = { id: device.id, tag: this.number('controller'), kind: 'controller' };
        this.entries.set(record.id, record);
        persist = true;
      }
      next.set(device.id, { id: device.id, index: device.index, led: Boolean(device.led), rumble: Boolean(device.rumble) });
    }
    if (persist || JSON.stringify([...next]) !== JSON.stringify([...this.controllers])) {
      this.controllers = next;
      this.changed(persist);
    }
  }
}
