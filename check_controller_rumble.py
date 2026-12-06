"""Manual hardware check: three seconds of gentle rumble + LED pulses.

Uses measured synthesized bass, per-device track routing, and the real bridge.
This is intentionally excluded from the default unit tests. No speaker audio.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import numpy as np
from audio_features import measure_features, route_levels
from controller_support import ControllerBridge, DEFAULT_CONTROLLER, XInputDriver
from device_routing import route_device


def main():
    driver = XInputDriver()
    slots = [index for index in range(4) if driver.connected(index)]
    if not slots:
        raise RuntimeError('No XInput controllers are connected.')
    wave = (np.sin(2 * np.pi * 90 * np.arange(4096) / 48000) * 0.3).astype('float32')[:, None]
    volume, bass, motors = measure_features(wave, 48000)
    config = {**DEFAULT_CONTROLLER, 'led_enabled': True, 'rumble_enabled': True, 'gain': 0.45, 'threshold': 0}
    reactive = dict(mode='volume', sensitivity=1, color_min=0, color_max=1)
    with TemporaryDirectory() as directory:
        bridge = ControllerBridge(Path(directory) / 'lighting.json')
        try:
            bridge.start(config)
            ready_deadline = time.monotonic() + 10
            while 'XInput connected:' not in bridge.status:
                bridge.update({'playing': False}, config, '#000000', '#3666ff', 0, device_metrics={})
                if time.monotonic() > ready_deadline:
                    raise RuntimeError(bridge.status)
                threading.Event().wait(0.05)
            started = time.monotonic()
            while time.monotonic() - started < 3:
                now = time.monotonic()
                on = (now - started) % 0.6 < 0.25
                readings = [dict(volume=volume if on else 0, bass=bass if on else 0,
                    rumble_left=motors[0] if on else 0, rumble_right=motors[1] if on else 0,
                    time=now, state='playing', purposes=['color', 'rumble'], targets=['*'])]
                metrics = route_levels(readings, now)
                devices = {f'controller:{index}': route_device(readings, f'controller:{index}', reactive, '#000000', '#3666ff', now) for index in slots}
                bridge.update(metrics, config, '#000000', '#3666ff', 0.5 if on else 0, device_metrics=devices,
                    device_amounts={key: 0.5 if on else 0 for key in devices})
                threading.Event().wait(0.05)
            print(json.dumps({'slots': [index + 1 for index in slots], 'status': bridge.status}), flush=True)
        finally:
            bridge.close()
            print(json.dumps({'motors_stopped': {index + 1: driver.set(index, 0, 0) for index in slots}}), flush=True)


if __name__ == '__main__':
    main()
