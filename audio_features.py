"""Signal measurements shared by the player and the LAN controller."""
import math
import time
from collections import deque
from functools import lru_cache
import numpy as np


@lru_cache(maxsize=32)
def _analysis_plan(length, sample_rate):
    window = np.hanning(length)
    frequencies = np.fft.rfftfreq(length, 1 / sample_rate)
    weights = np.full(len(frequencies), 2.0)
    weights[0] = 1
    if length % 2 == 0:
        weights[-1] = 1
    return window, weights, (frequencies >= 40) & (frequencies <= 180), [(frequencies >= low) & (frequencies < high) for low, high in ((20, 60), (60, 250))]


def measure_features(block, sample_rate):
    """One FFT for volume, website bass, and both controller motors."""
    samples = np.asarray(block, dtype=np.float64)
    if samples.ndim == 1:
        samples = samples[:, None]
    if len(samples) < 2 or sample_rate <= 0:
        return 0.0, 0.0, (0.0, 0.0)
    window, weights, bass_band, motor_bands = _analysis_plan(len(samples), sample_rate)
    magnitude = np.abs(np.fft.rfft(samples * window[:, None], axis=0))
    volume = float(np.sqrt(np.mean(samples * samples)))
    power = magnitude[bass_band] ** 2
    bass = float(np.sqrt(np.mean(np.sum(power * weights[bass_band, None], axis=0)) / (len(samples) * np.sum(window ** 2))))
    left = right = 0.0
    for band, lw, rw, gain in zip(motor_bands, (1, 0.9), (0, 0.05), (10, 8)):
        values = magnitude[band]
        rms = float(np.sqrt(np.mean(values ** 2))) / (len(samples) / 2) if values.size else 0
        level = float(np.tanh(rms * gain))
        left += level * lw
        right += level * rw
    return volume, bass, (left, right)


def measure_block(block, sample_rate):
    """Return RMS loudness and 40–180 Hz RMS, preserving stereo energy."""
    samples = np.asarray(block, dtype=np.float64)
    if samples.ndim == 1:
        samples = samples[:, None]
    if len(samples) < 2 or sample_rate <= 0:
        return 0.0, 0.0
    volume = float(np.sqrt(np.mean(samples * samples)))
    window = np.hanning(len(samples))
    spectrum = np.fft.rfft(samples * window[:, None], axis=0)
    frequencies = np.fft.rfftfreq(len(samples), 1 / sample_rate)
    power = np.abs(spectrum) ** 2
    weights = np.full(len(frequencies), 2.0)
    weights[0] = 1
    if len(samples) % 2 == 0:
        weights[-1] = 1
    band = (frequencies >= 40) & (frequencies <= 180)
    bass_power = np.sum(power[band] * weights[band, None], axis=0)
    bass = float(np.sqrt(np.mean(bass_power) / (len(samples) * np.sum(window ** 2))))
    return volume, bass


def measure_rumble(block, sample_rate):
    """Adapt V7's actual sub-bass/bass bands and left/right motor weights."""
    samples = np.asarray(block, dtype=np.float64)
    if samples.ndim == 1:
        samples = samples[:, None]
    if len(samples) < 2:
        return 0.0, 0.0
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))[:, None], axis=0))
    frequencies = np.fft.rfftfreq(len(samples), 1 / sample_rate)
    left = right = 0.0
    for low, high, lw, rw, gain in [(20, 60, 1.0, 0.0, 10.0), (60, 250, 0.9, 0.05, 8.0)]:
        band = spectrum[(frequencies >= low) & (frequencies < high)]
        rms = float(np.sqrt(np.mean(band ** 2))) / (len(samples) / 2) if band.size else 0
        level = float(np.tanh(rms * gain))
        left += level * lw
        right += level * rw
    return left, right


def combine_levels(readings, now=None):
    """Combine fresh playing tracks; ignore stopped, paused and stale blocks."""
    now = time.monotonic() if now is None else now
    active = [(v, b) for v, b, timestamp, state in readings
              if state == 'playing' and 0 <= now - timestamp < 0.4]
    def level(index):
        rms = math.sqrt(sum(values[index] ** 2 for values in active))
        # Soft response helps quiet music without letting tiny noise drive effects.
        return min(1.0, math.sqrt(max(0.0, rms - 0.003) * 2))
    return {'volume': level(0), 'bass': level(1), 'playing': bool(active), 'tracks': len(active)}


def route_levels(readings, now=None):
    """Each effect receives energy only from tracks assigned to that purpose."""
    now = time.monotonic() if now is None else now
    fresh = [r for r in readings if r['state'] == 'playing' and 0 <= now - r['time'] < 0.4]
    def for_purpose(purpose):
        return [r for r in fresh if purpose in r['purposes']]
    def levels(purpose):
        return combine_levels([(r['volume'], r['bass'], r['time'], r['state']) for r in for_purpose(purpose)], now)
    colors, vibration = levels('color'), levels('vibration')
    rumble = for_purpose('rumble')
    return {
        'volume': colors['volume'], 'bass': colors['bass'],
        'playing': bool(fresh), 'tracks': len(fresh), 'color_playing': colors['playing'],
        'vibration_volume': vibration['volume'], 'vibration_bass': vibration['bass'],
        'vibration_playing': vibration['playing'], 'rumble_playing': bool(rumble),
        'rumble_left': math.sqrt(sum(r['rumble_left'] ** 2 for r in rumble)),
        'rumble_right': math.sqrt(sum(r['rumble_right'] ** 2 for r in rumble)),
    }


def remap_color(level, minimum=0.0, maximum=1.0):
    if not 0 <= minimum < maximum <= 1 or maximum - minimum < 0.01 - 1e-9:
        raise ValueError('Min and Max color thresholds must stay at least 1% apart.')
    return max(0.0, min(1.0, (level - minimum) / (maximum - minimum)))


def color_response(metrics, settings):
    if not metrics['playing'] or not metrics.get('color_playing', metrics['playing']) or settings['mode'] == 'off':
        return 0.0
    level = min(1.0, metrics.get(settings['mode'], 0) * settings['sensitivity'])
    return remap_color(level, settings.get('color_min', 0), settings.get('color_max', 1))


def signal_block(audio, position, size, sample_rate, volume, offset_ms):
    """Negative offset analyzes future samples, without changing speaker audio."""
    advance = round(max(0, -offset_ms) * sample_rate / 1000)
    start = position + advance
    return audio[start:start + size] * volume


class SignalDelay:
    """Delay outgoing measurements; discard queued data when transport stops."""
    def __init__(self):
        self.history = deque()
        self.offset = None
        self.output = self.silence()

    @staticmethod
    def silence():
        return {'volume': 0.0, 'bass': 0.0, 'playing': False, 'tracks': 0}

    def apply(self, metrics, offset_ms, now):
        if offset_ms != self.offset or not metrics['playing']:
            self.history.clear()
            self.output = self.silence()
            self.offset = offset_ms
        if offset_ms <= 0 or not metrics['playing']:
            return dict(metrics)
        self.history.append((now, dict(metrics)))
        while self.history and self.history[0][0] <= now - offset_ms / 1000 + 1e-9:
            _, self.output = self.history.popleft()
        return dict(self.output)
