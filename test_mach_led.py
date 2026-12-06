import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from mach_led import HidLightingDriver, LightingConnections, enumerate_lighting, lighting_frame


class FakeHid:
    def __init__(self):
        self.writes = []
        self.color = (0xff, 0x01, 0)
        self.pending = []

    def open_path(self, path):
        self.path = path

    def write(self, frame):
        self.writes.append(frame)
        if frame[2] == 0x4a:
            first = bytearray.fromhex('04144a02010101010101010109016400000001ff01')
            first[19] = self.color[0]
            second = bytes([4, 7, 0x4a, 2, 2, self.color[1], self.color[2], 1])
            self.pending = [bytes(first).ljust(32, b'\0'), second.ljust(32, b'\0')]
        return 32

    def read(self, length, timeout):
        command = self.writes[-1][2]
        if command == 0x4a:
            return self.pending.pop(0) if self.pending else []
        return bytes([4, 4, command, 0, 1])

    def close(self):
        pass


class LightingTests(unittest.TestCase):
    def test_readback_reassembles_both_packets_without_losing_green_and_blue(self):
        device = FakeHid()
        device.color = (0x12, 0x73, 0xb6)
        with TemporaryDirectory() as directory:
            driver = HidLightingDriver(b'dongle', Path(directory) / 'backup.json', lambda: device)
            try:
                self.assertEqual(driver.original[4], 0x1273b6)
                self.assertFalse(device.pending)
            finally:
                driver.close()

    def test_orphaned_last_fragment_is_not_treated_as_a_complete_readback(self):
        class Orphaned(FakeHid):
            def write(self, frame):
                result = super().write(frame)
                if frame[2] == 0x4a:
                    self.pending.insert(0, bytes([4, 7, 0x4a, 2, 2, 0xaa, 0xbb, 1]).ljust(32, b'\0'))
                return result
        device = Orphaned()
        device.color = (0x12, 0x73, 0xb6)
        with TemporaryDirectory() as directory:
            driver = HidLightingDriver(b'dongle', Path(directory) / 'backup.json', lambda: device)
            try:
                self.assertEqual(driver.original[4], 0x1273b6)
            finally:
                driver.close()

    def test_missing_final_fragment_fails_instead_of_saving_an_incorrect_color(self):
        class Truncated(FakeHid):
            def write(self, frame):
                result = super().write(frame)
                self.pending = self.pending[:1]
                return result
        device = Truncated()
        clock = iter(i / 10 for i in range(100))
        with TemporaryDirectory() as directory, patch('mach_led.time.monotonic', side_effect=lambda: next(clock)):
            with self.assertRaises(OSError):
                HidLightingDriver(b'dongle', Path(directory) / 'backup.json', lambda: device)
            self.assertFalse(list(Path(directory).glob('*.json')))

    def test_dongle_and_wired_interfaces_are_both_discovered(self):
        def interface(path, pid, vendor=False):
            return dict(path=path, product_id=pid, interface_number=2 if vendor else 0,
                usage_page=0xffa0 if vendor else 1, usage=1 if vendor else 5)
        devices = [interface(b'wired&IG_00#A', 0xe00b), interface(b'wired-led-A', 0xe00b, True),
            interface(b'dongle&IG_01#B', 0xe02f), interface(b'dongle-led-B', 0xe02f, True),
            interface(b'unrelated&IG_02#C', 0xe099), interface(b'unrelated-led-C', 0xe099, True)]
        def enumerate_devices(vid, pid):
            self.assertEqual(vid, 0x2345)
            return [device for device in devices if device['product_id'] == pid]
        self.assertEqual(enumerate_lighting(enumerate_devices, lambda path: path[-1:]),
            {0: b'wired-led-A', 1: b'dongle-led-B'})

    def test_newly_connected_controller_is_added_and_removed_independently(self):
        paths = {0: b'first'}
        class Driver:
            def __init__(self, path, backup):
                self.path, self.closed = path, False
            def close(self):
                self.closed = True
        connections = LightingConnections('unused', lambda: paths, Driver)
        connections.refresh()
        first = connections.drivers[0]
        paths[1] = b'second'
        connections.refresh()
        second = connections.drivers[1]
        self.assertIs(connections.drivers[0], first)
        del paths[0]
        connections.refresh()
        self.assertTrue(first.closed)
        self.assertIs(connections.drivers[1], second)
        self.assertFalse(second.closed)
        connections.close()
        self.assertTrue(second.closed)

    def test_read_write_and_restore_keep_original_fields_on_selected_interface(self):
        device = FakeHid()
        with TemporaryDirectory() as directory:
            driver = HidLightingDriver(b'second-controller', Path(directory) / 'backup.json', lambda: device)
            self.assertEqual(driver.original, [1, 100, 0, 0, 0xff0100])
            driver.set_color('#00ff00')
            self.assertEqual(device.path, b'second-controller')
            self.assertEqual(device.writes[-2][:9], bytes.fromhex('05084b010100ff0001'))
            driver.close()
            self.assertEqual(device.writes[-2][5:8], bytes.fromhex('ff0100'))
            self.assertTrue(all(frame[2] in (0x4a, 0x4b, 0x4c) for frame in device.writes))
        with self.assertRaises(ValueError):
            lighting_frame(0x30)

    def test_enumeration_joins_collections_by_container_not_enumeration_order(self):
        devices = [
            dict(path=b'vendor-B', interface_number=2, usage_page=0xffa0, usage=1),
            dict(path=b'pad&IG_00#A', usage_page=1, usage=5),
            dict(path=b'pad&IG_01#B', usage_page=1, usage=5),
            dict(path=b'vendor-A', interface_number=2, usage_page=0xffa0, usage=1),
            dict(path=b'keyboard', interface_number=1, usage_page=1, usage=6),
        ]
        result = enumerate_lighting(lambda *_: devices, lambda path: path[-1:])
        self.assertEqual(result, {0: b'vendor-A', 1: b'vendor-B'})


if __name__ == '__main__':
    unittest.main()
