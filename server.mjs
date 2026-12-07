import http from 'node:http';
import { BlockList, isIPv4 } from 'node:net';
import { readFileSync, writeFileSync, watch } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, basename, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { DeviceRegistry, DeviceError, MAX_DEVICES } from './device_registry.mjs';
import { HostedAccess } from './hosted_access.mjs';

// The editor supplies the host's detected LAN address and actual subnet.
export const host = process.env.AUDIO_ROUTER_HOST || '192.168.0.243';
export const port = Number(process.env.AUDIO_ROUTER_PORT ?? 8000);
const subnet = process.env.AUDIO_ROUTER_SUBNET || '192.168.0.0/24';
const [network, prefix] = subnet.split('/');
if (!isIPv4(host) || !isIPv4(network) || !/^\d+$/.test(prefix || '') || Number(prefix) > 32 || !Number.isInteger(port) || port < 0 || port > 65535) throw new Error('Invalid local network configuration.');
const allowed = new BlockList();
allowed.addSubnet(network, Number(prefix), 'ipv4');
if (!allowed.check(host, 'ipv4')) throw new Error('The host must belong to the allowed subnet.');

export function isAllowed(address) {
  return isIPv4(address ?? '') && allowed.check(address, 'ipv4');
}

export function validateState(value) {
  if (!value || typeof value.text !== 'string' || [...value.text].length > 10000 ||
      typeof value.background !== 'string' || !/^#[0-9a-f]{6}$/i.test(value.background)) {
    throw new Error('Settings require text up to 10,000 characters and a #RRGGBB color.');
  }
  const result = { text: value.text, background: value.background };
  if (value.background_high !== undefined) {
    if (typeof value.background_high !== 'string' || !/^#[0-9a-f]{6}$/i.test(value.background_high)) {
      throw new Error('The 100% color must be a #RRGGBB color.');
    }
    result.background_high = value.background_high;
  }
  if (value.reactive !== undefined) {
    const r = value.reactive;
    if (!r || !['off', 'volume', 'bass', 'beat'].includes(r.mode) ||
        !['volume', 'bass', 'beat'].includes(r.haptics) ||
        !Number.isFinite(r.sensitivity) || r.sensitivity < 0.2 || r.sensitivity > 5 ||
        !Number.isFinite(r.threshold) || r.threshold < 0.05 || r.threshold > 1 ||
        (r.signal_offset_ms !== undefined && (!Number.isInteger(r.signal_offset_ms) || Math.abs(r.signal_offset_ms) > 2000))) {
      throw new Error('Invalid audio reaction settings.');
    }
    const minimum = r.color_min ?? 0, maximum = r.color_max ?? 1;
    if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || minimum < 0 || maximum > 1 || maximum - minimum < 0.01 - 1e-9) throw new Error('Color thresholds must stay at least 1% apart.');
    result.reactive = { mode: r.mode, haptics: r.haptics, sensitivity: r.sensitivity, threshold: r.threshold, signal_offset_ms: r.signal_offset_ms ?? 0, color_min: minimum, color_max: maximum };
    for (const [key, limit, fallback] of [['color_smoothing_ms', 1000, 100], ['vibration_smoothing_ms', 500, 0]]) {
      const value = r[key] ?? fallback;
      if (!Number.isFinite(value) || value < 0 || value > limit) throw new Error('Invalid effect smoothing.');
      result.reactive[key] = value;
    }
    if (r.gain_stabilizer !== undefined && typeof r.gain_stabilizer !== 'boolean') throw new Error('Invalid gain stabilizer.');
    result.reactive.gain_stabilizer = r.gain_stabilizer ?? false;
  }
  if (value.led_strip !== undefined) {
    const { color_min: minimum, color_max: maximum } = value.led_strip || {};
    if (![minimum, maximum].every(Number.isFinite) || minimum < 0 || maximum > 1 || maximum - minimum < 0.01 - 1e-9) throw new Error('Invalid LED strip color range.');
    result.led_strip = { color_min: minimum, color_max: maximum };
  }
  return result;
}

export function validateAudio(value) {
  if (!value || ![value.volume, value.bass].every(n => Number.isFinite(n) && n >= 0 && n <= 1) ||
      typeof value.playing !== 'boolean' || !Number.isInteger(value.tracks) || value.tracks < 0 || value.tracks > 128) {
    throw new Error('Invalid audio levels.');
  }
  const result = { volume: value.volume, bass: value.bass, playing: value.playing, tracks: value.tracks };
  for (const key of ['color_playing', 'vibration_playing']) {
    if (value[key] !== undefined) {
      if (typeof value[key] !== 'boolean') throw new Error('Invalid effect playback state.');
      result[key] = value[key];
    }
  }
  for (const key of ['vibration_volume', 'vibration_bass', 'beat', 'color_level', 'vibration_level']) {
    if (value[key] !== undefined) {
      if (!Number.isFinite(value[key]) || value[key] < 0 || value[key] > 1) throw new Error('Invalid vibration level.');
      result[key] = value[key];
    }
  }
  if (value.color !== undefined) {
    if (typeof value.color !== 'string' || !/^#[0-9a-f]{6}$/i.test(value.color)) throw new Error('Invalid track color.');
    result.color = value.color;
  }
  if (value.palette !== undefined) {
    if (!value.palette || ![value.palette.low, value.palette.high].every(c => typeof c === 'string' && /^#[0-9a-f]{6}$/i.test(c))) throw new Error('Invalid track palette.');
    result.palette = { low: value.palette.low, high: value.palette.high };
  }
  return result;
}

async function jsonBody(request) {
  if ((request.headers['content-type'] || '').split(';')[0].trim() !== 'application/json') throw new DeviceError('Expected JSON.', 415);
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > 1024) throw new DeviceError('Request is too large.', 413);
    chunks.push(chunk);
  }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); }
  catch { throw new DeviceError('Invalid JSON.'); }
}

export function createServer({ statePath = process.env.AUDIO_ROUTER_DATA_DIR ? join(process.env.AUDIO_ROUTER_DATA_DIR, 'website-state.json') : fileURLToPath(new URL('./website-state.json', import.meta.url)),
  audioPath = join(dirname(statePath), '.audio-state.json'), hostedUrl } = {}) {
  const assets = new Map([
    ['/', [readFileSync(new URL('./index.html', import.meta.url)), 'text/html; charset=utf-8']],
    ['/app.js', [readFileSync(new URL('./app.js', import.meta.url)), 'text/javascript; charset=utf-8']],
    ['/style.css', [readFileSync(new URL('./style.css', import.meta.url)), 'text/css; charset=utf-8']],
    ['/reactive.mjs', [readFileSync(new URL('./reactive.mjs', import.meta.url)), 'text/javascript; charset=utf-8']],
    ['/room_client.mjs', [readFileSync(new URL('./room_client.mjs', import.meta.url)), 'text/javascript; charset=utf-8']],
    ['/strip_relay.mjs', [readFileSync(new URL('./strip_relay.mjs', import.meta.url)), 'text/javascript; charset=utf-8']],
  ]);
  assets.set('/index.html', assets.get('/'));
  function readState() {
    const bytes = readFileSync(statePath);
    if (bytes.length > 65536) throw new Error('Settings file is too large.');
    return validateState(JSON.parse(bytes.toString('utf8')));
  }
  let state = readState();
  const registry = new DeviceRegistry(dirname(statePath));
  const access = new HostedAccess(registry, hostedUrl);
  const viewers = new Set();
  const clients = new Map();
  const frame = () => `data: ${JSON.stringify(state)}\n\n`;
  const silence = previous => ({ volume: 0, bass: 0, playing: false, tracks: 0,
    ...(previous?.palette ? { palette: previous.palette, color: previous.palette.low } : {}) });
  let audio = silence();
  let deviceAudio = null;
  let lastAudio = 0;
  const audioFrame = id => `event: audio\ndata: ${JSON.stringify(deviceAudio === null ? audio : deviceAudio[id] || silence())}\n\n`;
  const stripsFrame = id => `event: strips\ndata: ${JSON.stringify(Object.fromEntries(registry.stripsFor(id).map(strip => [strip.id,
    deviceAudio === null ? audio : deviceAudio[strip.id] || silence()]))) }\n\n`;
  const deviceFrame = id => `event: device\ndata: ${JSON.stringify(registry.public(registry.entries.get(id)))}\n\n`;
  function broadcast(data) {
    for (const viewer of viewers) {
      if (viewer.writableLength > 65536) viewer.destroy();
      else viewer.write(data);
    }
  }
  function broadcastAudio() {
    for (const viewer of viewers) {
      if (viewer.writableLength > 65536) viewer.destroy();
      else {
        viewer.write(audioFrame(clients.get(viewer)));
        viewer.write(stripsFrame(clients.get(viewer)));
      }
    }
  }
  registry.onChange = () => {
    for (const viewer of viewers) viewer.write(deviceFrame(clients.get(viewer)));
    broadcast(`event: devices\ndata: ${JSON.stringify(registry.devices())}\n\n`);
    for (const viewer of viewers) viewer.write(stripsFrame(clients.get(viewer)));
  };
  registry.refreshControllers();
  let reloadTimer;
  let audioTimer;
  const watcher = watch(dirname(statePath), (_event, filename) => {
    if (filename?.toString() === basename(registry.controllerPath)) registry.refreshControllers();
    if (!filename || filename.toString() === basename(audioPath)) {
      clearTimeout(audioTimer);
      audioTimer = setTimeout(() => {
        try {
          const bytes = readFileSync(audioPath);
          if (bytes.length > 262144) throw new Error('Audio update too large.');
          const payload = JSON.parse(bytes.toString('utf8'));
          const nextAudio = validateAudio(payload);
          let nextDevices = null;
          if (payload.devices !== undefined) {
            if (!payload.devices || typeof payload.devices !== 'object' || Array.isArray(payload.devices) || Object.keys(payload.devices).length > MAX_DEVICES) throw new Error('Invalid device audio.');
            nextDevices = Object.create(null);
            for (const [id, packet] of Object.entries(payload.devices)) {
              if (!/^[a-f0-9-]{36}$/.test(id) && !/^controller:[0-3]$/.test(id) && !/^strip:[a-f0-9-]{36}$/.test(id)) throw new Error('Invalid destination.');
              nextDevices[id] = validateAudio(packet);
            }
          }
          audio = nextAudio;
          deviceAudio = nextDevices;
          lastAudio = Date.now();
          broadcastAudio();
        } catch (error) {
          if (error.code !== 'ENOENT') console.error(`Audio update ignored: ${error.message}`);
        }
      }, 5);
    }
    if (filename && filename.toString() !== basename(statePath)) return;
    clearTimeout(reloadTimer);
    reloadTimer = setTimeout(() => {
      try {
        const next = readState();
        if (JSON.stringify(next) === JSON.stringify(state)) return;
        state = next;
        broadcast(frame());
      } catch (error) {
        console.error(`Settings were not applied: ${error.message}`);
      }
    }, 30);
  });
  watcher.on('error', error => console.error(`Settings watcher: ${error.message}`));
  const heartbeat = setInterval(() => {
    broadcast(': keepalive\n\n');
  }, 15000);
  const staleAudio = setInterval(() => {
    if (lastAudio && Date.now() - lastAudio > 600) {
      audio = silence(audio);
      if (deviceAudio !== null) deviceAudio = Object.fromEntries(Object.entries(deviceAudio).map(([id, packet]) => [id, silence(packet)]));
      lastAudio = 0;
      broadcastAudio();
    }
  }, 250);
  const controllerPresence = setInterval(() => registry.refreshControllers(), 1000);
  const stripPresence = setInterval(() => registry.refreshStrips(), 1000);
  const handler = async (request, response) => {
    if (!isAllowed(request.socket.remoteAddress)) {
      response.writeHead(403).end();
      return;
    }
    const route = request.url;
    const scheme = request.socket.encrypted ? 'https' : 'http';
    const origin = `${scheme}://${request.headers.host}`;
    let hostname;
    try { hostname = new URL(origin).hostname; } catch { response.writeHead(400).end(); return; }
    if (hostname !== host && !(host === '127.0.0.1' && hostname === 'localhost')) { response.writeHead(403).end(); return; }
    let cross;
    try {
      cross = access.inspect(request, response, origin);
      if (response.writableEnded) return;
      if (route === '/hosted/link' && request.method === 'POST') {
        if (request.headers.origin !== origin) throw new DeviceError('Open this action from the local room.', 403);
        const body = await jsonBody(request);
        if (!body || Object.keys(body).length) throw new DeviceError('Unexpected connection fields.');
        const url = access.link(access.token(request, false), origin + '/');
        response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify({ url }));
        return;
      }
      if (route === '/hosted/session' && request.method === 'POST') {
        if (!cross) throw new DeviceError('Open this action from the hosted interface.', 403);
        const session = access.exchange(await jsonBody(request));
        response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify(session));
        return;
      }
    } catch (error) {
      response.writeHead(error.status || 500, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify({ error: error.status ? error.message : 'Could not connect the hosted interface.' }));
      return;
    }
    const token = access.token(request, cross);
    if (route === '/health' && request.method === 'GET') {
      const instance = createHash('sha256').update(dirname(statePath).replaceAll('\\', '/').toLowerCase()).digest('hex').slice(0, 24);
      response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify({ instance, stripRelay: 2, signalControls: 1, hostedUrl: access.url }));
      return;
    }
    if (route === '/devices' && request.method === 'GET') {
      response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify(registry.devices()));
      return;
    }
    if ((route === '/device' || route === '/device/tag') && request.method === 'POST') {
      try {
        if (!cross && request.headers.origin !== origin) throw new DeviceError('This action must come from this website.', 403);
        const body = await jsonBody(request);
        let record;
        if (route === '/device') {
          if (!body || Array.isArray(body) || Object.keys(body).length) throw new DeviceError('Unexpected registration fields.');
          record = registry.obtain(token);
          if (!cross) response.setHeader('Set-Cookie', `live_room_device=${record.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000`);
        } else {
          if (!body || Array.isArray(body) || Object.keys(body).length !== 1 || !Object.hasOwn(body, 'tag')) throw new DeviceError('Only your own tag can be edited.');
          record = registry.rename(token, body.tag);
        }
        response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify({ ...registry.public(record), ...(route === '/device' ? { credential: record.token } : {}) }));
      } catch (error) {
        response.writeHead(error.status || 500, { 'Content-Type': 'application/json' }).end(JSON.stringify({ error: error.status ? error.message : 'Could not update the device.' }));
      }
      return;
    }
    if (['/strip/connect', '/strip/heartbeat', '/strip/disconnect'].includes(route) && request.method === 'POST') {
      try {
        if (!cross && request.headers.origin !== origin) throw new DeviceError('This action must come from this website.', 403);
        const body = await jsonBody(request);
        const method = route === '/strip/connect' ? 'connectStrip' : route === '/strip/heartbeat' ? 'heartbeatStrip' : 'disconnectStrip';
        const strip = registry[method](token, body);
        response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify(strip));
      } catch (error) {
        response.writeHead(error.status || 500, { 'Content-Type': 'application/json' }).end(JSON.stringify({ error: error.status ? error.message : 'Could not update the LED relay.' }));
      }
      return;
    }
    if (!assets.has(route) && route !== '/state' && route !== '/events') {
      response.writeHead(404).end();
      return;
    }
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      response.writeHead(405, { Allow: 'GET, HEAD' }).end();
      return;
    }
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('X-Content-Type-Options', 'nosniff');
    if (route === '/events') {
      let record;
      try { record = registry.obtain(token); }
      catch (error) { response.writeHead(error.status || 500).end(); return; }
      if (!cross) response.setHeader('Set-Cookie', `live_room_device=${record.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000`);
      response.writeHead(200, { 'Content-Type': 'text/event-stream', Connection: 'keep-alive' });
      if (request.method === 'HEAD') return response.end();
      registry.attach(record.id);
      response.write(frame());
      response.write(deviceFrame(record.id));
      response.write(audioFrame(record.id));
      response.write(stripsFrame(record.id));
      viewers.add(response);
      clients.set(response, record.id);
      response.on('close', () => { viewers.delete(response); clients.delete(response); registry.detach(record.id); });
      return;
    }
    const [content, type] = route === '/state'
      ? [Buffer.from(JSON.stringify(state)), 'application/json; charset=utf-8']
      : assets.get(route);
    response.writeHead(200, {
      'Content-Type': type,
      'Content-Length': content.length,
      'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    });
    response.end(request.method === 'HEAD' ? undefined : content);
  };
  function configure(server) {
    server.on('connection', socket => {
      socket.setKeepAlive(true, 15000);
      if (!isAllowed(socket.remoteAddress)) socket.destroy();
    });
    server.requestTimeout = 10000;
    server.headersTimeout = 10000;
    return server;
  }
  const server = configure(http.createServer(handler));
  server.on('close', () => {
    watcher.close();
    clearTimeout(reloadTimer);
    clearTimeout(audioTimer);
    clearInterval(heartbeat);
    clearInterval(staleAudio);
    clearInterval(controllerPresence);
    clearInterval(stripPresence);
  });
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const server = createServer();
  server.on('error', error => {
    console.error(`Could not start the local website: ${error.message}`);
    process.exitCode = 1;
  });
  server.listen(port, host, async () => {
    const ready = { host, port: server.address().port, subnet };
    if (process.env.AUDIO_ROUTER_DATA_DIR) writeFileSync(join(process.env.AUDIO_ROUTER_DATA_DIR, '.server-ready.json'), JSON.stringify(ready));
    console.log(`Audio Router is available at http://${host}:${ready.port}`);
    console.log(`Access is limited to ${subnet}. Stop with Ctrl+C.`);
  });
}
