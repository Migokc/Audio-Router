"""Responsive startup screen shown before importing the audio engine."""
import os
from pathlib import Path
import sys
import threading
import traceback

from PySide6.QtCore import QObject, Property, Signal, Slot, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QFont, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle
from early_feedback import feedback

ROOT = Path(__file__).resolve().parent
_configured = False


def create_shell():
    global _configured
    if QGuiApplication.instance() is None and os.name == 'nt':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Migokc.AudioRouter')
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setApplicationName('Audio Router')
    app.setOrganizationName('AudioRouter')
    app.setFont(QFont('Segoe UI', 10))
    app.setWindowIcon(QIcon(str(ROOT / 'assets' / 'AudioRouter.ico')))
    if not _configured:
        QQuickStyle.setStyle('Basic')
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        _configured = True
    return app


class LoadingScreen(QObject):
    statusChanged = Signal()
    busyChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._status, self._busy = 'Starting Audio Router…', True
        self.engine = QQmlApplicationEngine(self)
        self.engine.rootContext().setContextProperty('startup', self)
        self.errors = []
        self.engine.warnings.connect(lambda items: self.errors.extend(e.toString() for e in items))
        self.engine.load(QUrl.fromLocalFile(str(ROOT / 'qml' / 'Loading.qml')))
        if not self.engine.rootObjects():
            raise RuntimeError('The loading window could not open.\n' + '\n'.join(self.errors))
        self.window = self.engine.rootObjects()[0]
        self.window.frameSwapped.connect(feedback.close)

    status = Property(str, lambda self: self._status, notify=statusChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)

    @Slot(str)
    def set_status(self, value):
        self._status = value
        self.statusChanged.emit()

    @Slot()
    def finish(self):
        feedback.close()
        if self._busy:
            self._busy = False
            self.busyChanged.emit()
        self.window.setVisible(False)


def initialize_manager(report):
    report('Loading audio engine…')
    from manager_core import Manager
    core = Manager(progress=report, defer_discovery=True)
    try:
        report('Starting local website…')
        if core.run_server:
            core.ensure_server()
        return core
    except Exception:
        core.close()
        raise


class Bootstrap(QObject):
    progress = Signal(str)
    ready = Signal(object)
    failed = Signal(str)
    initialized = Signal(bool)

    def __init__(self, factory=initialize_manager, parent=None):
        super().__init__(parent)
        self.factory = factory
        self.screen = LoadingScreen(self)
        self.manager_engine = self.bridge = self.core = None
        self.failure = ''
        self.worker = None
        self.progress.connect(self.screen.set_status, Qt.QueuedConnection)
        self.ready.connect(self._complete, Qt.QueuedConnection)
        self.failed.connect(self._failed, Qt.QueuedConnection)

    @Slot()
    def begin(self):
        if self.worker is not None:
            return
        def work():
            try:
                self.ready.emit(self.factory(self.progress.emit))
            except Exception:
                self.failed.emit(traceback.format_exc())
        self.worker = threading.Thread(target=work, name='AudioRouter-startup', daemon=True)
        self.worker.start()

    @Slot(object)
    def _complete(self, core):
        self.core = core
        try:
            self.screen.set_status('Building manager interface…')
            from qt_manager import create_application
            app, self.manager_engine, self.bridge = create_application(core)
            (core.directory / '.editor.pid').write_text(str(os.getpid()))
            window = self.manager_engine.rootObjects()[0]
            window.frameSwapped.connect(self.screen.finish, Qt.QueuedConnection)
            # Occluded/minimized windows may not emit a rendered frame.
            QTimer.singleShot(2500, self.screen.finish)
            self.initialized.emit(True)
        except Exception:
            core.close()
            self._failed(traceback.format_exc())

    @Slot(str)
    def _failed(self, detail):
        self.failure = detail
        self.screen.finish()
        self.initialized.emit(False)


def run_manager():
    app = create_shell()
    app.setQuitOnLastWindowClosed(False)
    boot = Bootstrap(parent=app)
    def loaded(ok):
        if ok:
            app.setQuitOnLastWindowClosed(True)
        else:
            app.exit(1)
    boot.initialized.connect(loaded)
    QTimer.singleShot(0, boot.begin)
    result = app.exec()
    if boot.failure:
        raise RuntimeError(boot.failure)
    return result
