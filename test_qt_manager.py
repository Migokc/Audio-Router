"""Qt Quick interaction checks; no physical audio/controller devices are used."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QPA_FONTDIR', os.path.join(os.environ.get('SystemRoot', 'C:/Windows'), 'Fonts'))
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import soundfile as sf

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QEvent, QCoreApplication, QMimeData
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from qt_manager import create_application
from test_manager import make_manager


class QtManagerTests(unittest.TestCase):
    def test_audio_discovery_disables_play_and_refreshes_speaker_controls(self):
        track = self.core.tracks[0]
        self.core.audio_pending = True
        self.bridge.devicesChanged.emit(); self.app.processEvents()
        self.assertFalse(self.item('speaker-'+track.id).isEnabled())
        self.assertFalse(self.item('play-'+track.id).isEnabled())
        self.core.audio_pending = False
        self.bridge.devicesChanged.emit(); self.app.processEvents()
        self.assertTrue(self.item('speaker-'+track.id).isEnabled())
        self.assertTrue(self.item('play-'+track.id).isEnabled())

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.core = make_manager(self.folder.name)
        self.app, self.engine, self.bridge = create_application(self.core)
        self.bridge.timer.stop()
        self.root = self.engine.rootObjects()[0]
        self.root.setWidth(800); self.root.setHeight(600)
        self.engine.globalObject().setProperty('testUi', self.engine.newQObject(self.root))
        self.errors = []
        self.engine.warnings.connect(lambda items, errors=self.errors: errors.extend(e.toString() for e in items))
        self.app.processEvents()

    def tearDown(self):
        self.bridge.shutdown()
        self.core.executor.shutdown(wait=True)
        self.root.setVisible(False)
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        self.folder.cleanup()

    def evaluate(self, script):
        result = self.engine.evaluate(script)
        self.assertFalse(result.isError(), result.toString())
        self.app.processEvents()
        return result

    def track_window(self, track):
        self.engine.globalObject().setProperty('testTrack', self.engine.newQObject(self.bridge._tracks[track.id]))
        return self.evaluate('testUi.openTrackSettings(testTrack)').toQObject()

    def center(self, item):
        point = item.mapToScene(QPointF(item.width()/2, item.height()/2))
        return QPoint(round(point.x()), round(point.y()))

    def visual_items(self):
        pending = [self.root.contentItem()]
        while pending:
            item = pending.pop()
            yield item
            pending.extend(item.childItems())

    def item(self, name):
        return next((item for item in self.visual_items() if item.objectName()==name),None)

    def audio_file(self):
        path = Path(self.folder.name) / 'drums.wav'
        sf.write(path, np.zeros((48000*3,2),dtype='float32'),48000)
        return path

    def test_small_windows_reflow_tiles_and_keep_scrollable_access(self):
        grid = self.root.findChild(QObject,'trackGrid')
        for width,height in ((800,600),(640,480),(480,360)):
            self.root.setWidth(width); self.root.setHeight(height); self.app.processEvents()
            self.assertEqual(self.root.width(),width)
            self.assertLessEqual(self.root.minimumWidth(),480)
            self.assertLessEqual(grid.property('cellWidth'),grid.property('width')+1)
            self.assertGreaterEqual(grid.property('contentHeight'),grid.property('height'))
            tiles = [item for item in self.visual_items() if item.objectName().startswith('tile-')]
            self.assertTrue(tiles)
            for tile in tiles:
                self.assertLessEqual(tile.property('width'),grid.property('width'))
        self.assertFalse(self.errors,self.errors)

    def test_closing_settings_preserves_track_playback_and_reopens_same_window(self):
        track = self.core.tracks[0]
        self.core.load_file(track.id,self.audio_file())
        self.core.pending_loads[track.id].result(timeout=5); self.core.drain_loads()
        self.core.play_track(track.id)
        window = self.track_window(track)
        self.assertTrue(window.isVisible())
        window.close();self.app.processEvents()
        self.assertFalse(window.isVisible())
        self.assertIs(self.core.find(track.id),track)
        self.assertEqual(track.player.state,'playing')
        self.assertIs(self.track_window(track),window)
        self.assertEqual(len(self.core.tracks),2)
        self.assertFalse(self.errors,self.errors)

    def test_remove_is_a_square_red_button_with_darker_hover_and_explicit_deletion(self):
        track = self.core.tracks[0]
        button = self.item('remove-'+track.id)
        QTest.mouseMove(self.root,QPoint(1,1));self.app.processEvents()
        self.assertEqual(button.property('width'),button.property('height'))
        normal = button.property('background').property('color')
        QTest.mouseMove(self.root,self.center(button));self.app.processEvents()
        hover = button.property('background').property('color')
        self.assertGreater(normal.red(),normal.green())
        self.assertLess(hover.lightnessF(),normal.lightnessF())
        QTest.mouseClick(self.root,Qt.LeftButton,Qt.NoModifier,self.center(button));self.app.processEvents()
        self.assertIsNone(self.core.find(track.id))
        self.assertEqual(len(self.core.tracks),1)

    def test_settings_window_outlives_tile_recreation_and_scrolling(self):
        track = self.core.tracks[0]
        window = self.track_window(track)
        for _ in range(8): self.bridge.addTrack()
        self.root.setWidth(480);self.root.setHeight(360);self.app.processEvents()
        grid = self.root.findChild(QObject,'trackGrid')
        grid.setProperty('contentY',grid.property('contentHeight')-grid.property('height'))
        self.app.processEvents()
        self.assertTrue(window.isVisible())
        self.assertIs(self.core.find(track.id),track)
        self.assertIs(self.track_window(track),window)

    def test_clicking_file_label_opens_dialog_for_that_track_and_realtime_disables_it(self):
        track = self.core.tracks[0]
        button = self.item('browse-'+track.id)
        QTest.mouseClick(self.root,Qt.LeftButton,Qt.NoModifier,self.center(button));self.app.processEvents()
        dialog = self.root.findChild(QObject,'audioFileDialog')
        self.assertTrue(dialog.property('visible'))
        self.assertEqual(dialog.property('trackId'),track.id)
        self.engine.globalObject().setProperty('testDialog',self.engine.newQObject(dialog))
        self.evaluate('testDialog.close()')
        self.bridge._tracks[track.id].setValue('realtime',True);self.app.processEvents()
        self.assertFalse(button.property('enabled'))

    def test_local_file_drop_loads_tile_and_realtime_rejects_drop(self):
        from PySide6.QtCore import QUrl
        track = self.core.tracks[0]
        mime = QMimeData();mime.setUrls([QUrl.fromLocalFile(str(self.audio_file()))])
        location = QPoint(100,160)
        enter = QDragEnterEvent(QPointF(location),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        self.app.sendEvent(self.root,enter)
        drop = QDropEvent(QPointF(location),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        self.app.sendEvent(self.root,drop);self.app.processEvents()
        self.assertTrue(track.loading)
        self.core.pending_loads[track.id].result(timeout=5);self.core.drain_loads()
        self.assertEqual(track.file_player.duration_sec,3)
        old = track.config['path']
        self.bridge._tracks[track.id].setValue('realtime',True)
        self.app.sendEvent(self.root,QDragEnterEvent(QPointF(location),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier))
        self.app.sendEvent(self.root,QDropEvent(QPointF(location),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier))
        self.app.processEvents()
        self.assertFalse(track.loading)
        self.assertEqual(track.config['path'],old)

    def test_all_settings_pages_load_without_errors_and_render_at_small_sizes(self):
        track_window = self.track_window(self.core.tracks[0])
        track_window.setWidth(420);track_window.setHeight(400)
        tabs = track_window.findChild(QObject,'trackSettingsTabs')
        for index in range(4):
            tabs.setProperty('currentIndex',index);self.app.processEvents()
        self.evaluate('testUi.openGlobalSettings()')
        global_window = next(window for window in self.root.findChildren(QQuickWindow) if window.objectName()=='globalSettingsWindow')
        global_window.setWidth(420);global_window.setHeight(400)
        tabs = global_window.findChild(QObject,'globalSettingsTabs')
        for index in range(3):
            tabs.setProperty('currentIndex',index);self.app.processEvents()
        self.assertFalse(self.errors,self.errors)


if __name__ == '__main__':unittest.main()
