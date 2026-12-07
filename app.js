import { defaults, reaction, blendColor, Haptics, clamp, smoothingAmount } from './reactive.mjs';
import { RoomClient } from './room_client.mjs';
import { stripControls } from './strip_relay.mjs';

const client = new RoomClient({ hosted: document.documentElement.dataset.hosted === 'true' });
// Remove the one-time code from history and any copied URL immediately.
if (client.hosted && client.room) history.replaceState(null, '', location.pathname + location.search + '#' + new URLSearchParams({ room: client.room + '/' }));
const connectButton = document.getElementById('connect-room');
connectButton.hidden = !client.hosted;
const stage = document.getElementById('stage');
const message = document.getElementById('message');
const connection = document.getElementById('connection');
const playback = document.getElementById('playback');
const hapticButton = document.getElementById('haptics');
const hapticStatus = document.getElementById('haptic-status');
const fullscreenButton = document.getElementById('fullscreen');
const volumeMeter = document.getElementById('volume-meter');
const bassMeter = document.getElementById('bass-meter');
const volumeValue = document.getElementById('volume-value');
const bassValue = document.getElementById('bass-value');
const tagForm = document.getElementById('device-tag-form');
const tagInput = document.getElementById('device-tag');
const tagSave = document.getElementById('save-device-tag');
const tagStatus = document.getElementById('device-tag-status');
let settings = { ...defaults };
let background = '#1a1a24';
let backgroundHigh = '#ffffff';
let audio = { volume: 0, bass: 0, playing: false, tracks: 0 };
let lastAudio = 0;
let visual = 0;
let previousFrame = 0;
let displayColor = [26, 26, 36];
let lastPalette = '';
let stripRange = { color_min: 0, color_max: 1 };
const strips = stripControls({ button: document.getElementById('connect-strip'), status: document.getElementById('strip-status'),
  list: document.getElementById('strip-devices'), api: (path, body) => client.post(path, body), client });
const supportsVibration = typeof navigator.vibrate === 'function';
const haptics = new Haptics(duration => supportsVibration && navigator.vibrate(duration));

if (!supportsVibration) {
  hapticButton.disabled = true;
  hapticButton.textContent = 'Vibration unavailable';
  hapticStatus.textContent = 'This browser does not support vibration. Live visuals still work.';
}
hapticButton.addEventListener('click', () => {
  haptics.setEnabled(!haptics.enabled);
  hapticButton.setAttribute('aria-pressed', String(haptics.enabled));
  hapticButton.textContent = haptics.enabled ? 'Disable vibration' : 'Enable vibration';
  hapticStatus.textContent = haptics.enabled ? `Vibration on · following ${settings.haptics}. Keep this page visible.` : 'Vibration off on this device.';
  if (haptics.enabled && !navigator.vibrate(35)) {
    haptics.setEnabled(false);
    hapticButton.setAttribute('aria-pressed', 'false');
    hapticButton.textContent = 'Enable vibration';
    hapticStatus.textContent = 'Your device declined vibration. Visuals will continue.';
  }
});
if (!document.documentElement.requestFullscreen) fullscreenButton.hidden = true;
fullscreenButton.addEventListener('click', async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch { fullscreenButton.textContent = 'Fullscreen unavailable'; }
});
document.addEventListener('fullscreenchange', () => {
  fullscreenButton.textContent = document.fullscreenElement ? 'Exit fullscreen' : 'Fullscreen';
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden && supportsVibration) navigator.vibrate(0);
});

function showDevice(device) {
  if (document.activeElement !== tagInput) tagInput.value = device.tag;
  tagInput.disabled = tagSave.disabled = false;
}

tagForm.addEventListener('submit', async event => {
  event.preventDefault();
  tagSave.disabled = true;
  try {
    const result = await client.post('/device/tag', { tag: tagInput.value });
    tagInput.value = result.tag;
    tagStatus.textContent = 'Tag saved';
    tagStatus.classList.remove('error');
  } catch (error) {
    tagStatus.textContent = error.message;
    tagStatus.classList.add('error');
  } finally { tagSave.disabled = false; }
});

let connecting = false;
async function connectDevice() {
  if (connecting) return;
  connecting = true; connectButton.disabled = true;
  try {
    showDevice(await client.register()); tagStatus.textContent = '';
    client.start({
      onOpen() {
        connection.textContent = 'LIVE · LOCAL'; connection.classList.add('connected');
        connectButton.hidden = true;
      },
      onError(error) {
        connection.textContent = 'RECONNECTING'; connection.classList.remove('connected');
        audio.playing = false; audio.color_playing = false; audio.color = audio.palette?.low;
        if (supportsVibration) navigator.vibrate(0);
        tagStatus.textContent = error.message;
        if (client.hosted) connectButton.hidden = false;
      },
      onEvent(name, data) {
        const value = JSON.parse(data);
        if (name === 'message') {
          message.textContent = value.text; background = value.background;
          backgroundHigh = value.background_high ?? '#ffffff';
          settings = { ...defaults, ...value.reactive };
          stripRange = value.led_strip || { color_min: 0, color_max: 1 };
          if (haptics.enabled) hapticStatus.textContent = `Vibration on · following ${settings.haptics}. Keep this page visible.`;
        } else if (name === 'audio') { audio = value; lastAudio = performance.now(); }
        else if (name === 'device') showDevice(value);
        else if (name === 'strips') strips.setPackets(value);
      },
    });
  } catch (error) {
    tagStatus.textContent = error.message + (client.hosted ? ' Keep the PC app open, use the same Wi-Fi, and allow local network access in Chrome.' : '');
    tagStatus.classList.add('error');
    if (!client.hosted) setTimeout(connectDevice, 3000);
  } finally { connecting = false; connectButton.disabled = false; }
}
connectButton.addEventListener('click', connectDevice);
if (!client.hosted) connectDevice();
window.addEventListener('pagehide', () => client.stop());

function render(now) {
  const elapsed = Math.min(100, now - previousFrame || 16);
  previousFrame = now;
  const current = now - lastAudio < 650 ? audio : { volume: 0, bass: 0, playing: false, tracks: 0,
    ...(audio.palette ? { palette: audio.palette, color: audio.palette.low } : {}) };
  const target = reaction(current, settings);
  const smoothing = smoothingAmount(elapsed, settings.color_smoothing_ms);
  visual += (target - visual) * smoothing;
  stage.style.setProperty('--energy', visual.toFixed(3));
  const palette = current.palette || { low: background, high: backgroundHigh };
  const key = palette.low + palette.high;
  if (key !== lastPalette) {
    stage.style.setProperty('--low-color', palette.low);
    stage.style.setProperty('--high-color', palette.high);
    lastPalette = key;
  }
  const destination = current.color
    ? current.color.slice(1).match(/../g).map(value => parseInt(value, 16))
    : blendColor(palette.low, palette.high, target).match(/\d+/g).map(Number);
  displayColor = displayColor.map((value, index) => value + (destination[index] - value) * smoothing);
  const color = `rgb(${displayColor.map(Math.round).join(', ')})`;
  stage.style.backgroundColor = color;
  stage.style.setProperty('--signal-color', color);
  volumeMeter.style.transform = `scaleX(${clamp(current.volume)})`;
  bassMeter.style.transform = `scaleX(${clamp(current.bass)})`;
  volumeValue.textContent = `${Math.round(current.volume * 100).toString().padStart(2, '0')}%`;
  bassValue.textContent = `${Math.round(current.bass * 100).toString().padStart(2, '0')}%`;
  playback.textContent = current.playing ? (current.tracks ? `${current.tracks} TRACK${current.tracks === 1 ? '' : 'S'} PLAYING` : 'TEST PULSE') : 'WAITING FOR AUDIO';
  haptics.update(current, settings, now, !document.hidden);
  strips.render(now, settings, background, backgroundHigh, stripRange);
  requestAnimationFrame(render);
}
requestAnimationFrame(render);
