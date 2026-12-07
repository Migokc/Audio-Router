"""Manager tests use analysis-only audio and injected device/network adapters."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import threading
from unittest.mock import patch
import numpy as np
import soundfile as sf

from manager_core import Manager
from audio_features import measure_features


class FakeBridge:
    process = None
    led_connected = False
    led_indices = []
    status = 'Test controller'
    motors = (0, 0)
    def close(self): pass


class FakeCatalog:
    def __init__(self): self.devices, self.known = [], []
    def refresh(self, *_args): return False


def make_manager(directory):
    return Manager(directory, audio_devices=[], bridge=FakeBridge(), catalog=FakeCatalog(),
                   network=('127.0.0.1', '127.0.0.1/32'), run_server=False, run_hardware=False)


class ManagerTests(unittest.TestCase):
    def test_deferred_discovery_opens_before_audio_and_network_finish_and_preserves_speakers(self):
        audio_started, network_started = threading.Event(), threading.Event()
        audio_release, network_release = threading.Event(), threading.Event()
        def audio():
            audio_started.set()
            if not audio_release.wait(5): raise RuntimeError('Audio test timed out')
            return [(7, 'Speakers · WASAPI')]
        def network():
            network_started.set()
            if not network_release.wait(5): raise RuntimeError('Network test timed out')
            return '192.168.5.10', '192.168.5.0/24'
        with TemporaryDirectory() as folder:
            state = Path(folder) / 'website-state.json'
            state.write_text(json.dumps({'text':'', 'background':'#000000', 'background_high':'#ffffff',
                'track_sources':[{'speaker':'[3] Speakers · WASAPI','realtime':False}]}), encoding='utf-8')
            with patch('manager_core.get_output_devices',side_effect=audio), patch('manager_core.detect_network',side_effect=network):
                core = Manager(folder, bridge=FakeBridge(), catalog=FakeCatalog(), run_server=False, run_hardware=False, defer_discovery=True)
                try:
                    self.assertTrue(audio_started.wait(2)); self.assertTrue(network_started.wait(2))
                    self.assertTrue(core.audio_pending and core.network_pending)
                    self.assertEqual(core.tracks[0].config['speaker'],'[3] Speakers · WASAPI')
                    self.assertEqual(core.tracks[1].config['speaker'],'')
                    with self.assertRaisesRegex(ValueError, 'still loading'): core.play_track(core.tracks[0].id)
                    with patch('manager_core.node_executable',side_effect=AssertionError('Started before network discovery')):
                        core.ensure_server()
                    network_release.set(); core.discovery_threads['network'].join(2); core.drain_discovery()
                    self.assertFalse(core.network_pending); self.assertTrue(core.audio_pending)
                    self.assertEqual(core.host,'192.168.5.10')
                    audio_release.set(); core.discovery_threads['audio'].join(2); core.drain_discovery()
                    self.assertFalse(core.audio_pending)
                    self.assertEqual(core.tracks[0].config['speaker'],'[7] Speakers · WASAPI')
                    self.assertEqual(core.tracks[1].config['speaker'],'[7] Speakers · WASAPI')
                finally:
                    audio_release.set(); network_release.set()
                    for thread in core.discovery_threads.values(): thread.join(2)
                    core.close()

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.core = make_manager(self.folder.name)

    def tearDown(self):
        self.core.close()
        self.core.executor.shutdown(wait=True)
        self.folder.cleanup()

    def load(self, track, seconds=2):
        path = Path(self.folder.name) / (track.id + '.wav')
        sf.write(path, np.zeros((int(48000 * seconds), 2), dtype='float32'), 48000)
        self.core.load_file(track.id, path)
        self.core.pending_loads[track.id].result(timeout=5)
        self.core.drain_loads()
        return path

    def test_track_options_survive_reload_and_removal_is_explicit(self):
        track = self.core.tracks[0]
        self.core.update_track(track.id, 'name', 'Drums')
        self.core.update_track(track.id, 'signals.color', 'beat')
        self.core.update_track(track.id, 'tuning.bass.low_hz', 60)
        self.core.update_track(track.id, 'tuning.beat.decay_ms', 170)
        self.core.update_track(track.id, 'colors.enabled', True)
        self.core.update_track(track.id, 'colors.low', '#123456')
        self.core.save()
        other = make_manager(self.folder.name)
        try:
            restored = other.find(track.id)
            self.assertEqual(restored.config['name'], 'Drums')
            self.assertEqual(restored.config['signals']['color'], 'beat')
            self.assertEqual(restored.config['tuning']['bass']['low_hz'], 60)
            self.assertEqual(restored.config['tuning']['beat']['decay_ms'], 170)
            self.assertEqual(restored.config['colors']['low'], '#123456')
            other.remove_track(track.id)
            self.assertIsNone(other.find(track.id))
            self.assertEqual(len(other.tracks), 1)
        finally: other.close()

    def test_legacy_arrays_migrate_with_routing_ids_and_signal_choices(self):
        path = Path(self.folder.name) / 'website-state.json'
        value = json.loads(path.read_text())
        value.pop('manager_tracks')
        value['track_routes'] = [['rumble'], ['color']]
        value['track_targets'] = [['controller:1'], ['strip:11111111-1111-4111-8111-111111111111']]
        value['track_signals'] = [{'color':'beat','vibration':'volume','rumble':'bass'}] * 2
        path.write_text(json.dumps(value))
        migrated = make_manager(self.folder.name)
        try:
            self.assertEqual(migrated.tracks[0].config['purposes'], ['rumble'])
            self.assertEqual(migrated.tracks[1].config['targets'], value['track_targets'][1])
            self.assertEqual(migrated.tracks[1].config['signals']['color'], 'beat')
        finally: migrated.close()

    def test_file_loading_and_realtime_preserve_selected_file(self):
        track = self.core.tracks[0]
        path = self.load(track)
        self.assertEqual(track.file_player.duration_sec, 2)
        self.core.update_track(track.id, 'realtime', True)
        with self.assertRaises(ValueError): self.core.load_file(track.id, path)
        self.core.update_track(track.id, 'realtime', False)
        self.assertEqual(track.config['path'], str(path))
        self.assertEqual(track.file_player.duration_sec, 2)

    def test_failed_replacement_cannot_play_the_previous_file_under_a_new_name(self):
        track = self.core.tracks[0]
        self.load(track)
        invalid = Path(self.folder.name) / 'not-audio.wav'
        invalid.write_bytes(b'This is not audio')
        self.core.load_file(track.id, invalid)
        self.core.pending_loads[track.id].result(timeout=5)
        self.core.drain_loads()
        self.assertTrue(track.error)
        with self.assertRaises(ValueError): self.core.play_track(track.id)
        self.assertEqual(track.file_player.duration_sec, 0)

    def test_shared_timeline_uses_longest_file_and_seek_does_not_touch_realtime(self):
        first, second = self.core.tracks
        self.load(first, 1); self.load(second, 3)
        self.assertEqual(self.core.total_duration, 3)
        self.core.seek_all(2)
        self.assertEqual(first.file_player.position_sec, 1)
        self.assertEqual(second.file_player.position_sec, 2)
        self.core.update_track(second.id, 'realtime', True)
        self.assertEqual(self.core.total_duration, 1)
        self.core.seek_all(0.5)
        self.assertEqual(second.file_player.position_sec, 0)

    def test_signal_settings_adjust_effects_and_analysis_band_without_changing_audio_gain(self):
        track = self.core.tracks[0]
        self.core.update_track(track.id, 'gain', 0.7)
        self.core.update_track(track.id, 'tuning.bass.high_hz', 600)
        self.core.update_track(track.id, 'tuning.bass.low_hz', 200)
        self.assertEqual(track.file_player.volume, 0.7)
        self.assertEqual(track.file_player.bass_range, (200, 600))
        wave = np.sin(2 * np.pi * 400 * np.arange(4800) / 48000) * 0.2
        self.assertLess(measure_features(wave,48000)[1], 0.01)
        self.assertGreater(measure_features(wave,48000,bass_range=(200,600))[1], 0.1)
        self.core.update_track(track.id, 'tuning.volume.gain', 2)
        self.assertEqual(track.file_player.volume, 0.7)

    def test_invalid_ranges_do_not_partially_mutate_track(self):
        track = self.core.tracks[0]
        old = json.loads(json.dumps(track.config))
        for key, value in [('gain', float('nan')), ('tuning.bass.low_hz', 2000), ('signals.color', 'treble'), ('targets', ['unknown'])]:
            with self.assertRaises(ValueError): self.core.update_track(track.id, key, value)
            self.assertEqual(track.config, old)

    def test_removing_a_loading_track_cannot_resurrect_it(self):
        track = self.core.tracks[0]
        path = Path(self.folder.name) / 'loading.wav'
        sf.write(path,np.zeros((4800,2),dtype='float32'),48000)
        entered, release = threading.Event(), threading.Event()
        def decode(*_args, **_kwargs):
            entered.set()
            if not release.wait(5): raise RuntimeError('Decode was never released')
            return np.zeros((4800,2),dtype='float32'),48000
        with patch('audio_core.sf.read',side_effect=decode):
            self.core.load_file(track.id,path)
            pending = self.core.pending_loads[track.id]
            self.assertTrue(entered.wait(5))
            self.core.remove_track(track.id)
            release.set(); pending.result(timeout=5)
        self.core.drain_loads()
        self.assertIsNone(self.core.find(track.id))
        self.assertEqual(len(self.core.tracks),1)

    def test_settings_backup_is_preserved_on_first_qt_migration(self):
        backup = Path(self.folder.name) / '.pre-qt-settings.json'
        self.assertTrue(backup.is_file())
        self.assertNotIn('manager_tracks',json.loads(backup.read_text()))

    def test_controller_group_membership_moves_without_overlap(self):
        self.core.set_group(0, 'add', None); self.core.set_group(0, 'add', None)
        self.core.set_group(0, 'members', ['controller:0', 'controller:1'])
        self.core.set_group(1, 'members', ['controller:1'])
        groups = self.core.settings['controller']['groups']
        self.assertEqual(groups[0]['members'], ['controller:0'])
        self.assertEqual(groups[1]['members'], ['controller:1'])

    def test_outgoing_track_beat_is_offset_before_publication(self):
        track = self.core.tracks[0]
        self.core.update_track(track.id, 'signals.color', 'beat')
        self.core.update_global('reactive.signal_offset_ms', 200)
        self.core.update_global('reactive.sensitivity', 1)
        track.player.state = 'playing'; track.player.beat_meter = 0.4
        for moment in (10, 10.2):
            track.player.audio_meter = (0.1,0.1,moment)
            self.core.tick(moment)
            if moment == 10: self.assertFalse(self.core.metrics['playing'])
        self.assertAlmostEqual(self.core.metrics['color_level'],0.4)
        self.assertEqual(json.loads(self.core.audio_path.read_text())['color_level'],0.4)


if __name__ == '__main__': unittest.main()
