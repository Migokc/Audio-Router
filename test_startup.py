"""Exercise the real loading window, animation and background initialization."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QPA_FONTDIR', os.path.join(os.environ.get('SystemRoot', 'C:/Windows'), 'Fonts'))
import threading
import time
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PySide6.QtCore import QObject, QCoreApplication, QEvent
from PySide6.QtGui import QIcon
from PySide6.QtTest import QSignalSpy, QTest
from startup import Bootstrap, create_shell, ROOT
from test_manager import make_manager
from early_feedback import EarlyFeedback


class StartupTests(unittest.TestCase):
    def test_early_indicator_stays_open_until_qt_has_rendered_and_closes_once(self):
        class Native:
            calls = []
            def is_alive(self): return True
            def update_text(self, value): self.calls.append(value)
            def close(self): self.calls.append('closed')
        native = Native()
        feedback = EarlyFeedback(native)
        feedback.update('Opening\ninterface')
        self.assertEqual(native.calls, ['AR:Opening interface'])
        with patch('startup.feedback', feedback):
            self.boot = Bootstrap(lambda _report: None)
            self.assertFalse(feedback.closed)
            QTest.qWait(80)
            self.assertTrue(feedback.closed)
            self.boot.screen.finish()
        self.assertEqual(native.calls.count('closed'), 1)

    def setUp(self):
        self.app = create_shell()
        self.folder = TemporaryDirectory()
        self.boot = self.core = None

    def wait_ready(self, spy):
        # QSignalSpy.wait can hold the Python GIL on this Qt build. Pump Qt
        # while releasing the GIL so the Python initialization thread can run.
        deadline = time.monotonic() + 5
        while spy.count() == 0 and time.monotonic() < deadline:
            self.app.processEvents()
            threading.Event().wait(0.005)
        self.assertGreater(spy.count(), 0, self.boot.failure)

    def tearDown(self):
        if self.boot:
            if self.boot.worker: self.boot.worker.join(5)
            if self.boot.bridge: self.boot.bridge.shutdown()
            if self.boot.manager_engine: self.boot.manager_engine.deleteLater()
            self.boot.screen.finish()
            self.boot.deleteLater()
        if self.core:
            self.core.close()
            self.core.executor.shutdown(wait=True)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        self.folder.cleanup()

    def test_loading_wheel_keeps_rotating_while_initialization_waits_then_opens_manager(self):
        entered, release = threading.Event(), threading.Event()
        self.core = make_manager(self.folder.name)
        def factory(report):
            report('Waiting for test audio devices')
            entered.set()
            if not release.wait(5): raise RuntimeError('Test did not release startup')
            return self.core
        self.boot = Bootstrap(factory)
        done, progress = QSignalSpy(self.boot.initialized), QSignalSpy(self.boot.progress)
        self.boot.begin()
        self.assertTrue(entered.wait(2))
        try:
            wheel = self.boot.screen.window.findChild(QObject, 'loadingWheel')
            QTest.qWait(50)
            first = wheel.property('rotation')
            QTest.qWait(100)
            self.assertNotEqual(wheel.property('rotation'), first)
            self.assertTrue(self.boot.screen.window.isVisible())
            self.assertTrue(self.boot.screen.window.property('artworkReady'))
            self.assertGreaterEqual(progress.count(), 1)
            self.assertEqual(done.count(), 0)
        finally: release.set()
        self.wait_ready(done)
        self.assertTrue(done.at(0)[0])
        self.assertTrue(self.boot.manager_engine.rootObjects()[0].isVisible())
        QTest.qWait(100)
        self.assertFalse(self.boot.screen.window.isVisible())
        self.assertFalse(self.boot.screen.errors, self.boot.screen.errors)

    def test_startup_errors_close_loading_window_and_report_failure(self):
        def fail(_report): raise RuntimeError('Simulated initialization failure')
        self.boot = Bootstrap(fail)
        done = QSignalSpy(self.boot.initialized)
        self.boot.begin()
        self.wait_ready(done)
        self.assertFalse(done.at(0)[0])
        self.assertIn('Simulated initialization failure', self.boot.failure)
        self.assertFalse(self.boot.screen.window.isVisible())
        self.assertIsNone(self.boot.bridge)

    def test_window_and_executable_icon_contains_multiple_readable_sizes(self):
        icon = QIcon(str(ROOT / 'assets' / 'AudioRouter.ico'))
        self.assertFalse(self.app.windowIcon().isNull())
        sizes = {size.width() for size in icon.availableSizes()}
        self.assertTrue({16, 24, 32, 48, 64, 128, 256}.issubset(sizes), sizes)
        for size in (16, 32, 128, 256):
            self.assertFalse(icon.pixmap(size, size).isNull())


if __name__ == '__main__': unittest.main()
