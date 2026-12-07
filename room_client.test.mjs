import test from 'node:test';
import assert from 'node:assert/strict';
import { RoomClient, localRoom, readEvents } from './room_client.mjs';

test('closing a tab keeps its hosted identity in persistent browser storage', async () => {
  const descriptors = Object.fromEntries(['localStorage', 'sessionStorage'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  const values = new Map();
  const persistent = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) };
  const location = { origin: 'https://ui.example', hash: '#' + new URLSearchParams({ room: 'http://192.168.1.2:8000/' }) };
  const calls = [];
  try {
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: persistent });
    Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value: { getItem: () => null } });
    const first = new RoomClient({ location, fetcher: async (_url, options) => { calls.push(options); return Response.json({ id: 'phone', credential: 'b'.repeat(64) }); } });
    await first.register();
    const nextTab = new RoomClient({ location, fetcher: first.fetcher });
    assert.equal((await nextTab.register()).id, 'phone');
    assert.equal(calls[1].headers.Authorization, 'Bearer ' + 'b'.repeat(64));
  } finally {
    for (const key of Object.keys(descriptors)) {
      if (descriptors[key]) Object.defineProperty(globalThis, key, descriptors[key]);
      else delete globalThis[key];
    }
  }
});

test('local room identity survives a new visit when its cookie is missing', async () => {
  const values = new Map();
  const storage = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) };
  const credential = 'a'.repeat(64);
  const calls = [];
  const options = { location: { origin: 'http://192.168.1.2:8000', hash: '' }, storage,
    fetcher: async (_url, request) => { calls.push(request); return Response.json({ id: 'same-phone', credential }); } };
  await new RoomClient(options).register();
  await new RoomClient(options).register();
  assert.equal(calls[1].headers.Authorization, 'Bearer ' + credential);
});

test('the browser fetch function is called with its Window receiver', async () => {
  function browserFetch() {
    if (this !== globalThis) throw new TypeError("Failed to execute 'fetch' on 'Window': Illegal invocation");
    return Promise.resolve(Response.json({ id: 'phone' }));
  }
  const client = new RoomClient({ location: { origin: 'http://192.168.1.2:8000', hash: '' }, storage: null, fetcher: browserFetch });
  assert.equal((await client.register()).id, 'phone');
});

test('hosted client accepts only literal local HTTP rooms', () => {
  for (const address of ['192.168.1.2', '10.1.2.3', '172.16.0.2', '127.0.0.1']) assert.equal(localRoom(`http://${address}:8000/`), `http://${address}:8000`);
  for (const value of ['https://192.168.1.2/', 'http://example.com/', 'http://8.8.8.8/', 'http://192.168.1.2/other', 'http://user:pass@192.168.1.2/', 'http://192.168.1.2/?key=x']) assert.throws(() => localRoom(value));
});

test('hosted transport exchanges its fragment code and uses a private bearer with local-network fetch', async () => {
  const stored = new Map(), calls = [];
  const client = new RoomClient({
    location: { origin: 'https://ui.example', hash: '#' + new URLSearchParams({ room: 'http://192.168.1.2:8000/', code: 'one-time' }) },
    storage: { getItem: key => stored.get(key), setItem: (key, value) => stored.set(key, value) },
    fetcher: async (url, options) => {
      calls.push({ url, options });
      return Response.json(url.endsWith('/hosted/session') ? { device: { id: 'phone' }, token: 'private-device-token' } : { id: 'phone' });
    },
  });
  assert.deepEqual(await client.register(), { id: 'phone' });
  assert.equal(client.code, null);
  assert.equal(calls[0].options.body, JSON.stringify({ code: 'one-time' }));
  assert.equal(calls[1].options.headers.Authorization, 'Bearer private-device-token');
  for (const { url, options } of calls) {
    assert.ok(url.startsWith('http://192.168.1.2:8000/'));
    assert.equal(options.targetAddressSpace, 'local');
    assert.equal(options.credentials, 'omit');
    assert.ok(!url.includes('one-time') && !url.includes('private-device-token'));
  }
  assert.equal(stored.get(client.key), 'private-device-token');
});

test('streaming SSE handles split UTF-8, CRLF, multi-line events and comments', async () => {
  const bytes = new TextEncoder().encode(': ping\r\ndata: {"text":\r\ndata: "Olá"}\r\n\r\nevent: strips\ndata: {}\n\n');
  const stream = new ReadableStream({ start(controller) { for (const byte of bytes) controller.enqueue(Uint8Array.of(byte)); controller.close(); } });
  const received = [];
  await assert.rejects(readEvents(stream, (name, data) => received.push([name, JSON.parse(data)])), /closed/);
  assert.deepEqual(received, [['message', { text: 'Olá' }], ['strips', {}]]);
});
