"""LED-only Machenike adapter and XInput rumble, isolated from the Tk process.

Lighting calls are adapted from G5Studio/NativeBridge.cs. No profile transaction,
mapping, gyro, stick or trigger functions are loaded. Motor routing follows
freq_to_rumbleV7.py: sub-bass/bass primarily drive the left motor.
"""
import ctypes
import hashlib
import json
import math
import multiprocessing as mp
from pathlib import Path
from queue import Empty, Full
import time

from color_tools import mix_color

VENDOR_PATH = Path(r'C:\Program Files\MACHENIKE-GamePad\MachenikePad.dll')
VENDOR_HASH = '7F1781322284D0BEF6CDFA8C7FA948BE8B8568ADFAB2E4F353D6E6C1C73C5952'
DEFAULT_CONTROLLER = {'led_enabled': False, 'rumble_enabled': False, 'index': 0, 'gain': 0.8, 'threshold': 0.15, 'grouped': False, 'groups': []}
CONTROLLER_IDS = [f'controller:{index}' for index in range(4)]


def validate_config(config):
    if (type(config.get('led_enabled')) is not bool or type(config.get('rumble_enabled')) is not bool or
        type(config.get('index')) is not int or not 0 <= config['index'] < 4 or
        not all(isinstance(config.get(key), (int, float)) and math.isfinite(config[key]) and 0 <= config[key] <= 1 for key in ('gain', 'threshold'))):
        raise ValueError('Invalid controller effect settings.')
    grouped = config.get('grouped', False)
    groups = config.get('groups', [])
    if type(grouped) is not bool or not isinstance(groups, list) or len(groups) > 4:
        raise ValueError('Invalid controller setting groups.')
    occupied = set()
    normalized = []
    for group in groups:
        members = group.get('members')
        if not isinstance(members, list) or any(key not in CONTROLLER_IDS + ['*'] for key in members):
            raise ValueError('Invalid controller group membership.')
        expanded = set(CONTROLLER_IDS if '*' in members else members)
        if occupied & expanded:
            raise ValueError('Each controller can belong to only one settings set.')
        occupied |= expanded
        if type(group.get('rumble_enabled')) is not bool or not all(isinstance(group.get(key), (int, float)) and math.isfinite(group[key]) and 0 <= group[key] <= 1 for key in ('gain', 'threshold', 'color_min', 'color_max')) or group['color_max'] - group['color_min'] < 0.01 - 1e-9:
            raise ValueError('Invalid controller group response settings.')
        name = group.get('name')
        if not isinstance(name, str) or not name.strip() or len(name) > 32:
            raise ValueError('Controller set names must have 1–32 characters.')
        normalized.append({key: group[key] for key in ('name', 'members', 'rumble_enabled', 'gain', 'threshold', 'color_min', 'color_max')})
    return {**{key: config[key] for key in ('led_enabled', 'rumble_enabled', 'index', 'gain', 'threshold')}, 'grouped': grouped, 'groups': normalized}


def controller_group(config, index):
    if config.get('grouped'):
        key = f'controller:{index}'
        for group in config.get('groups', []):
            if '*' in group['members'] or key in group['members']:
                return group
    return None


def controller_reactive(config, index, reactive):
    group = controller_group(config, index)
    return {**reactive, 'color_min': group['color_min'], 'color_max': group['color_max']} if group else reactive


class Vibration(ctypes.Structure):
    _fields_ = [('left', ctypes.c_ushort), ('right', ctypes.c_ushort)]


class XInputDriver:
    def __init__(self):
        self.dll = None
        for name in ('xinput1_4.dll', 'xinput9_1_0.dll'):
            try:
                self.dll = ctypes.WinDLL(name)
                break
            except OSError:
                pass
        if self.dll is None:
            raise RuntimeError('Windows XInput is unavailable.')
        self.dll.XInputGetState.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        self.dll.XInputGetState.restype = ctypes.c_uint32
        self.dll.XInputSetState.argtypes = [ctypes.c_uint32, ctypes.POINTER(Vibration)]
        self.dll.XInputSetState.restype = ctypes.c_uint32

    def connected(self, index):
        return self.dll.XInputGetState(index, ctypes.create_string_buffer(64)) == 0

    def set(self, index, left, right):
        values = Vibration(round(max(0, min(1, left)) * 65535), round(max(0, min(1, right)) * 65535))
        return self.dll.XInputSetState(index, ctypes.byref(values)) == 0


class LightingDriver:
    def __init__(self, stop_event, backup_path):
        if not VENDOR_PATH.is_file():
            raise RuntimeError('MACHENIKE-GamePad vendor DLL not installed.')
        if hashlib.sha256(VENDOR_PATH.read_bytes()).hexdigest().upper() != VENDOR_HASH:
            raise RuntimeError('Vendor DLL differs from the G5 Studio version.')
        self.dll = ctypes.CDLL(str(VENDOR_PATH))
        self.dll.dllInit.argtypes = []
        self.dll.dllInit.restype = ctypes.c_ubyte
        self.dll.GetLightProperty.argtypes = [ctypes.c_void_p]
        self.dll.GetLightProperty.restype = ctypes.c_ubyte
        self.dll.SetLightProperty.argtypes = [ctypes.c_void_p]
        self.dll.SetLightProperty.restype = ctypes.c_ubyte
        if not self.dll.dllInit():
            raise RuntimeError('LED interface unavailable. Use USB PC mode and close other controller apps.')
        if stop_event.wait(2):
            raise RuntimeError('LED connection cancelled.')
        self.original = self.read()
        Path(backup_path).write_text(json.dumps({'vendor_sha256': VENDOR_HASH, 'lighting': self.original}), encoding='utf-8')
        self.active = False

    def read(self):
        buffer = (ctypes.c_int * 8)(*([-123456789] * 8))
        if not self.dll.GetLightProperty(ctypes.cast(buffer, ctypes.c_void_p)):
            raise RuntimeError('No LED readback. Connect USB PC mode and close G5 Studio / the official app.')
        values = list(buffer)[:5]
        if values[0] not in (0, 1) or not 0 <= values[1] <= 100 or not 0 <= values[4] <= 0xffffff:
            raise RuntimeError('No valid LED readback. Check the USB configuration interface.')
        return values

    def send(self, values):
        # Match G5 Studio's Windows x64 by-value structure alignment.
        storage = ctypes.create_string_buffer(6 * 4 + 15)
        address = (ctypes.addressof(storage) + 15) & ~15
        payload = (ctypes.c_int * 6).from_address(address)
        payload[:] = values
        if not self.dll.SetLightProperty(ctypes.c_void_p(address)):
            raise RuntimeError('Controller rejected the LED command.')

    def set_color(self, color):
        self.active = True
        self.send([1, self.original[1] or 100, self.original[2], 0, int(color[1:], 16), 0])

    def restore(self):
        if self.active:
            self.send([*self.original, 0])
            self.active = False


def motor_levels(metrics, config):
    if not config['rumble_enabled'] or not metrics.get('rumble_playing', metrics.get('playing')):
        return 0.0, 0.0
    left = max(0.0, min(1.0, metrics.get('rumble_left', 0)))
    right = max(0.0, min(1.0, metrics.get('rumble_right', 0)))
    if left + right < config['threshold']:
        return 0.0, 0.0
    return left * config['gain'], right * config['gain']


class ControllerOutput:
    """Native routing with injectable devices for regression tests."""
    def __init__(self, rumble, lighting=None):
        self.rumble = rumble
        self.lighting = lighting
        self.previous_index = None
        self.rumble_active = False
        self.last_color = None
        self.last_led_time = -1
        self.rumble_error = ''

    def update(self, metrics, config, low, high, amount, now):
        levels = self.update_motors(metrics, config)
        self.update_lighting(config, low, high, amount, now)
        return levels

    def update_motors(self, metrics, config):
        index = config['index']
        if self.rumble_active and self.previous_index != index:
            self.rumble.set(self.previous_index, 0, 0)
        self.previous_index = index
        left, right = motor_levels(metrics, config)
        self.rumble_error = ''
        if config['rumble_enabled'] or self.rumble_active:
            if self.rumble.set(index, left, right) is False:
                self.rumble_error = f'XInput {index + 1}: rumble command rejected or disconnected'
                left = right = 0.0
        self.rumble_active = config['rumble_enabled']
        return left, right

    def update_lighting(self, config, low, high, amount, now):
        if self.lighting:
            if config['led_enabled']:
                color = mix_color(low, high, amount)
                if color != self.last_color and now - self.last_led_time >= 0.1:
                    self.lighting.set_color(color)
                    self.last_color, self.last_led_time = color, now
            elif self.last_color is not None:
                self.lighting.restore()
                self.last_color = None

    def close(self):
        if self.previous_index is not None and self.rumble_active:
            self.rumble.set(self.previous_index, 0, 0)
        if self.lighting:
            self.lighting.restore()


class ControllerFleet:
    """Route each XInput slot to its own rumble and lighting interfaces."""
    def __init__(self, rumble, lighting=None):
        self.outputs = {index: ControllerOutput(rumble) for index in range(4)}
        self.multiple_lights = isinstance(lighting, dict)
        if self.multiple_lights:
            for index, driver in lighting.items():
                self.outputs[index].lighting = driver
        self.lighting = lighting
        self.owner = None
        self.errors = []

    def update(self, packet, now, rumble=True, lighting=True):
        config = packet['config']
        selected = config['index']
        if not self.multiple_lights and self.owner != selected:
            if self.owner is not None and self.outputs[self.owner].lighting:
                self.outputs[self.owner].lighting.restore()
                self.outputs[self.owner].lighting = None
            self.owner = selected
            self.outputs[selected].lighting = self.lighting
            self.outputs[selected].last_color = None
            self.outputs[selected].last_led_time = -1
        targeted = packet.get('device_metrics')
        result = {}
        self.errors = []
        led_jobs = []
        for index, output in self.outputs.items():
            if self.multiple_lights and output.lighting is not self.lighting.get(index):
                output.lighting = self.lighting.get(index)
                output.last_color, output.last_led_time = None, -1
            key = f'controller:{index}'
            metrics = targeted.get(key, {'playing': False}) if targeted is not None else packet['metrics'] if index == selected else {'playing': False}
            legacy = targeted is None and index == selected
            effective = {**config, 'index': index,
                'rumble_enabled': config['rumble_enabled'] and metrics.get('rumble_assigned', legacy),
                'led_enabled': config['led_enabled'] and (self.multiple_lights or index == selected) and metrics.get('color_assigned', legacy)}
            group = controller_group(config, index)
            if group:
                effective.update(gain=group['gain'], threshold=group['threshold'], rumble_enabled=effective['rumble_enabled'] and group['rumble_enabled'])
            amount = packet.get('device_amounts', {}).get(key, packet['amount'] if legacy else 0)
            color = packet.get('device_colors', {}).get(key, metrics.get('color'))
            low, high = (color, color) if color else (packet['low'], packet['high'])
            result[index] = output.update_motors(metrics, effective) if rumble else (0, 0)
            if output.rumble_error:
                self.errors.append(output.rumble_error)
            if lighting:
                led_jobs.append((index, output, effective, low, high, amount))
        for index, output, effective, low, high, amount in led_jobs:
            try:
                output.update_lighting(effective, low, high, amount, now)
            except OSError as error:
                if not self.multiple_lights or output.lighting is None:
                    raise
                self.errors.append(f'XInput {index + 1} LEDs: {error}')
                failed = self.lighting.pop(index, None)
                output.lighting, output.last_color = None, None
                if hasattr(failed, 'close'):
                    try:
                        failed.close()
                    except OSError:
                        pass
        return result

    def close(self):
        failures = []
        for output in self.outputs.values():
            try:
                output.close()
            except Exception as error:
                failures.append(str(error))
        if failures:
            raise RuntimeError('; '.join(failures))


def _latest(queue, value):
    try:
        queue.put_nowait(value)
    except Full:
        try:
            queue.get_nowait()
        except Empty:
            pass
        try:
            queue.put_nowait(value)
        except Full:
            pass


def _worker(commands, status, stop_event, initial_config, backup_path):
    output = None
    leds = None
    try:
        rumble = XInputDriver()
        led_status = 'LED sync off'
        if initial_config['led_enabled']:
            try:
                from controller_leds import LEDWorker
                leds = LEDWorker(stop_event, backup_path)
                leds.start()
            except Exception as error:
                led_status = f'LED: {error}'
        output = ControllerFleet(rumble, {})
        last_packet = None
        last_received = time.monotonic()
        last_report = 0
        parent = mp.parent_process()
        while not stop_event.is_set() and (parent is None or parent.is_alive()):
            try:
                last_packet = commands.get(timeout=0.05)
                last_received = time.monotonic()
            except Empty:
                pass
            if last_packet is None:
                continue
            packet = dict(last_packet)
            if time.monotonic() - last_received > 0.5:
                packet['metrics'] = {'playing': False}
                packet['amount'] = 0
                packet['device_metrics'] = {}
            motors = output.update(packet, time.monotonic(), lighting=False)
            if leds:
                leds.publish(packet)
            if time.monotonic() - last_report > 0.1:
                led_indices = []
                if leds:
                    led_state = leds.status
                    led_status, led_indices = led_state['text'], led_state['indices']
                found = [index + 1 for index in range(4) if rumble.connected(index)]
                assigned = [index for index in range(4) if output.outputs[index].rumble_active]
                if not packet['config']['rumble_enabled']:
                    rumble_status = 'Rumble off'
                elif not assigned:
                    rumble_status = 'No rumble assigned: enable For: Rumble and At: controller'
                else:
                    rumble_status = 'Rumble ' + '; '.join(f'{i + 1}: L{motors[i][0]:.0%}/R{motors[i][1]:.0%}' for i in assigned)
                if output.errors:
                    rumble_status += ' · ' + '; '.join(output.errors)
                _latest(status, {'text': f'{led_status} · XInput connected: {", ".join(map(str, found)) or "none"} · {rumble_status}', 'motors': motors[packet['config']['index']], 'led_connected': bool(led_indices), 'led_indices': led_indices})
                last_report = time.monotonic()
    except Exception as error:
        _latest(status, {'text': str(error), 'motors': (0, 0)})
    finally:
        if output:
            try:
                output.close()
            except Exception as error:
                _latest(status, {'text': f'LED restore could not be confirmed: {error}', 'motors': (0, 0)})
        if leds:
            leds.close()


class ControllerBridge:
    def __init__(self, backup_path):
        self.backup_path = str(backup_path)
        self.process = None
        self.status = 'Controller effects off'
        self.motors = (0, 0)
        self.led_connected = False
        self.led_indices = []

    def start(self, config):
        config = validate_config(config)
        self.close()
        context = mp.get_context('spawn')
        self.commands = context.Queue(maxsize=1)
        self.responses = context.Queue(maxsize=4)
        self.stop_event = context.Event()
        self.process = context.Process(target=_worker, args=(self.commands, self.responses, self.stop_event, dict(config), self.backup_path), daemon=True)
        self.process.start()
        self.status = 'Connecting controller interfaces…'

    def update(self, metrics, config, low, high, amount, device_metrics=None, device_amounts=None, device_colors=None):
        if self.process is None:
            return
        _latest(self.commands, {'metrics': metrics, 'config': config, 'low': low, 'high': high, 'amount': amount,
            'device_metrics': device_metrics, 'device_amounts': device_amounts or {}, 'device_colors': device_colors or {}})
        try:
            while True:
                reply = self.responses.get_nowait()
                self.status, self.motors = reply['text'], reply['motors']
                self.led_connected = reply.get('led_connected', False)
                self.led_indices = reply.get('led_indices', [])
        except Empty:
            pass
        if not self.process.is_alive() and self.process.exitcode:
            self.status = 'Controller bridge stopped. Reconnect to try again.'

    def close(self):
        if self.process is not None:
            self.stop_event.set()
            self.process.join(timeout=3)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(timeout=1)
            for queue in (self.commands, self.responses):
                queue.cancel_join_thread()
                queue.close()
            self.process = None
        self.status = 'Controller effects off'
        self.motors = (0, 0)
        self.led_connected = False
        self.led_indices = []
