"""Per-device G5 Pro USB/dongle lighting, using only commands 4A/4B/4C.

Framing and field offsets are taken from the hash-verified MachenikePad.dll:
b600 (frame), f990 (read), 62f0/6430 (color/properties). No profile-save commands.
"""
import ctypes
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
import re
import time
import uuid

import hid

VID, PID = 0x2345, 0xe00b
SUPPORTED_PIDS = (PID, 0xe02f)  # wired controller, 2.4 GHz receiver


def container_id(path):
    """Match vendor and Windows gamepad collections of the same USB device."""
    class GUID(ctypes.Structure):
        _fields_ = [('bytes', ctypes.c_ubyte * 16)]
    class KEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', wintypes.DWORD)]
    instance = path.decode() if isinstance(path, bytes) else path
    instance = instance.removeprefix('\\\\?\\').split('#{', 1)[0].replace('#', '\\')
    cm = ctypes.WinDLL('cfgmgr32', use_last_error=True)
    cm.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.ULONG]
    cm.CM_Get_DevNode_PropertyW.argtypes = [wintypes.DWORD, ctypes.POINTER(KEY), ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
    node = wintypes.DWORD()
    if cm.CM_Locate_DevNodeW(ctypes.byref(node), instance, 0):
        return None
    key = KEY(GUID((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID('8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c').bytes_le)), 2)
    result, kind, size = GUID(), wintypes.ULONG(), wintypes.ULONG(16)
    if cm.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(kind), ctypes.byref(result), ctypes.byref(size), 0):
        return None
    return bytes(result.bytes).hex()


def enumerate_lighting(enumerate_devices=None, get_container=None):
    enumerate_devices = enumerate_devices or hid.enumerate
    get_container = get_container or container_id
    devices = [device for product in SUPPORTED_PIDS for device in enumerate_devices(VID, product)]
    slots = {}
    for device in devices:
        path = device['path']
        match = re.search(rb'&IG_([0-9a-f]{2})#', path, re.I)
        if device.get('usage_page') == 1 and device.get('usage') == 5 and match:
            slot = int(match[1], 16)
            if slot < 4:
                container = get_container(path)
                if container:
                    slots[container] = slot
    result = {}
    for device in devices:
        if device.get('interface_number') != 2 or device.get('usage_page') != 0xffa0 or device.get('usage') != 1:
            continue
        container = get_container(device['path'])
        if container in slots and slots[container] not in result:
            result[slots[container]] = device['path']
    return result


def lighting_frame(command, payload=b''):
    if command not in (0x4a, 0x4b, 0x4c) or len(payload) > 28:
        raise ValueError('Only lighting commands are supported.')
    return (bytes([5, 3 + len(payload), command]) + bytes(payload) + b'\x01').ljust(64, b'\x00')


class HidLightingDriver:
    def __init__(self, path, backup_path, open_device=None):
        self.path, self.active = path, False
        self.device = (open_device or hid.device)()
        try:
            self.device.open_path(path)
            self.original = self.read()
            self.current = list(self.original)
            backup = Path(backup_path)
            key = hashlib.sha256(path).hexdigest()[:12]
            backup = backup.with_name(f'{backup.stem}-{key}{backup.suffix}')
            backup.write_text(json.dumps({'lighting': self.original}), encoding='utf-8')
        except Exception:
            self.device.close()
            raise

    def command(self, command, payload=b''):
        if self.device.write(lighting_frame(command, payload)) <= 0:
            raise OSError('Controller LED write failed.')
        deadline = time.monotonic() + 0.3
        assembled, expected, next_part = None, 0, 1
        while time.monotonic() < deadline:
            response = bytes(self.device.read(64, 30))
            if len(response) < 5 or response[0] != 4 or response[2] != command:
                continue
            end = response[1]
            if end < 4 or end >= len(response) or response[end] != 1:
                continue
            response = response[:end + 1]  # HID reports include zero padding.
            if command != 0x4a:
                return response
            count, part = response[3:5]
            if not 1 <= count <= 16 or not 1 <= part <= count or end < 5:
                continue
            if part == 1:
                assembled, expected, next_part = bytearray(response[:end]), count, 2
            elif assembled is not None and count == expected and part == next_part:
                assembled.extend(response[5:end])
                next_part += 1
            else:
                continue
            if part == expected:
                assembled.append(1)
                return bytes(assembled)
        raise OSError('Controller did not acknowledge the LED command.')

    def read(self):
        response = self.command(0x4a)
        if len(response) < 22:
            raise OSError('Incomplete controller lighting response.')
        # Native DLL strips the report ID before decoding; HIDAPI retains it.
        values = list(response[13:17]) + [int.from_bytes(response[19:22], 'big')]
        if values[0] not in (0, 1) or not 0 <= values[1] <= 100:
            raise OSError('Invalid controller lighting response.')
        return values

    def send(self, values):
        enabled, brightness, speed, effect, color = values
        self.command(0x4b, bytes([1, 1]) + color.to_bytes(3, 'big'))
        self.command(0x4c, bytes([1, enabled, brightness, speed, effect, 0]))

    def set_color(self, color):
        self.active = True
        self.current = [1, self.original[1] or 100, self.original[2], 0, int(color[1:], 16)]
        self.send(self.current)

    def restore(self):
        if self.active:
            self.send(self.original)
            self.active = False

    def close(self):
        try:
            self.restore()
        finally:
            self.device.close()


class LightingConnections:
    """Refresh supported interfaces without letting one failure stop the others."""
    def __init__(self, backup_path, discover=None, create=None):
        self.backup_path = backup_path
        self.discover = discover or enumerate_lighting
        self.create = create or HidLightingDriver
        self.drivers, self.errors = {}, []

    def refresh(self):
        self.errors = []
        try:
            paths = self.discover()
        except Exception as error:
            self.errors.append(str(error))
            return
        for index, driver in list(self.drivers.items()):
            if paths.get(index) != driver.path:
                self.drivers.pop(index)
                try:
                    driver.close()
                except OSError:
                    pass
        for index, path in paths.items():
            if index not in self.drivers:
                try:
                    self.drivers[index] = self.create(path, self.backup_path)
                except Exception as error:
                    self.errors.append(f'XInput {index + 1}: {error}')

    def close(self):
        for driver in self.drivers.values():
            try:
                driver.close()
            except OSError:
                pass
        self.drivers.clear()
