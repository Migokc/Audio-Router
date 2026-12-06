import unittest
import ctypes
import sys
import numpy as np
from audio_features import measure_rumble, SignalDelay
from color_tools import mix_color
from controller_support import ControllerOutput, LightingDriver, DEFAULT_CONTROLLER, motor_levels, validate_config


class FakeRumble:
    def __init__(self):
        self.calls = []

    def set(self, index, left, right):
        self.calls.append((index, left, right))


class FakeLight:
    def __init__(self):
        self.colors = []
        self.restored = False

    def set_color(self, color):
        self.colors.append(color)

    def restore(self):
        self.restored = True


class ControllerTests(unittest.TestCase):
    def test_threshold_gates_input_before_strength_is_applied(self):
        config = {**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'gain': 0.5, 'threshold': 0.5}
        metrics = {'playing': True, 'rumble_left': 0.8, 'rumble_right': 0.04}
        self.assertEqual(motor_levels(metrics, config), (0.4, 0.02))

    def test_color_endpoints_and_led_only_mode_leave_rumble_untouched(self):
        rumble, light = FakeRumble(), FakeLight()
        output = ControllerOutput(rumble, light)
        config = {**DEFAULT_CONTROLLER, 'led_enabled': True}
        output.update({'playing': False}, config, '#ff0000', '#00ff00', 0, 0)
        output.update({'playing': True}, config, '#ff0000', '#00ff00', 1, 0.2)
        self.assertEqual(light.colors, ['#ff0000', '#00ff00'])
        self.assertEqual(mix_color('#000000', '#ffffff', 0.5), '#808080')
        output.close()
        self.assertEqual(rumble.calls, [])
        self.assertTrue(light.restored)

    def test_rumble_gate_disable_slot_change_and_shutdown(self):
        rumble = FakeRumble()
        output = ControllerOutput(rumble)
        config = {**DEFAULT_CONTROLLER, 'rumble_enabled': True}
        metrics = {'playing': True, 'rumble_left': 0.8, 'rumble_right': 0.04}
        output.update(metrics, config, '#000000', '#ffffff', 1, 0)
        self.assertAlmostEqual(rumble.calls[-1][1], 0.64)
        output.update(metrics, {**config, 'index': 1}, '#000000', '#ffffff', 1, 1)
        self.assertEqual(rumble.calls[-2], (0, 0, 0))
        output.update(metrics, {**config, 'index': 1, 'rumble_enabled': False}, '#000000', '#ffffff', 1, 2)
        self.assertEqual(rumble.calls[-1], (1, 0, 0))
        self.assertEqual(motor_levels({**metrics, 'playing': False}, config), (0, 0))
        self.assertEqual(motor_levels({**metrics, 'rumble_playing': False}, config), (0, 0))
        self.assertGreater(motor_levels({**metrics, 'color_playing': False, 'rumble_playing': True}, config)[0], 0)
        self.assertEqual(motor_levels({**metrics, 'rumble_left': 0.001, 'rumble_right': 0}, config), (0, 0))

    def test_rumble_uses_v7_bands_and_survives_signal_delay(self):
        time = np.arange(8192) / 48000
        bass = (0.3 * np.sin(2 * np.pi * 90 * time))[:, None]
        treble = (0.3 * np.sin(2 * np.pi * 4000 * time))[:, None]
        left, right = measure_rumble(bass, 48000)
        self.assertGreater(left, right * 10)
        self.assertLess(measure_rumble(treble, 48000)[0], 0.001)
        packet = {'playing': True, 'volume': 0.5, 'bass': 0.6, 'tracks': 1, 'rumble_left': left, 'rumble_right': right}
        delay = SignalDelay()
        self.assertFalse(delay.apply(packet, 150, 1)['playing'])
        self.assertEqual(delay.apply(packet, 150, 1.15), packet)

    def test_led_payload_preserves_unrelated_light_fields_and_restores(self):
        payloads = []
        class Native:
            def SetLightProperty(self, address):
                self_address = address.value
                self_aligned = self_address % 16 == 0
                if not self_aligned:
                    raise AssertionError('Lighting payload is not aligned')
                payloads.append(list((ctypes.c_int * 6).from_address(self_address)))
                return 1
        light = LightingDriver.__new__(LightingDriver)
        light.dll, light.original, light.active = Native(), [1, 70, 7, 3, 0x123456], False
        light.set_color('#ff5500')
        light.restore()
        self.assertEqual(payloads, [[1, 70, 7, 0, 0xff5500, 0], [1, 70, 7, 3, 0x123456, 0]])
        with self.assertRaises(ValueError):
            validate_config({**DEFAULT_CONTROLLER, 'index': 4})


def check_bridge():
    """Explicit Windows integration check: sends no color changes or rumble."""
    from controller_support import ControllerBridge
    bridge = ControllerBridge('.controller-light-backup.json')
    config = {**DEFAULT_CONTROLLER, 'rumble_enabled': True}
    bridge.start(config)
    try:
        bridge.update({'playing': False}, config, '#000000', '#ffffff', 0)
        reply = bridge.responses.get(timeout=8)
        assert bridge.process.is_alive(), reply
        assert 'XInput' in reply['text'], reply
        print('Isolated controller bridge:', reply['text'])
    finally:
        bridge.close()
    print('Controller bridge shutdown: PASS')


if __name__ == '__main__':
    if '--bridge-check' in sys.argv:
        check_bridge()
    else:
        unittest.main()
