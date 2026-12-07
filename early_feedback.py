"""Keep extraction feedback visible until the Qt loading screen has rendered."""
import sys


class EarlyFeedback:
    def __init__(self, backend=None):
        self.backend, self.closed = backend, False

    def is_alive(self):
        return not self.closed and self.backend is not None and self.backend.is_alive()

    def update(self, message):
        try:
            if self.is_alive():
                self.backend.update_text('AR:' + message.replace('\r', ' ').replace('\n', ' '))
        except (OSError, RuntimeError):
            pass

    def close(self):
        if self.closed: return
        self.closed = True
        try:
            if self.backend is not None: self.backend.close()
        except (OSError, RuntimeError):
            pass


def connect():
    if getattr(sys, 'frozen', False):
        try:
            import pyi_splash
            return EarlyFeedback(pyi_splash)
        except ImportError:
            pass
    return EarlyFeedback()


feedback = connect()
