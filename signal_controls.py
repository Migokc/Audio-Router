"""Per-track effect inputs; stabilization never modifies speaker audio."""
import math
from copy import deepcopy

SIGNALS = ('volume', 'bass', 'beat')
DEFAULT_SIGNALS = {'color': 'volume', 'vibration': 'bass', 'rumble': 'bass'}
DEFAULT_TUNING = {
    'volume': {'gain': 1.0, 'floor': 0.003, 'attack_ms': 0, 'release_ms': 0},
    'bass': {'gain': 1.0, 'floor': 0.003, 'attack_ms': 0, 'release_ms': 0, 'low_hz': 40, 'high_hz': 180},
    'beat': {'gain': 1.0, 'threshold': 0.015, 'interval_ms': 90, 'decay_ms': 90},
}


def validate_tuning(value):
    if not isinstance(value, dict) or any(key not in DEFAULT_TUNING for key in value):
        raise ValueError('Invalid signal tuning.')
    result = deepcopy(DEFAULT_TUNING)
    limits = {'gain': (0.1, 5), 'floor': (0, 0.2), 'attack_ms': (0, 2000), 'release_ms': (0, 2000),
              'low_hz': (20, 2000), 'high_hz': (20, 2000), 'threshold': (0.001, 1), 'interval_ms': (40, 1000), 'decay_ms': (20, 1000)}
    for signal, fields in value.items():
        if not isinstance(fields, dict) or any(key not in result[signal] for key in fields):
            raise ValueError('Invalid signal tuning field.')
        result[signal].update(fields)
        for field, number in result[signal].items():
            low, high = limits[field]
            if type(number) not in (int, float) or not math.isfinite(number) or not low <= number <= high:
                raise ValueError('Signal tuning is outside its range.')
    if result['bass']['high_hz'] - result['bass']['low_hz'] < 10:
        raise ValueError('The bass band must stay at least 10 Hz wide.')
    return result


def validate_signals(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULT_SIGNALS) or any(v not in SIGNALS for v in value.values()):
        raise ValueError('Each track effect must follow Volume, Bass or Beat.')
    return dict(value)


def smoothing_amount(elapsed, milliseconds):
    return 1.0 if milliseconds <= 0 else 1 - math.exp(-max(0, elapsed) * 1000 / milliseconds)


def feature_level(reading, name):
    value = max(0.0, reading.get(name, 0.0))
    return value if name == 'beat' else math.sqrt(max(0.0, value - 0.003) * 2)


class TrackEffects:
    def __init__(self):
        self.envelopes = {}
        self.smoothed = {}
        self.last_time = None
        self.signature = None
        self.motor_shape = (0, 0)
        self.feature_memory = {}

    def prepare(self, reading, now, sensitivity, stabilize=False, vibration_ms=0):
        profile = validate_signals(reading.get('signals', DEFAULT_SIGNALS))
        tuning = validate_tuning(reading.get('tuning', {}))
        signature = (tuple(profile.items()), tuple((key, tuple(sorted(fields.items()))) for key, fields in tuning.items()), stabilize, vibration_ms)
        fresh = reading['state'] == 'playing' and 0 <= now - reading['time'] < 0.4
        if signature != self.signature or not fresh:
            self.envelopes.clear(); self.smoothed.clear()
            self.motor_shape = (0, 0)
            self.feature_memory.clear()
        self.signature = signature
        elapsed = min(0.4, max(0, now - self.last_time)) if self.last_time is not None else 0.05
        self.last_time = now
        result = {**reading, 'signals': profile, 'stabilized': stabilize,
                  'vibration_smoothed': vibration_ms > 0, 'effect_levels': {},
                  'shaped_signals': [key for key in SIGNALS if tuning[key] != DEFAULT_TUNING[key]]}
        features = {}
        for signal in SIGNALS:
            fields = tuning[signal]
            raw = max(0, reading.get(signal, 0)) if fresh else 0
            level = (raw if signal == 'beat' else math.sqrt(max(0, raw - fields['floor']) * 2)) * fields['gain']
            if signal != 'beat' and fresh:
                previous = self.feature_memory.get(signal, 0)
                amount = smoothing_amount(elapsed, fields['attack_ms'] if level > previous else fields['release_ms'])
                level = previous + (level - previous) * amount
            self.feature_memory[signal] = level
            features[signal] = level
        for purpose, signal in profile.items():
            level = features[signal]
            native_bass = signal == 'bass' and tuning['bass'] == DEFAULT_TUNING['bass']
            if purpose == 'rumble' and native_bass:
                level = max(reading.get('rumble_left', 0), reading.get('rumble_right', 0)) if fresh else 0
            raw = level
            if stabilize:
                reference = max(level, self.envelopes.get(purpose, 0) * math.exp(-elapsed / 2.0))
                self.envelopes[purpose] = reference
                target = 0.85 / (sensitivity if purpose != 'rumble' else 1)
                level *= min(1, target / reference) if reference > 0 else 1
            if purpose != 'color' and fresh:
                previous = self.smoothed.get(purpose, 0)
                level = previous + (level - previous) * smoothing_amount(elapsed, vibration_ms)
            self.smoothed[purpose] = level
            result['effect_levels'][purpose] = level
            if purpose == 'rumble':
                if native_bass:
                    if raw:
                        self.motor_shape = (reading.get('rumble_left', 0) / raw, reading.get('rumble_right', 0) / raw)
                    result['rumble_left'], result['rumble_right'] = (component * level for component in self.motor_shape)
                else:
                    result['rumble_left'], result['rumble_right'] = level, level * 0.2
        return result
