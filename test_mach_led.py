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
