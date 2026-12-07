"""One callback mixer per output; file analysis runs in the players' workers."""
from collections import deque
import math
import os
import ctypes
import threading
import time
from weakref import WeakKeyDictionary

import numpy as np
from audio_backend import sd


def resample_poly(*args, **kwargs):
    # Loading the manager does not need the large SciPy signal package. The
    # output-preparation worker imports it only for a rate conversion.
    from scipy.signal import resample_poly as implementation
    return implementation(*args, **kwargs)


class AudioThread:
    """Each WASAPI control thread must own a Windows COM apartment."""
    def __enter__(self):
        self.initialized = False
        if os.name == 'nt':
            self.ole = ctypes.WinDLL('ole32')
            self.ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            self.ole.CoInitializeEx.restype = ctypes.c_long
            result = self.ole.CoInitializeEx(None, 0)
            if result not in (0, 1, -2147417850):  # already initialized in another mode
                raise OSError(f'Windows audio thread initialization failed: {result}')
            self.initialized = result in (0, 1)
        return self

    def __exit__(self, *_args):
        if self.initialized:
            self.ole.CoUninitialize()


class Group:
    def __init__(self):
        self.gate = threading.Event()
        self.master = None


class Voice:
    def __init__(self, player, audio, rate, group):
        self.player, self.audio, self.rate, self.group = player, audio, rate, group
        self.cursor = round(player._pos * rate / player._sr)
        self.revision = player._seek_revision
        self.history = deque(maxlen=64)
        self.rendered_end = False

    def position(self, now=None, extend=False):
        now = time.monotonic() if now is None else now
        revision = self.player._seek_revision
        points = [point for point in tuple(self.history) if point[3] == revision]
        if not points:
            return self.player._pos / self.player._sr
        chosen = points[0]
        for point in reversed(points):
            if point[0] <= now:
                chosen = point
                break
        when, position, duration, _ = chosen
        elapsed = max(0, now - when)
        if not (extend and self.rendered_end and self.player.state != 'paused'):
            elapsed = min(elapsed, duration)
        result = position + elapsed
        return result if extend else min(result, self.player.duration_sec)


class SilentVoice:
    def __init__(self, player, group):
        self.player, self.group = player, group
        self.reanchor()

    def reanchor(self):
        self.anchor = time.monotonic()
        self.start = self.player._pos / self.player._sr
        self.revision = self.player._seek_revision

    def position(self, now=None):
        now = time.monotonic() if now is None else now
        if self.revision != self.player._seek_revision:
            self.reanchor()
        master = self.group.master
        if master is not None and not master.player._stop_evt.is_set() and master.player.state != 'paused':
            position = master.position(now, extend=True)
        else:
            position = self.start + max(0, now - self.anchor)
        return min(position, self.player.duration_sec)


class Output:
    def __init__(self, device, rate, channels, settings):
        self.device, self.rate, self.channels = device, rate, channels
        self.voices = ()
        self.underflows = 0
        self.callbacks = 0
        self.max_callback_seconds = 0.0
        self.scratch = np.empty((8192, channels), dtype='float32')
        self.stream = sd.OutputStream(device=device, samplerate=rate, channels=channels,
            dtype='float32', blocksize=0, latency=0.1, callback=self.callback, **settings)

    def callback(self, outdata, frames, timing, status):
        started = time.monotonic()
        if status.output_underflow:
            self.underflows += 1
        outdata.fill(0)
        dac = started + max(0, timing.outputBufferDacTime - timing.currentTime)
        for voice in self.voices:
            player = voice.player
            if player._stop_evt.is_set() or not player._pause_evt.is_set() or not player._play_gate.is_set():
                continue
            if voice.revision != player._seek_revision:
                voice.cursor = round(player._pos * self.rate / player._sr)
                voice.revision = player._seek_revision
                voice.rendered_end = False
            position = voice.cursor
            count = min(frames, max(0, len(voice.audio) - position))
            if not count:
                continue
            # Preallocated scratch avoids large allocations in the audio callback.
            for begin in range(0, count, len(self.scratch)):
                size = min(count - begin, len(self.scratch))
                scratch = self.scratch[:size]
                np.multiply(voice.audio[position + begin:position + begin + size], player.volume, out=scratch)
                np.add(outdata[begin:begin + size], scratch, out=outdata[begin:begin + size])
            voice.history.append((dac, position / self.rate, count / self.rate, voice.revision))
            voice.cursor += count
            voice.rendered_end = voice.cursor >= len(voice.audio)
        np.clip(outdata, -1, 1, out=outdata)
        self.callbacks += 1
        self.max_callback_seconds = max(self.max_callback_seconds, time.monotonic() - started)

    def close(self):
        try:
            self.stream.abort()
        finally:
            self.stream.close()


class PlaybackHub:
    def __init__(self):
        self.lock = threading.RLock()
        self.outputs = {}
        self.groups = WeakKeyDictionary()
        self.completed_underflows = 0

    def diagnostics(self):
        with self.lock:
            return len(self.outputs), self.completed_underflows + sum(output.underflows for output in self.outputs.values())

    def group_for(self, barrier):
        if barrier is None:
            return Group()
        with self.lock:
            if barrier not in self.groups:
                self.groups[barrier] = Group()
            return self.groups[barrier]

    def prepare(self, player, device, group):
        info = sd.query_devices(device)
        rate = int(info['default_samplerate'])
        channels = min(2, int(info['max_output_channels']))
        key = (id(player._audio), rate, channels)
        if key not in player._render_cache:
            data = player._audio
            if rate != player._sr:
                divisor = math.gcd(rate, player._sr)
                data = resample_poly(data, rate // divisor, player._sr // divisor, axis=0)
            if data.shape[1] == 1 and channels == 2:
                data = np.repeat(data, 2, axis=1)
            else:
                data = data[:, :channels]
            player._render_cache[key] = np.ascontiguousarray(data, dtype='float32')
        voice = Voice(player, player._render_cache[key], rate, group)
        settings = {}
        if 'WASAPI' in sd.query_hostapis(info['hostapi'])['name']:
            settings['extra_settings'] = sd.WasapiSettings(auto_convert=True)
        with self.lock:
            output = self.outputs.get(device)
            if output is None:
                output = Output(device, rate, channels, settings)
                self.outputs[device] = output
                output.voices = (voice,)
                try:
                    output.stream.start()
                except Exception:
                    self.outputs.pop(device)
                    output.close()
                    raise
            else:
                output.voices = (*output.voices, voice)
            if group.master is None or player.duration_sec > group.master.player.duration_sec:
                group.master = voice
            voice.output = output
        return voice

    def detach(self, voices):
        with self.lock:
            for device, output in list(self.outputs.items()):
                output.voices = tuple(voice for voice in output.voices if voice not in voices)
                if not output.voices:
                    self.outputs.pop(device)
                    self.completed_underflows += output.underflows
                    output.close()


PLAYBACK_HUB = PlaybackHub()
