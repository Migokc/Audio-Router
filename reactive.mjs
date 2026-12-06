export const defaults = { mode: 'volume', haptics: 'bass', sensitivity: 1.5, threshold: 0.45, signal_offset_ms: 0, color_min: 0, color_max: 1 };
export const clamp = value => Math.max(0, Math.min(1, value));

export function reaction(audio, settings = defaults) {
  if (!audio.playing || audio.color_playing === false || settings.mode === 'off') return 0;
  const input = clamp(audio[settings.mode] * settings.sensitivity);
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
    const strength = clamp((audio[`vibration_${settings.haptics}`] ?? audio[settings.haptics]) * settings.sensitivity);
    if (strength < settings.threshold || now - this.lastPulse < 180) return false;
    this.lastPulse = now;
    this.vibrate(Math.round(20 + strength * 40));
    return true;
  }
}
