export const defaults = { mode: 'volume', haptics: 'bass', sensitivity: 1.5, threshold: 0.45, signal_offset_ms: 0, color_min: 0, color_max: 1, color_smoothing_ms: 100, vibration_smoothing_ms: 0, gain_stabilizer: false };
export const clamp = value => Math.max(0, Math.min(1, value));
export const smoothingAmount = (elapsed, milliseconds = 100) => milliseconds <= 0 ? 1 : 1 - Math.exp(-Math.max(0, elapsed) / milliseconds);

export function renderMeters(audio, meters) {
  for (const name of ['volume', 'bass', 'beat']) {
    const level = clamp(Number.isFinite(audio[name]) ? audio[name] : 0);
    meters[name].bar.style.transform = `scaleX(${level})`;
    meters[name].value.textContent = `${Math.round(level * 100).toString().padStart(2, '0')}%`;
  }
}

export function reaction(audio, settings = defaults) {
  if (!audio.playing || audio.color_playing === false || settings.mode === 'off') return 0;
  const input = clamp((audio.color_level ?? audio[settings.mode] ?? 0) * settings.sensitivity);
  return remapColor(input, settings.color_min ?? 0, settings.color_max ?? 1);
}

export function remapColor(input, minimum = 0, maximum = 1) {
  if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || minimum < 0 || maximum > 1 || maximum - minimum < 0.01 - 1e-9) throw new Error('Invalid color input range');
  return clamp((input - minimum) / (maximum - minimum));
}

export function blendColor(base, target, amount) {
  const from = base.slice(1).match(/../g).map(value => parseInt(value, 16));
  const to = target.slice(1).match(/../g).map(value => parseInt(value, 16));
  return `rgb(${from.map((value, index) => Math.round(value + (to[index] - value) * clamp(amount))).join(', ')})`;
}

export class Haptics {
  constructor(vibrate) {
    this.vibrate = vibrate;
    this.enabled = false;
    this.lastPulse = -Infinity;
  }
  setEnabled(enabled) {
    this.enabled = enabled;
    if (!enabled) this.vibrate(0);
  }
  update(audio, settings, now, visible) {
    if (!this.enabled || !visible || !audio.playing || audio.vibration_playing === false) return false;
    const strength = clamp((audio.vibration_level ?? audio[`vibration_${settings.haptics}`] ?? audio[settings.haptics] ?? 0) * settings.sensitivity);
    if (strength < settings.threshold || now - this.lastPulse < 180) return false;
    this.lastPulse = now;
    this.vibrate(Math.round(20 + strength * 40));
    return true;
  }
}
