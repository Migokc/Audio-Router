import unittest
import threading
from audio_features import SignalDelay
from device_routing import route_device
from controller_support import ControllerFleet, DEFAULT_CONTROLLER, validate_config, controller_reactive
from test_controller import FakeRumble, FakeLight
from controller_leds import LEDWorker

PHONE = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'
SETTINGS = {'mode': 'volume', 'sensitivity': 1, 'color_min': 0, 'color_max': 1}


def reading(volume=0.503, targets=None, purposes=None, colors=None):
    return {'volume': volume, 'bass': volume, 'time': 1, 'state': 'playing',
        'rumble_left': 0.8, 'rumble_right': 0.04, 'targets': targets if targets is not None else ['*'],
        'purposes': purposes if purposes is not None else ['color', 'vibration', 'rumble'],
        'colors': colors or {'enabled': False, 'low': '#000000', 'high': '#ffffff'}}


class DeviceRoutingTests(unittest.TestCase):
    def test_new_rumble_frames_are_not_blocked_by_usb_led_acknowledgements(self):
        entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
        class SlowLight(FakeLight):
            def set_color(self, color):
                entered.set()
                release.wait(2)
        class Connections:
            drivers = {0: SlowLight()}
            errors = []
            def refresh(self): pass
            def close(self): pass
        led = LEDWorker(stopped, 'unused', lambda _: Connections())
        rumble = FakeRumble()
        fleet = ControllerFleet(rumble, {})
        packet = dict(config={**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'led_enabled': True, 'gain': 1, 'threshold': 0},
            metrics={'playing': False}, low='#000000', high='#ffffff', amount=1,
            device_metrics={'controller:0': {'playing': True, 'rumble_assigned': True, 'color_assigned': True, 'rumble_left': 0.3}})
        led.start()
        led.publish(packet)
        try:
            self.assertTrue(entered.wait(2))
            for level in (0.3, 0.7):
                current = {**packet, 'device_metrics': {'controller:0': {**packet['device_metrics']['controller:0'], 'rumble_left': level}}}
                fleet.update(current, 1, lighting=False)
                led.publish(current)
            self.assertEqual(rumble.calls[-1], (0, 0.7, 0))
        finally:
            release.set()
            led.close()
            fleet.close()
        self.assertFalse(led.thread.is_alive())

    def test_a_rejected_motor_command_does_not_disable_the_other_controller(self):
        class Rumble(FakeRumble):
            def set(self, index, left, right):
                super().set(index, left, right)
                return index != 0
        fleet = ControllerFleet(Rumble(), {})
        packet = dict(config={**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'gain': 1, 'threshold': 0}, metrics={'playing': False},
            low='#000000', high='#ffffff', amount=1,
            device_metrics={f'controller:{i}': {'playing': True, 'rumble_assigned': True, 'rumble_left': 0.4} for i in (0, 1)})
        result = fleet.update(packet, 1, lighting=False)
        self.assertEqual(result[0], (0, 0))
        self.assertEqual(result[1], (0.4, 0))
        self.assertTrue(fleet.errors)
        fleet.close()

    def test_both_motors_are_updated_before_waiting_for_any_led(self):
        entered, release = threading.Event(), threading.Event()
        class SlowLight(FakeLight):
            def set_color(self, color):
                entered.set()
                release.wait(2)
        rumble = FakeRumble()
        fleet = ControllerFleet(rumble, {0: SlowLight(), 1: FakeLight()})
        packet = dict(config={**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'led_enabled': True, 'gain': 1, 'threshold': 0},
            metrics={'playing': False}, low='#000000', high='#ffffff', amount=1,
            device_metrics={f'controller:{i}': {'playing': True, 'rumble_assigned': True, 'color_assigned': True, 'rumble_left': 0.5} for i in (0, 1)})
        worker = threading.Thread(target=fleet.update, args=(packet, 1))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertIn((1, 0.5, 0), rumble.calls)
        finally:
            release.set()
            worker.join(2)
            fleet.close()

    def test_disconnected_led_does_not_stop_the_other_controller(self):
        class DisconnectedLight(FakeLight):
            def set_color(self, color):
                raise OSError('Controller unplugged')
        good = FakeLight()
        fleet = ControllerFleet(FakeRumble(), {0: DisconnectedLight(), 1: good})
        packet = dict(config={**DEFAULT_CONTROLLER, 'led_enabled': True}, metrics={'playing': False},
            low='#000000', high='#ffffff', amount=1,
            device_metrics={f'controller:{i}': {'playing': True, 'color_assigned': True} for i in (0, 1)},
            device_colors={'controller:0': '#123456', 'controller:1': '#654321'})
        fleet.update(packet, 1)
        self.assertEqual(good.colors, ['#654321'])
        replacement = FakeLight()
        fleet.lighting[0] = replacement
        fleet.update(packet, 2)
        self.assertEqual(replacement.colors, ['#123456'])
        fleet.close()

    def test_two_controller_led_interfaces_receive_independent_colors(self):
        first, second = FakeLight(), FakeLight()
        fleet = ControllerFleet(FakeRumble(), {0: first, 1: second})
        config = {**DEFAULT_CONTROLLER, 'led_enabled': True}
        packet = dict(config=config, metrics={'playing': False}, low='#000000', high='#ffffff', amount=0,
            device_metrics={f'controller:{i}': {'playing': True, 'color_assigned': True} for i in (0, 1)},
            device_colors={'controller:0': '#ff0000', 'controller:1': '#00ff00'})
        fleet.update(packet, 1)
        self.assertEqual(first.colors, ['#ff0000'])
        self.assertEqual(second.colors, ['#00ff00'])
        packet['config']['index'] = 1
        fleet.update(packet, 2)
        self.assertFalse(first.restored)
        del packet['device_metrics']['controller:0']
        fleet.update(packet, 3)
        self.assertTrue(first.restored)
        self.assertFalse(second.restored)
        fleet.close()
        self.assertTrue(second.restored)

    def test_controller_sets_override_each_slot_and_shared_toggle_restores_defaults(self):
        def group(name, members, gain, threshold):
            return dict(name=name, members=members, gain=gain, threshold=threshold,
                rumble_enabled=True, color_min=0.2, color_max=0.6)
        config = validate_config({**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'grouped': True,
            'groups': [group('Drums', ['controller:0', 'controller:1'], 0.5, 0),
                       group('Bass', ['controller:2'], 1, 0.9)]})
        rumble = FakeRumble()
        fleet = ControllerFleet(rumble)
        metrics = dict(playing=True, rumble_assigned=True, rumble_left=0.8, rumble_right=0)
        packet = dict(config=config, metrics=metrics, low='#000000', high='#ffffff', amount=0,
            device_metrics={f'controller:{i}': dict(metrics) for i in range(4)})
        result = fleet.update(packet, 1)
        self.assertEqual(result[0], (0.4, 0))
        self.assertEqual(result[1], (0.4, 0))
        self.assertEqual(result[2], (0, 0))
        self.assertAlmostEqual(result[3][0], 0.64)
        self.assertEqual(controller_reactive(config, 0, SETTINGS)['color_max'], 0.6)
        config['grouped'] = False
        result = fleet.update(packet, 2)
        for levels in result.values():
            self.assertAlmostEqual(levels[0], 0.64)
        self.assertEqual(controller_reactive(config, 0, SETTINGS), SETTINGS)
        config['groups'][1]['members'].append('controller:0')
        with self.assertRaises(ValueError):
            validate_config(config)
        fleet.close()

    def test_targeting_is_independent_of_purpose_and_unselected_devices_are_silent(self):
        source = reading(targets=[PHONE], purposes=['color', 'vibration'])
        chosen = route_device([source], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)
        other = route_device([source], OTHER, SETTINGS, '#000000', '#ffffff', 1.1)
        self.assertTrue(chosen['color_playing'])
        self.assertTrue(chosen['vibration_playing'])
        self.assertFalse(chosen['rumble_assigned'])
        self.assertFalse(other['playing'])
        self.assertFalse(other['color_assigned'])
        self.assertEqual(other['volume'], 0)
        self.assertFalse(route_device([reading(targets=[])], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)['playing'])

    def test_track_inputs_work_on_older_viewers_without_enabling_custom_colors(self):
        from signal_controls import TrackEffects
        source = reading(volume=0.8)
        source.update(bass=0.2, beat=0.25, signals={'color': 'beat', 'vibration': 'beat', 'rumble': 'bass'})
        processed = TrackEffects().prepare(source, 1.1, 1)
        packet = route_device([processed], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)
        # The released browser consumes resolved RGB and vibration_* aliases.
        self.assertEqual(packet.get('color'), '#404040')
        self.assertEqual(packet['vibration_volume'], 0.25)
        self.assertEqual(packet['vibration_bass'], 0.25)
        custom = {**processed, 'colors': {'enabled': True, 'low': '#000000', 'high': '#ffffff'}}
        self.assertEqual(packet['color'], route_device([custom], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)['color'])
        self.assertGreater(packet['volume'], packet['beat'])

    def test_custom_palette_reaches_its_own_endpoints_and_blends_tracks(self):
        palette = {'enabled': True, 'low': '#112233', 'high': '#ff5500'}
        low = route_device([reading(volume=0, colors=palette)], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)
        high = route_device([reading(colors=palette)], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)
        self.assertEqual(low['color'], '#112233')
        self.assertEqual(high['color'], '#ff5500')
        red = reading(colors={'enabled': True, 'low': '#000000', 'high': '#ff0000'})
        blue = reading(colors={'enabled': True, 'low': '#000000', 'high': '#0000ff'})
        blended = route_device([red, blue], PHONE, SETTINGS, '#000000', '#ffffff', 1.1)
        self.assertEqual(blended['color'], '#800080')
        main = route_device([reading()], PHONE, SETTINGS, '#123456', '#abcdef', 1.1)
        self.assertEqual(main['color'], '#abcdef')
        delay = SignalDelay()
        frame = {**high, 'devices': {PHONE: high}}
        delay.apply(frame, 200, 1)
        self.assertEqual(delay.apply(frame, 200, 1.2)['devices'][PHONE]['color'], '#ff5500')

    def test_controllers_receive_only_their_selected_tracks(self):
        rumble, light = FakeRumble(), FakeLight()
        fleet = ControllerFleet(rumble, light)
        config = {**DEFAULT_CONTROLLER, 'led_enabled': True, 'rumble_enabled': True}
        packet = {'metrics': {'playing': False}, 'config': config, 'low': '#000000', 'high': '#ffffff', 'amount': 0,
            'device_metrics': {'controller:1': {'playing': True, 'rumble_playing': True, 'rumble_assigned': True, 'color_assigned': False, 'rumble_left': 0.5, 'rumble_right': 0.1}},
            'device_amounts': {}}
        fleet.update(packet, 1)
        self.assertTrue(rumble.calls)
        self.assertTrue(all(call[0] == 1 for call in rumble.calls))
        self.assertEqual(light.colors, [])
        packet['device_metrics'] = {'controller:0': {'playing': True, 'color_assigned': True, 'rumble_assigned': False, 'color': '#ff3300'}}
        fleet.update(packet, 2)
        self.assertEqual(rumble.calls[-1], (1, 0, 0))
        self.assertEqual(light.colors[-1], '#ff3300')
        fleet.close()
        self.assertTrue(light.restored)


if __name__ == '__main__':
    unittest.main()
