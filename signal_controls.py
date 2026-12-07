"""Per-track effect inputs; stabilization never modifies speaker audio."""
import math

SIGNALS = ('volume', 'bass', 'beat')
DEFAULT_SIGNALS = {'color': 'volume', 'vibration': 'bass', 'rumble': 'bass'}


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

    def prepare(self, reading, now, sensitivity, stabilize=False, vibration_ms=0):
        profile = validate_signals(reading.get('signals', DEFAULT_SIGNALS))
        signature = (tuple(profile.items()), stabilize, vibration_ms)
        fresh = reading['state'] == 'playing' and 0 <= now - reading['time'] < 0.4
        if signature != self.signature or not fresh:
            self.envelopes.clear(); self.smoothed.clear()
            self.motor_shape = (0, 0)
        self.signature = signature
        elapsed = min(0.4, max(0, now - self.last_time)) if self.last_time is not None else 0.05
        self.last_time = now
        result = {**reading, 'signals': profile, 'stabilized': stabilize,
                  'vibration_smoothed': vibration_ms > 0, 'effect_levels': {}}
        for purpose, signal in profile.items():
            level = feature_level(reading, signal) if fresh else 0
            if purpose == 'rumble' and signal == 'bass':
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
                if signal == 'bass':
                    if raw:
                        self.motor_shape = (reading.get('rumble_left', 0) / raw, reading.get('rumble_right', 0) / raw)
                    result['rumble_left'], result['rumble_right'] = (component * level for component in self.motor_shape)
                else:
                    result['rumble_left'], result['rumble_right'] = level, level * 0.2
        return result
