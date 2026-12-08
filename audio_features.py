"""Signal measurements shared by the player and the LAN controller."""
import math
import time
from collections import deque
from functools import lru_cache
import numpy as np
from signal_controls import feature_level


@lru_cache(maxsize=32)
def _beat_plan(frames, sample_rate):
    """Log-frequency triangular filters, merging unresolved low-frequency bins."""
    frequencies = np.fft.rfftfreq(frames, 1 / sample_rate)
    high = min(16000, sample_rate / 2)
    edges = 27.5 * 2 ** (np.arange(max(0, 24 * np.log2(high / 27.5)) + 1) / 24)
    bins = np.unique(np.rint(edges * frames / sample_rate).astype(int))
    bins = bins[bins < len(frequencies)]
    indices, weights, offsets = [], [], []
    count = 0
    for left, center, right in zip(bins[:-2], bins[1:-1], bins[2:]):
        positions = np.arange(left + 1, right)
        offsets.append(count)
        indices.extend(positions)
        weights.extend(np.minimum((positions - left) / (center - left),
                                  (right - positions) / (right - center)))
        count += len(positions)
    centers = frequencies[bins[1:-1]]
    bands = tuple((centers >= low) & (centers < high) for low, high in
                  ((27.5, 180), (180, 2500), (2500, 16001)))
    return np.asarray(indices, dtype=int), np.asarray(weights), np.asarray(offsets, dtype=int), bands


class BeatDetector:
    """Causal SuperFlux-inspired drum onsets using the shared analysis FFT.

    Frequency-neighborhood maxima reject moving tonal peaks. Band-local robust
    thresholds and relative spectral contrast keep bass movement from masking
    upper percussion. This is an onset detector, not a tempo/beat-grid tracker.
    See docs/beat-detection.md for the adaptation and reference.
    """
    def __init__(self):
        self.threshold, self.interval, self.decay = 0.015, 0.09, 0.09
        self.reset()

    def reset(self):
        self.previous = None
        self.signature = None
        self.history = deque(maxlen=256)
        self.peak = np.full(3, 0.04)
        self.value = 0.0
        self.last_time = None
        self.last_hit = -math.inf

    def update(self, magnitude, sample_rate, frames, now=None):
        now = time.monotonic() if now is None else now
        signature = (sample_rate, frames)
        if self.signature != signature:
            self.reset()
            self.signature = signature
        elapsed = max(0.001, min(0.2, now - self.last_time)) if self.last_time is not None else frames / sample_rate
        self.last_time = now
        indices, weights, offsets, bands = _beat_plan(frames, sample_rate)
        energy = np.mean(magnitude, axis=1) / max(1, frames / 2)
        self.value *= math.exp(-elapsed / self.decay)
        if not len(offsets):
            return self.value
        # Pool power before compression to reduce FFT-bin scalloping. Frequency
        # smoothing is causal: it needs no additional audio or future frame.
        # Sparse triangular projection: each FFT bin contributes to at most two
        # filters. Avoid a dense BLAS product and its thread-scheduling overhead.
        filtered = np.add.reduceat((energy[indices] ** 2) * weights, offsets)
        filtered = np.convolve(filtered, np.ones(min(3, len(filtered))), mode='same')
        spectrum = np.log1p(np.sqrt(filtered) * 50)
        onset = np.zeros(3)
        contrast = np.zeros(3)
        if self.previous is not None:
            reference = np.maximum.reduce((self.previous,
                np.r_[self.previous[0], self.previous[:-1]],
                np.r_[self.previous[1:], self.previous[-1]]))
            positive = np.maximum(0, spectrum - reference)
            for index, band in enumerate(bands):
                if np.any(band):
                    onset[index] = np.sqrt(np.mean(positive[band] ** 2))
                    contrast[index] = np.sqrt(np.mean(spectrum[band] ** 2))
        self.previous = spectrum
        while self.history and now - self.history[0][0] > 0.8:
            self.history.popleft()
        threshold = np.full(3, self.threshold)
        if self.history:
            history = np.array([values for _, values in self.history])
            median = np.median(history, axis=0)
            deviation = np.median(np.abs(history - median), axis=0)
            threshold = np.maximum(threshold, median + 3 * deviation)
        self.peak = np.maximum(0.04, np.maximum(onset, self.peak * math.exp(-elapsed / 3)))
        # Small spectral ripples of a sustained tone are not new drum attacks.
        # Heavily overlapping windows move through only part of a Hann attack.
        overlap = min(1.0, 2 * elapsed * sample_rate / frames)
        active = onset > np.maximum(threshold, contrast * 0.25 * overlap)
        age = now - self.last_hit
        if np.any(active) and (age >= self.interval or age <= min(0.04, self.interval / 2)):
            self.value = max(self.value, float(np.max(onset[active] / self.peak[active])))
            if age >= self.interval:
                self.last_hit = now
        self.history.append((now, onset))
        return self.value


@lru_cache(maxsize=32)
def _analysis_plan(length, sample_rate, bass_low=40, bass_high=180):
    window = np.hanning(length)
    frequencies = np.fft.rfftfreq(length, 1 / sample_rate)
    weights = np.full(len(frequencies), 2.0)
    weights[0] = 1
    if length % 2 == 0:
        weights[-1] = 1
    return window, weights, (frequencies >= bass_low) & (frequencies <= bass_high), [(frequencies >= low) & (frequencies < high) for low, high in ((20, 60), (60, 250))]


def measure_features(block, sample_rate, beat_detector=None, bass_range=(40, 180)):
    """One FFT for volume, website bass, and both controller motors."""
    samples = np.asarray(block, dtype=np.float64)
    if samples.ndim == 1:
        samples = samples[:, None]
    if len(samples) < 2 or sample_rate <= 0:
        return 0.0, 0.0, (0.0, 0.0)
    window, weights, bass_band, motor_bands = _analysis_plan(len(samples), sample_rate, *bass_range)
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
    if beat_detector is not None:
        beat_detector.update(magnitude, sample_rate, len(samples))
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
    motor_divisor = len(rumble) if rumble and all(r.get('stabilized') for r in rumble) else 1
    result = {
        'volume': colors['volume'], 'bass': colors['bass'],
        'playing': bool(fresh), 'tracks': len(fresh), 'color_playing': colors['playing'],
        'vibration_volume': vibration['volume'], 'vibration_bass': vibration['bass'],
        'vibration_playing': vibration['playing'], 'rumble_playing': bool(rumble),
        'rumble_left': math.sqrt(sum(r['rumble_left'] ** 2 for r in rumble) / motor_divisor),
        'rumble_right': math.sqrt(sum(r['rumble_right'] ** 2 for r in rumble) / motor_divisor),
    }
    if any('signals' in r for r in readings):
        for purpose, key in (('color', 'color_level'), ('vibration', 'vibration_level')):
            assigned = for_purpose(purpose)
            signals = {r.get('signals', {}).get(purpose, 'volume' if purpose == 'color' else 'bass') for r in assigned}
            unchanged = not any(r.get('stabilized') or (purpose == 'vibration' and r.get('vibration_smoothed')) or
                                r.get('signals', {}).get(purpose) in r.get('shaped_signals', []) for r in assigned)
            if len(signals) == 1 and 'beat' not in signals and unchanged:
                # Preserve the original summed-energy response for legacy mixes.
                result[key] = (colors if purpose == 'color' else vibration)[next(iter(signals))]
                continue
            energy = sum(r.get('effect_levels', {}).get(purpose, feature_level(r, r.get('signals', {}).get(purpose, 'volume' if purpose == 'color' else 'bass'))) ** 2 for r in assigned)
            divisor = len(assigned) if assigned and all(r.get('stabilized') for r in assigned) else 1
            result[key] = min(1.0, math.sqrt(energy / divisor))
        result['beat'] = min(1.0, math.sqrt(sum(r.get('beat', 0) ** 2 for r in fresh)))
    return result


def remap_color(level, minimum=0.0, maximum=1.0):
    if not 0 <= minimum < maximum <= 1 or maximum - minimum < 0.01 - 1e-9:
        raise ValueError('Min and Max color thresholds must stay at least 1% apart.')
    return max(0.0, min(1.0, (level - minimum) / (maximum - minimum)))


def color_response(metrics, settings):
    if not metrics['playing'] or not metrics.get('color_playing', metrics['playing']) or settings['mode'] == 'off':
        return 0.0
    level = min(1.0, metrics.get('color_level', metrics.get(settings['mode'], 0)) * settings['sensitivity'])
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
