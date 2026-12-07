import { randomBytes } from 'node:crypto';
import { DeviceError } from './device_registry.mjs';

export const HOSTED_URL = process.env.AUDIO_ROUTER_WEB_URL || 'https://migokc.github.io/Audio-Router/';
const routes = new Set(['/hosted/session', '/device', '/device/tag', '/events', '/strip/connect', '/strip/heartbeat', '/strip/disconnect']);

export function cookieToken(request) {
  return (request.headers.cookie || '').split(';').map(s => s.trim()).find(s => s.startsWith('live_room_device='))?.slice(17);
}

export class HostedAccess {
  constructor(registry, hostedUrl = HOSTED_URL, now = Date.now) {
    this.registry = registry;
    this.now = now;
    const url = new URL(hostedUrl);
    if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname))) || url.username || url.password || url.search || url.hash) throw new Error('The hosted interface needs a trusted HTTPS URL.');
    this.url = url.href;
    this.origin = url.origin;
    this.codes = new Map();
  }

  // Only this explicitly configured UI origin can make cross-origin API calls.
  inspect(request, response, localOrigin) {
    const origin = request.headers.origin;
    const cross = Boolean(origin && origin !== localOrigin);
    if (!cross) return false;
    if (origin !== this.origin || !routes.has(request.url)) throw new DeviceError('This website cannot access the room.', 403);
    response.setHeader('Access-Control-Allow-Origin', this.origin);
    response.setHeader('Vary', 'Origin');
    response.setHeader('Cache-Control', 'no-store');
    if (request.method === 'OPTIONS') {
      const method = request.headers['access-control-request-method'];
      const headers = (request.headers['access-control-request-headers'] || '').toLowerCase().split(',').map(s => s.trim()).filter(Boolean);
      if (!['GET', 'POST'].includes(method) || headers.some(h => !['authorization', 'content-type'].includes(h))) throw new DeviceError('Unsupported cross-origin request.', 403);
      response.setHeader('Access-Control-Allow-Methods', 'GET, POST');
      response.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type');
      response.setHeader('Access-Control-Allow-Private-Network', 'true');
      response.writeHead(204).end();
    } else if (request.url !== '/hosted/session' && !this.registry.get(this.token(request, true))) {
      throw new DeviceError('Open Connect LED strip from the local room again.', 401);
    }
    return true;
  }

  token(request, cross) {
    const bearer = /^Bearer ([a-f0-9]{64})$/.exec(request.headers.authorization || '')?.[1];
    return cross ? bearer : this.registry.get(bearer) ? bearer : cookieToken(request);
  }

  link(token, room) {
    const record = this.registry.get(token);
    if (!record) throw new DeviceError('Reconnect the local room first.', 401);
    for (const [code, entry] of this.codes) if (entry.expires <= this.now()) this.codes.delete(code);
    if (this.codes.size >= 128) throw new DeviceError('Too many pending connections. Try again in two minutes.', 429);
    const code = randomBytes(32).toString('hex');
    this.codes.set(code, { id: record.id, expires: this.now() + 120000 });
    // Fragments are never included in requests to the public hosting service.
    return this.url + '#' + new URLSearchParams({ room, code });
  }

  exchange(body) {
    if (!body || Object.keys(body).length !== 1 || typeof body.code !== 'string') throw new DeviceError('Invalid room connection.');
    const entry = this.codes.get(body.code);
    this.codes.delete(body.code);
    if (!entry || entry.expires <= this.now()) throw new DeviceError('This connection link expired. Open Connect LED strip in the local room again.', 401);
    const record = this.registry.entries.get(entry.id);
    return { device: this.registry.public(record), token: record.token };
  }
}
