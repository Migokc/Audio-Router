"""Per-destination signals and per-track palettes, before the shared offset."""
import json
import math
import time
from pathlib import Path
from audio_features import route_levels, color_response
from color_tools import rgb, mix_color
from controller_support import XInputDriver


def targets_device(reading, device_id):
    targets = reading.get('targets', ['*'])
    return '*' in targets or device_id in targets


def weighted_color(colors, weights):
    total = sum(weights)
    if total <= 0:
        weights, total = [1] * len(colors), len(colors)
    values = [math.floor(sum(rgb(color)[channel] * weight for color, weight in zip(colors, weights)) / total + 0.5) for channel in range(3)]
    return '#' + ''.join(f'{value:02x}' for value in values)


def route_device(readings, device_id, settings, low, high, now):
    selected = [reading for reading in readings if targets_device(reading, device_id)]
    packet = route_levels(selected, now)
    if 'vibration_level' in packet:
        # Released viewers select one of these aliases using the old shared
        # input. Both must carry the already-resolved per-track vibration.
        packet['vibration_volume'] = packet['vibration_bass'] = packet['vibration_level']
    packet['rumble_assigned'] = any('rumble' in r['purposes'] for r in selected)
    colored = [r for r in selected if 'color' in r['purposes']]
    packet['color_assigned'] = bool(colored)
    if not any(r.get('colors', {}).get('enabled') for r in colored):
        if colored:
            # Resolve the shared palette as well; custom colors only choose
            # endpoints, never whether per-track signal settings take effect.
            packet['color'] = mix_color(low, high, color_response(packet, settings))
            packet['palette'] = {'low': low, 'high': high}
        return packet
    colors, lows, highs, strengths = [], [], [], []
    for reading in colored:
        profile = reading.get('colors', {})
        a, b = (profile['low'], profile['high']) if profile.get('enabled') else (low, high)
        level = color_response(route_levels([reading], now), settings)
        colors.append(mix_color(a, b, level))
        lows.append(a)
        highs.append(b)
        strengths.append(level)
    packet['color'] = weighted_color(colors, strengths)
    packet['palette'] = {'low': weighted_color(lows, strengths), 'high': weighted_color(highs, strengths)}
    return packet


class ConnectedDevices:
    def __init__(self, directory, write_json):
        self.directory = Path(directory)
        self.write_json = write_json
        self.devices, self.known = [], []
        self.last_write = -1
        self.last_catalog = None
        try:
            self.xinput = XInputDriver()
        except (OSError, RuntimeError, AttributeError):
            self.xinput = None

    def refresh(self, now, led_connected=False, led_index=0, led_indices=None):
        if now - self.last_write >= 1:
            controllers = []
            for index in range(4):
                rumble = self.xinput is not None and self.xinput.connected(index)
                led = index in led_indices if led_indices is not None else bool(led_connected and index == led_index)
                if rumble or led:
                    controllers.append({'id': f'controller:{index}', 'index': index, 'led': led, 'rumble': bool(rumble)})
            self.write_json(self.directory / '.controller-devices.json', {'updated': time.time() * 1000, 'devices': controllers})
            self.last_write = now
        try:
            payload = json.loads((self.directory / '.connected-devices.json').read_text(encoding='utf-8'))
            devices, known = payload['devices'], payload['known']
            if not isinstance(devices, list) or not isinstance(known, list):
                return False
            serialized = json.dumps(payload, sort_keys=True)
            changed = serialized != self.last_catalog
            self.devices, self.known = devices, known
            self.last_catalog = serialized
            return changed
        except (OSError, ValueError, KeyError):
            return False
