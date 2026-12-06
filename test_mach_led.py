import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from mach_led import HidLightingDriver, LightingConnections, enumerate_lighting, lighting_frame


class FakeHid:
    def __init__(self):
        self.writes = []

    def open_path(self, path):
        self.path = path

    def write(self, frame):
        self.writes.append(frame)
        return 32

    def read(self, length, timeout):
        command = self.writes[-1][2]
        if command == 0x4a:
            # Captured from a connected G5 Pro. HIDAPI includes the report ID.
            return bytes.fromhex('04144a02010101010101010109016400000001ff010000000000000000000000')
        return bytes([4, 3, command, 1])

    def close(self):
        pass


class LightingTests(unittest.TestCase):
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
