import unittest
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
from audio_features import measure_block, measure_rumble, measure_features, combine_levels, signal_block, SignalDelay, route_levels, remap_color, color_response


class AudioFeaturesTest(unittest.TestCase):
    def test_shared_fft_preserves_existing_bass_and_rumble_responses(self):
        for rate, frames in ((44100, 1024), (48000, 2048), (22050, 63)):
            t = np.arange(frames) / rate
            wave = np.column_stack([np.sin(2 * np.pi * 45 * t) * 0.2, np.sin(2 * np.pi * 120 * t) * 0.3]).astype('float32')
            volume, bass, motors = measure_features(wave, rate)
            np.testing.assert_allclose((volume, bass), measure_block(wave, rate), atol=1e-12)
            np.testing.assert_allclose(motors, measure_rumble(wave, rate), atol=1e-12)

    def test_stems_drive_only_their_assigned_effects(self):
        common = {'time': 1, 'state': 'playing'}
        song = {**common, 'volume': 0.45, 'bass': 0.35, 'rumble_left': 0.9, 'rumble_right': 0.04, 'purposes': ['rumble']}
        drums = {**common, 'volume': 0.12, 'bass': 0.09, 'rumble_left': 0.4, 'rumble_right': 0.02, 'purposes': ['color']}
        voice = {**common, 'volume': 0.2, 'bass': 0.01, 'rumble_left': 0, 'rumble_right': 0, 'purposes': ['vibration']}
        packet = route_levels([song, drums, voice], now=1.1)
        drum_levels = combine_levels([(0.12, 0.09, 1, 'playing')], now=1.1)
        voice_levels = combine_levels([(0.2, 0.01, 1, 'playing')], now=1.1)
        self.assertEqual(packet['volume'], drum_levels['volume'])
        self.assertEqual(packet['vibration_bass'], voice_levels['bass'])
        self.assertEqual(packet['rumble_left'], 0.9)
        self.assertTrue(packet['color_playing'])
        self.assertTrue(packet['vibration_playing'])
        only_song = route_levels([song, {**drums, 'state': 'paused'}], now=1.1)
        self.assertTrue(only_song['playing'])
        self.assertFalse(only_song['color_playing'])
        self.assertEqual(only_song['volume'], 0)
        self.assertFalse(only_song['vibration_playing'])
        self.assertGreater(only_song['rumble_left'], 0)
        delayed = SignalDelay()
        delayed.apply(packet, 150, 1)
        self.assertEqual(delayed.apply(packet, 150, 1.15), packet)

    def test_color_range_rescales_between_endpoints(self):
        self.assertEqual(remap_color(0.1, 0.2, 0.6), 0)
        self.assertAlmostEqual(remap_color(0.4, 0.2, 0.6), 0.5)
        self.assertEqual(remap_color(0.8, 0.2, 0.6), 1)
        settings = {'mode': 'volume', 'sensitivity': 1, 'color_min': 0.2, 'color_max': 0.6}
        self.assertAlmostEqual(color_response({'playing': True, 'volume': 0.4}, settings), 0.5)
        self.assertEqual(color_response({'playing': True, 'color_playing': False, 'volume': 1}, settings), 0)
        for low, high in [(0.5, 0.5), (0.8, 0.2), (-0.1, 0.8), (0, 1.1)]:
            with self.assertRaises(ValueError):
                remap_color(0.4, low, high)

    def test_analysis_only_playback_is_paced_without_opening_speakers(self):
        import audio_player
        clock = [0.0]
        class StopEvent:
            def __init__(self):
                self.waits = []
            def is_set(self):
                return False
            def wait(self, duration):
                self.waits.append(duration)
                clock[0] += duration
                return False
        player = audio_player.Player(lambda _state: None)
        player._audio = np.zeros((audio_player.CHUNK * 2, 1), dtype='float32')
        player._sr = 48000
        player._pause_evt.set()
        player._stop_evt = StopEvent()
        def analyze(_block, _rate):
            clock[0] += 0.003
            return 0, 0
        with patch('audio_player.sd.OutputStream', side_effect=AssertionError('Analysis must not open speakers')), patch('audio_player.time.monotonic', side_effect=lambda: clock[0]), patch('audio_player.measure_block', side_effect=analyze), patch('audio_player.measure_rumble', return_value=(0, 0)):
            player._run([])
        self.assertTrue(player._stop_evt.waits)
        self.assertLessEqual(max(player._stop_evt.waits), 0.02)
        self.assertEqual(player.position_frame, audio_player.CHUNK * 2)

    def test_atomic_publisher_retries_a_transient_windows_sharing_conflict(self):
        from editor import atomic_json
        actual_replace = os.replace
        attempts = []
        def replace(source, destination):
            attempts.append(1)
            if len(attempts) == 1:
                raise PermissionError('Temporary sharing conflict')
            actual_replace(source, destination)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            with patch('editor.os.replace', side_effect=replace):
                atomic_json(path, {'volume': 0.4})
            self.assertEqual(json.loads(path.read_text()), {'volume': 0.4})

    def test_negative_offset_reads_ahead_without_mutating_speaker_samples(self):
        source = np.arange(1000, dtype=float)[:, None]
        original = source.copy()
        np.testing.assert_equal(signal_block(source, 100, 20, 1000, 0.5, -200), source[300:320] * 0.5)
        np.testing.assert_equal(signal_block(source, 100, 20, 1000, 1, 200), source[100:120])
        np.testing.assert_equal(source, original)

    def test_positive_offset_delays_outgoing_signal_and_stop_clears_queue(self):
        delay = SignalDelay()
        loud = {'volume': 0.8, 'bass': 0.7, 'playing': True, 'tracks': 1}
        quiet = {**loud, 'volume': 0.1, 'bass': 0.05}
        self.assertFalse(delay.apply(loud, 200, now=1.0)['playing'])
        self.assertFalse(delay.apply(quiet, 200, now=1.1)['playing'])
        self.assertEqual(delay.apply(quiet, 200, now=1.2), loud)
        self.assertEqual(delay.apply(quiet, 200, now=1.3), quiet)
        stopped = delay.silence()
        self.assertEqual(delay.apply(stopped, 200, now=1.31), stopped)
        self.assertEqual(len(delay.history), 0)
        self.assertFalse(delay.apply(loud, 1000, now=1.4)['playing'])

    def test_bass_detector_distinguishes_bass_from_treble(self):
        time = np.arange(4096) / 48000
        low = (0.5 * np.sin(2 * np.pi * 93.75 * time)).astype('float32')
        high = (0.5 * np.sin(2 * np.pi * 1500 * time)).astype('float32')
        volume, bass = measure_block(low[:, None], 48000)
        high_volume, high_bass = measure_block(high[:, None], 48000)
        self.assertAlmostEqual(volume, 0.35355, places=3)
        self.assertAlmostEqual(high_volume, volume, places=3)
        self.assertGreater(bass, 0.34)
        self.assertLess(high_bass, 0.001)

    def test_silence_and_opposite_stereo_channels(self):
        self.assertEqual(measure_block(np.zeros((1024, 2)), 48000), (0.0, 0.0))
        wave = 0.5 * np.sin(2 * np.pi * 93.75 * np.arange(4096) / 48000)
        volume, bass = measure_block(np.column_stack([wave, -wave]), 48000)
        self.assertGreater(volume, 0.34)
        self.assertGreater(bass, 0.34)

    def test_paused_and_stale_tracks_do_not_drive_effects(self):
        self.assertEqual(combine_levels([(0.8, 0.7, 1.0, 'paused')], now=1.1)['volume'], 0)
        self.assertEqual(combine_levels([(0.8, 0.7, 1.0, 'playing')], now=2)['bass'], 0)
        fresh = combine_levels([(0.3, 0.2, 1.0, 'playing')] * 2, now=1.1)
        self.assertTrue(fresh['playing'])
        self.assertEqual(fresh['tracks'], 2)
        self.assertGreater(fresh['volume'], 0)
        self.assertLessEqual(fresh['volume'], 1)


if __name__ == '__main__':
    unittest.main()
