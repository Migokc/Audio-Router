"""Load PortAudio only when audio discovery or playback requests it."""
import importlib
import threading


class AudioBackend:
    def __init__(self):
        self._module = None
        self._lock = threading.Lock()

    def __getattr__(self, name):
        if self._module is None:
            with self._lock:
                if self._module is None:
                    self._module = importlib.import_module('sounddevice')
        return getattr(self._module, name)


sd = AudioBackend()
