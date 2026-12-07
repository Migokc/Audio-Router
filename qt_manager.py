"""Qt Quick manager. The audio engine has no Qt/Tk dependency."""
import json
import multiprocessing
import os
from pathlib import Path
import sys
import time
import weakref

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QDesktopServices, QFont
from PySide6.QtQml import QQmlApplicationEngine, QJSValue
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle

from app_runtime import DATA_DIR, RESOURCE_DIR
from audio_core import fmt_time
from audio_engine import PLAYBACK_HUB
from manager_core import Manager

_qt_configured = False


def variant(value):
    return value.toVariant() if isinstance(value, QJSValue) else value


class TrackObject(QObject):
    configChanged = Signal()
    playbackChanged = Signal()
    validChanged = Signal()

    def __init__(self, owner, track):
        super().__init__(owner)
        self._owner, self.track = weakref.ref(owner), track
        self._last_playback = None

    trackId = Property(str, lambda self: self.track.id, constant=True)
    valid = Property(bool, lambda self: self.track.alive, notify=validChanged)
    name = Property(str, lambda self: self.track.config['name'], notify=configChanged)
    filePath = Property(str, lambda self: self.track.config['path'], notify=configChanged)
    fileName = Property(str, lambda self: Path(self.track.config['path']).name if self.track.config['path'] else 'Drop audio here or click to browse', notify=configChanged)
    speaker = Property(str, lambda self: self.track.config['speaker'], notify=configChanged)
    realtime = Property(bool, lambda self: self.track.config['realtime'], notify=configChanged)
    gain = Property(float, lambda self: self.track.config['gain'], notify=configChanged)
    offset = Property(int, lambda self: self.track.config['offset_ms'], notify=configChanged)
    purposes = Property('QVariantList', lambda self: self.track.config['purposes'], notify=configChanged)
    targets = Property('QVariantList', lambda self: self.track.config['targets'], notify=configChanged)
    colors = Property('QVariantMap', lambda self: self.track.config['colors'], notify=configChanged)
    inputs = Property('QVariantMap', lambda self: self.track.config['signals'], notify=configChanged)
    tuning = Property('QVariantMap', lambda self: self.track.config['tuning'], notify=configChanged)
    loading = Property(bool, lambda self: self.track.loading, notify=configChanged)
    state = Property(str, lambda self: self.track.player.state, notify=playbackChanged)
    error = Property(str, lambda self: self.track.error or self.track.player.error, notify=playbackChanged)
    position = Property(float, lambda self: self.track.player.position_sec, notify=playbackChanged)
    duration = Property(float, lambda self: self.track.file_player.duration_sec, notify=playbackChanged)
    timeLabel = Property(str, lambda self: 'LIVE CAPTURE' if self.track.config['realtime'] else f'{fmt_time(self.track.player.position_sec)} / {fmt_time(self.track.file_player.duration_sec)}', notify=playbackChanged)
    volumeLevel = Property(float, lambda self: self.track.player.audio_meter[0], notify=playbackChanged)
    bassLevel = Property(float, lambda self: self.track.player.audio_meter[1], notify=playbackChanged)
    beatLevel = Property(float, lambda self: self.track.player.beat_meter, notify=playbackChanged)

    @Slot(str, 'QVariant')
    def setValue(self, key, value):
        owner = self._owner()
        if owner is not None:
            owner.call(owner.core.update_track, self.track.id, key, variant(value))

    @Slot(str)
    def transport(self, action):
        owner = self._owner()
        if owner is None: return
        methods = {'play': owner.core.play_track, 'pause': owner.core.pause_track, 'stop': owner.core.stop_track}
        if action in methods:
            owner.call(methods[action], self.track.id)
            self.playbackChanged.emit()

    def poll(self):
        player = self.track.player
        snapshot = (player.state, round(player.position_sec, 2), player.duration_sec, player.audio_meter, player.beat_meter, self.track.error, player.error)
        if snapshot != self._last_playback:
            self._last_playback = snapshot
            self.playbackChanged.emit()


class ManagerObject(QObject):
    tracksChanged = Signal()
    settingsChanged = Signal()
    devicesChanged = Signal()
    statusChanged = Signal()
    metersChanged = Signal()

    def __init__(self, core=None, parent=None):
        super().__init__(parent)
        self.core = core or Manager()
        self._tracks, self._retired = {}, []
        self._status = ''
        self.core.on_change = self._changed
        self._sync_tracks()
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    tracks = Property('QVariantList', lambda self: list(self._tracks.values()), notify=tracksChanged)
    speakers = Property('QVariantList', lambda self: self.core.speakers, constant=True)
    settings = Property('QVariantMap', lambda self: {k: v for k, v in self.core.settings.items() if k in ('text', 'background', 'background_high', 'reactive', 'controller', 'led_strip', 'master_gain')}, notify=settingsChanged)
    devices = Property('QVariantList', lambda self: self.core.catalog.known, notify=devicesChanged)
    controllers = Property('QVariantList', lambda self: [d for d in self.core.catalog.known if d.get('kind') == 'controller'], notify=devicesChanged)
    controllerGroups = Property('QVariantList', lambda self: self.core.settings['controller']['groups'], notify=settingsChanged)
    status = Property(str, lambda self: self.core.status, notify=statusChanged)
    roomUrl = Property(str, lambda self: self.core.site_url, notify=metersChanged)
    controllerStatus = Property(str, lambda self: self.core.bridge.status, notify=metersChanged)
    meters = Property('QVariantMap', lambda self: {k: self.core.metrics.get(k, 0) for k in ('volume', 'bass', 'beat')}, notify=metersChanged)
    position = Property(float, lambda self: self.core.position, notify=metersChanged)
    duration = Property(float, lambda self: self.core.total_duration, notify=metersChanged)
    timelineLabel = Property(str, lambda self: f'{fmt_time(self.core.position)} / {fmt_time(self.core.total_duration)}', notify=metersChanged)
    audioHealth = Property(str, lambda self: 'Outputs %s · Dropouts %s' % PLAYBACK_HUB.diagnostics(), notify=metersChanged)

    def call(self, method, *args):
        try:
            result = method(*args)
            self.core.status = 'Changes saved' if method.__name__ in ('update_track', 'update_global', 'set_group') else 'Ready'
            self.statusChanged.emit()
            return result
        except Exception as error:
            self.core.status = str(error)
            self.statusChanged.emit()
            return None

    def _sync_tracks(self):
        live = {track.id: track for track in self.core.tracks}
        for key in list(self._tracks):
            if key not in live:
                old = self._tracks.pop(key)
                old.validChanged.emit()
                self._retired.append(old)
        for key, track in live.items():
            if key not in self._tracks:
                self._tracks[key] = TrackObject(self, track)

    def _changed(self, kind, track_id=None):
        if kind == 'tracks':
            self._sync_tracks(); self.tracksChanged.emit()
        elif kind == 'track' and track_id in self._tracks:
            self._tracks[track_id].configChanged.emit()
            self._tracks[track_id].playbackChanged.emit()
        elif kind == 'devices': self.devicesChanged.emit()
        elif kind == 'settings':
            self.settingsChanged.emit()
            for track in self._tracks.values(): track.configChanged.emit()

    @Slot(result=QObject)
    def addTrack(self):
        track = self.call(self.core.add_track)
        return self._tracks.get(track.id) if track is not None else None

    @Slot(str)
    def removeTrack(self, track_id):
        self.call(self.core.remove_track, track_id)

    @Slot(str, result=QObject)
    def trackById(self, track_id):
        return self._tracks.get(track_id)

    @Slot(str, str)
    def loadFile(self, track_id, url):
        source = QUrl(url)
        path = source.toLocalFile() if source.isLocalFile() else url
        if source.scheme() and not source.isLocalFile() and not (len(source.scheme()) == 1 and ':' in url):
            self.core.status = 'Choose a local audio file.'; self.statusChanged.emit(); return
        self.call(self.core.load_file, track_id, path)

    @Slot(str, 'QVariant')
    def setValue(self, key, value):
        self.call(self.core.update_global, key, variant(value))

    @Slot(int, str, 'QVariant')
    def setGroup(self, index, field, value):
        self.call(self.core.set_group, index, field, variant(value))

    @Slot(str)
    def transport(self, action):
        methods = {'play': self.core.play_all, 'pause': self.core.pause_all, 'stop': self.core.stop_all}
        if action in methods: self.call(methods[action])

    @Slot(float)
    def seek(self, seconds):
        self.call(self.core.seek_all, seconds)

    @Slot()
    def testPulse(self):
        self.core.test_until = time.monotonic() + 3
        self.core.status = 'Three-second test pulse · no audio'
        self.statusChanged.emit()

    @Slot()
    def openRoom(self):
        QDesktopServices.openUrl(QUrl(self.core.site_url))

    @Slot()
    def reconnectController(self):
        if self.core.run_hardware:
            self.call(self.core.bridge.start, self.core.settings['controller'])

    @Slot()
    def tick(self):
        try:
            self.core.tick()
        except Exception as error:
            self.core.status = str(error)
        for track in self._tracks.values(): track.poll()
        if self._status != self.core.status:
            self._status = self.core.status
            self.statusChanged.emit()
        self.metersChanged.emit()

    @Slot()
    def shutdown(self):
        self.timer.stop()
        self.core.on_change = lambda *_args: None
        self.core.close()

    @Slot()
    def quit(self):
        self.shutdown()
        QGuiApplication.instance().quit()


def create_application(core=None):
    global _qt_configured
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setApplicationName('Audio Router')
    app.setOrganizationName('AudioRouter')
    app.setFont(QFont('Segoe UI', 10))
    if not _qt_configured:
        QQuickStyle.setStyle('Basic')
        # Ordinary controls also render on older GPUs without driver dependencies.
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
        _qt_configured = True
    engine = QQmlApplicationEngine()
    bridge = ManagerObject(core, engine)
    engine.managerBridge = bridge
    errors = []
    engine.warnings.connect(lambda warnings: errors.extend(error.toString() for error in warnings))
    engine.rootContext().setContextProperty('manager', bridge)
    engine.load(QUrl.fromLocalFile(str(RESOURCE_DIR / 'qml' / 'Main.qml')))
    if not engine.rootObjects():
        bridge.shutdown()
        raise RuntimeError('The Qt Quick manager could not load its interface.\n' + '\n'.join(errors))
    app.aboutToQuit.connect(bridge.shutdown)
    return app, engine, bridge


def main():
    multiprocessing.freeze_support()
    app, engine, bridge = create_application()
    (bridge.core.directory / '.editor.pid').write_text(str(os.getpid()))
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
