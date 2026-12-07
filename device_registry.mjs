import { randomBytes, randomUUID } from 'node:crypto';
import { readFileSync, writeFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';

export const MAX_DEVICES = 164; // 128 viewers, four controllers, 32 strips.
const UUID = /^[a-f0-9-]{36}$/;

export class DeviceError extends Error {
  constructor(message, status = 400) { super(message); this.status = status; }
}

export class DeviceRegistry {
  constructor(directory, now = Date.now) {
    this.now = now;
    this.path = join(directory, '.device-registry.json');
    this.projectionPath = join(directory, '.connected-devices.json');
    this.controllerPath = join(directory, '.controller-devices.json');
    this.entries = new Map();
    this.tokens = new Map();
    this.controllers = new Map();
    this.connections = new Map();
    this.reservations = new Map();
    this.strips = new Map();
    this.onChange = () => {};
    try {
      const records = JSON.parse(readFileSync(this.path, 'utf8'));
      if (!Array.isArray(records) || records.length > MAX_DEVICES) throw new Error('Invalid device registry.');
      let migrated = false;
      for (const record of records) {
        if (!record || typeof record.id !== 'string' || typeof record.tag !== 'string' || !['browser', 'controller', 'strip'].includes(record.kind)) throw new Error('Invalid device registry.');
        if (record.kind === 'browser' && !/^[a-f0-9]{64}$/.test(record.token)) throw new Error('Invalid browser identity.');
        if (record.kind === 'strip' && (!UUID.test(record.owner) || typeof record.key !== 'string' || !/^strip:[a-f0-9-]{36}$/.test(record.id))) throw new Error('Invalid strip identity.');
        if (record.kind === 'controller' && /^c\d+$/i.test(record.tag) && !record.tag.startsWith('C')) {
          record.tag = 'C' + record.tag.slice(1);
          migrated = true;
        }
        this.entries.set(record.id, record);
        if (record.token) this.tokens.set(record.token, record.id);
      }
      if (migrated) this.atomic(this.path, [...this.entries.values()], 0o600);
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
    const prefix = kind === 'controller' ? 'C' : kind === 'strip' ? 'L' : '';
    let number = 1;
    const tags = new Set([...this.entries.values()].filter(d => kind !== 'browser' || this.busy(d.id)).map(d => d.tag.toLocaleLowerCase()));
    while (tags.has((prefix + number).toLowerCase())) number++;
    return prefix + number;
  }

  busy(id) { return (this.connections.get(id) || 0) > 0 || (this.reservations.get(id) || 0) > this.now(); }

  claimNumber(tag, except) {
    for (const other of this.entries.values()) {
      if (other.id === except || other.tag !== tag) continue;
      if (other.kind !== 'browser' || this.busy(other.id)) throw new DeviceError('That tag is already in use.', 409);
      // Keep the UUID, token and strip ownership; only the unused label moves.
      let label = `Offline ${tag}`, suffix = 2;
      while ([...this.entries.values()].some(d => d.tag.toLowerCase() === label.toLowerCase())) label = `Offline ${tag} (${suffix++})`;
      other.tag = label; other.reclaimed = true;
    }
  }

  get(token) { return this.entries.get(this.tokens.get(token)); }

  obtain(token) {
    const existing = this.get(token);
    if (existing) {
      if (existing.reclaimed) {
        existing.tag = this.number('browser'); this.claimNumber(existing.tag, existing.id);
        delete existing.reclaimed; this.changed(true);
      }
      this.reservations.set(existing.id, this.now() + 10000);
      return existing;
    }
    if ([...this.entries.values()].filter(d => d.kind === 'browser').length >= 128) throw new DeviceError('Device limit reached.', 503);
    const record = { id: randomUUID(), token: randomBytes(32).toString('hex'), tag: this.number('browser'), kind: 'browser' };
    this.claimNumber(record.tag, record.id);
    this.entries.set(record.id, record);
    this.tokens.set(record.token, record.id);
    this.reservations.set(record.id, this.now() + 10000);
    this.changed(true);
    return record;
  }

  attach(id) {
    const record = this.entries.get(id);
    // A slow tab may arrive after its registration reservation expired.
    if (record.kind === 'browser' && (record.reclaimed || [...this.entries.values()].some(d => d.id !== id && d.tag === record.tag && this.busy(d.id)))) {
      record.tag = this.number('browser'); this.claimNumber(record.tag, id); delete record.reclaimed;
      this.changed(true);
    }
    this.connections.set(id, (this.connections.get(id) || 0) + 1); this.changed();
  }
  detach(id) {
    this.connections.set(id, Math.max(0, (this.connections.get(id) || 0) - 1));
    if (!this.connections.get(id)) {
      this.reservations.delete(id);
      for (const [stripId] of this.strips) if (this.entries.get(stripId)?.owner === id) this.strips.delete(stripId);
    }
    this.changed();
  }

  public(record) {
    const controller = this.controllers.get(record.id);
    const strip = this.strips.get(record.id);
    return { id: record.id, tag: record.tag, kind: record.kind,
      ...(record.kind === 'controller' ? { index: Number(record.id.split(':')[1]) } : {}),
      connected: record.kind === 'browser' ? (this.connections.get(record.id) || 0) > 0
        : record.kind === 'strip' ? Boolean(strip && strip.expires > this.now() && this.connections.get(record.owner)) : Boolean(controller),
      ...(record.kind === 'strip' ? { name: record.name } : {}),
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
    if (/^[cl]\d+$/i.test(tag)) throw new DeviceError('C and L number tags are reserved for controllers and LED strips.');
    if (/^[1-9]\d*$/.test(tag)) this.claimNumber(tag, record.id);
    else if ([...this.entries.values()].some(d => d.id !== record.id && d.tag.toLocaleLowerCase() === tag.toLocaleLowerCase())) throw new DeviceError('That tag is already in use.', 409);
    record.tag = tag;
    delete record.reclaimed;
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

  browser(token) {
    const owner = this.get(token);
    if (!owner || owner.kind !== 'browser') throw new DeviceError('Reconnect this page before pairing a strip.', 401);
    return owner;
  }

  connectStrip(token, body) {
    const owner = this.browser(token);
    if (!body || Array.isArray(body) || Object.keys(body).sort().join() !== 'client,key,name' ||
        body.name !== 'BJ_LED_M' || typeof body.key !== 'string' || !/^[\x21-\x7e]{1,256}$/.test(body.key) || !UUID.test(body.client)) {
      throw new DeviceError('Invalid LED strip registration.');
    }
    let record = [...this.entries.values()].find(d => d.kind === 'strip' && d.owner === owner.id && d.key === body.key);
    let persist = false;
    if (!record) {
      if ([...this.entries.values()].filter(d => d.kind === 'strip').length >= 32) throw new DeviceError('LED strip limit reached.', 503);
      record = { id: `strip:${randomUUID()}`, tag: this.number('strip'), kind: 'strip', owner: owner.id, key: body.key, name: body.name };
      this.entries.set(record.id, record);
      persist = true;
    }
    const active = this.strips.get(record.id);
    if (active && active.expires > this.now() && active.client !== body.client) throw new DeviceError('This strip is already connected in another tab.', 409);
    this.strips.set(record.id, { client: body.client, expires: this.now() + 10000 });
    this.changed(persist);
    return this.public(record);
  }

  ownedStrip(token, body) {
    const owner = this.browser(token);
    if (!body || Array.isArray(body) || Object.keys(body).sort().join() !== 'client,id' || typeof body.id !== 'string' || !UUID.test(body.client)) throw new DeviceError('Invalid LED strip session.');
    const record = this.entries.get(body.id);
    if (!record || record.kind !== 'strip' || record.owner !== owner.id) throw new DeviceError('This strip belongs to another relay.', 403);
    const active = this.strips.get(record.id);
    if (active && active.expires > this.now() && active.client !== body.client) throw new DeviceError('This strip is connected in another tab.', 409);
    return record;
  }

  heartbeatStrip(token, body) {
    const record = this.ownedStrip(token, body);
    const wasConnected = this.public(record).connected;
    this.strips.set(record.id, { client: body.client, expires: this.now() + 10000 });
    if (!wasConnected) this.changed();
    return this.public(record);
  }

  disconnectStrip(token, body) {
    const record = this.ownedStrip(token, body);
    this.strips.delete(record.id);
    this.changed();
    return this.public(record);
  }

  refreshStrips() {
    let changed = false;
    for (const [id, lease] of this.strips) {
      if (lease.expires <= this.now()) { this.strips.delete(id); changed = true; }
    }
    if (changed) this.changed();
  }

  stripsFor(owner) {
    return [...this.entries.values()].filter(d => d.kind === 'strip' && d.owner === owner && this.public(d).connected).map(d => this.public(d));
  }
}
