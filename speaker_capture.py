"""Bounded Windows speaker loopback capture; never records to disk."""
from queue import Empty, Full, Queue
import re
import numpy as np


def endpoint_name(name):
    return re.sub(r'\s*\[loopback\]\s*$', '', name, flags=re.I).strip().casefold()


def find_loopback(selected_name, devices):
    selected = endpoint_name(selected_name)
    candidates = [d for d in devices if endpoint_name(d['name']) == selected]
    if not candidates and len(selected) >= 16:
        candidates = [d for d in devices if endpoint_name(d['name']).startswith(selected) or selected.startswith(endpoint_name(d['name']))]
    if len(candidates) != 1:
        raise RuntimeError('Cannot uniquely match Spk 1 to a loopback input. Select its Windows WASAPI entry.')
    return candidates[0]


class SpeakerCapture:
    def __init__(self, selected_name, block_size=1024):
        self.selected_name, self.block_size = selected_name, block_size
        self.blocks = Queue(maxsize=1)
        self.manager = self.stream = None

    def __enter__(self):
        try:
            import pyaudiowpatch as backend
        except ImportError as error:
            raise RuntimeError('Realtime needs PyAudioWPatch in this experiment’s virtual environment.') from error
        self.backend = backend
        try:
            self.manager = backend.PyAudio()
            device = find_loopback(self.selected_name, list(self.manager.get_loopback_device_info_generator()))
            self.sample_rate = int(device['defaultSampleRate'])
            self.channels = int(device['maxInputChannels'])
            if self.channels < 1:
                raise RuntimeError('Selected speaker has no loopback channels.')
            self.stream = self.manager.open(format=backend.paFloat32, channels=self.channels,
                rate=self.sample_rate, input=True, input_device_index=device['index'],
                frames_per_buffer=self.block_size, stream_callback=self.callback, start=False)
            self.stream.start_stream()
            return self
        except Exception:
            self.close()
            raise

    def callback(self, data, _frames, _time_info, _status):
        if data:
            samples = np.frombuffer(data, dtype=np.float32).reshape(-1, self.channels).copy()
            try:
                self.blocks.put_nowait(samples)
            except Full:
                try:
                    self.blocks.get_nowait()
                except Empty:
                    pass
                try:
                    self.blocks.put_nowait(samples)
                except Full:
                    pass
        return None, self.backend.paContinue

    def read_latest(self, timeout=0.1):
        try:
            return self.blocks.get(timeout=timeout)
        except Empty:
            return None

    def close(self):
        try:
            if self.stream is not None:
                try:
                    self.stream.stop_stream()
                finally:
                    self.stream.close()
        finally:
            if self.manager is not None:
                self.manager.terminate()
            self.stream = self.manager = None

    def __exit__(self, *_args):
        self.close()
