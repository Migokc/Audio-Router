export function localRoom(value) {
  const url = new URL(value);
  const parts = url.hostname.split('.').map(Number);
  const privateIp = parts.length === 4 && parts.every((v, i) => Number.isInteger(v) && v >= 0 && v < 256 && String(v) === url.hostname.split('.')[i]) &&
    (parts[0] === 10 || (parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31) || (parts[0] === 192 && parts[1] === 168) || (parts[0] === 169 && parts[1] === 254) || parts[0] === 127);
  if (url.protocol !== 'http:' || !privateIp || url.username || url.password || url.pathname !== '/' || url.search || url.hash) throw new Error('Open this page using Connect LED strip in your PC’s local room.');
  return url.origin;
}

// Incremental SSE decoding keeps split UTF-8, CRLF and multi-line events intact.
export async function readEvents(body, dispatch, signal) {
  const reader = body.getReader(), decoder = new TextDecoder();
  let buffer = '', event = 'message', data = [];
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error('The PC connection closed.');
      buffer += decoder.decode(value, { stream: true });
      if (buffer.length > 262144) throw new Error('Invalid room stream.');
      let end;
      while ((end = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, end).replace(/\r$/, ''); buffer = buffer.slice(end + 1);
        if (!line) {
          if (data.length) dispatch(event, data.join('\n'));
          event = 'message'; data = [];
        } else if (line.startsWith('event:')) event = line.slice(6).trim();
        else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
      }
      if (signal?.aborted) return;
    }
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
}

export class RoomClient {
  constructor({ location = globalThis.location, storage, fetcher = globalThis.fetch, hosted = false } = {}) {
    const params = new URLSearchParams(location.hash.slice(1));
    this.hosted = hosted || params.has('room');
    this.room = this.hosted ? (params.has('room') ? localRoom(params.get('room')) : null) : location.origin;
    this.code = params.get('code');
    this.fetcher = fetcher.bind(globalThis);
    this.key = 'audio-router:' + this.room;
    try {
      this.storage = storage === undefined ? globalThis.localStorage : storage;
      this.token = this.storage?.getItem(this.key) || null;
      if (!this.token && this.hosted) {
        try { this.token = globalThis.sessionStorage?.getItem(this.key) || null; } catch { /* Storage can be disabled. */ }
        if (this.token) this.storage?.setItem(this.key, this.token);
      }
    } catch { this.storage = null; this.token = null; }
    this.connected = false;
  }

  async request(path, body, options = {}) {
    const response = await this.fetcher(this.room + path, {
      method: body === undefined ? 'GET' : 'POST', credentials: this.hosted ? 'omit' : 'same-origin',
      ...(this.hosted ? { mode: 'cors', targetAddressSpace: 'local' } : {}),
      headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(this.token ? { Authorization: 'Bearer ' + this.token } : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      signal: AbortSignal.timeout(10000), ...options,
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      const error = new Error(result.error || 'Could not connect to the PC.'); error.status = response.status; throw error;
    }
    return response;
  }

  async post(path, body) { return (await this.request(path, body)).json(); }

  async register() {
    if (!this.room) throw new Error('Open this page using Connect LED strip in your PC’s local room.');
    if (this.hosted && this.code) {
      const session = await this.post('/hosted/session', { code: this.code });
      this.token = session.token; this.code = null;
      try { this.storage.setItem(this.key, this.token); } catch { /* This tab can still connect without storage. */ }
    }
    const device = await this.post('/device', {});
    if (device.credential) {
      this.token = device.credential;
      try { this.storage.setItem(this.key, this.token); } catch { /* Cookie or current tab still works. */ }
      delete device.credential;
    }
    return device;
  }

  start({ onEvent, onOpen, onError }) {
    this.stop();
    this.abort = new AbortController();
    const signal = this.abort.signal;
    const run = async () => {
      let delay = 1000;
      while (!signal.aborted) {
        try {
          const response = await this.request('/events', undefined, { signal });
          this.connected = true; onOpen(); delay = 1000;
          await readEvents(response.body, onEvent, signal);
        } catch (error) {
          this.connected = false;
          if (signal.aborted) break;
          onError(error);
          if (error.status === 401 || error.status === 403) break;
        }
        await new Promise(resolve => {
          const done = () => { clearTimeout(timer); signal.removeEventListener('abort', done); resolve(); };
          const timer = setTimeout(done, delay); signal.addEventListener('abort', done, { once: true });
        });
        delay = Math.min(10000, delay * 2);
      }
    };
    this.running = run();
  }

  stop() { this.abort?.abort(); this.connected = false; }
}
