"""Playback regressions; no real audio devices are opened by these tests."""
import threading
import ctypes
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import audio_player
from audio_engine import Group, Voice, SilentVoice, Output, PlaybackHub


class PlaybackTests(unittest.TestCase):
    def test_opening_the_audio_engine_defers_resampling_and_native_device_initialization(self):
        result = subprocess.run([sys.executable, '-c',
            "import sys, audio_engine; sys.exit(1 if {'scipy', 'sounddevice'} & sys.modules.keys() else 0)"],
            capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, 'Opening the manager eagerly initializes audio libraries')

    def test_replaying_an_unchanged_file_reuses_decoded_audio(self):
        player = audio_player.Player(lambda _: None)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'audio.wav'
            audio_player.sf.write(path, np.full((4800, 2), 0.1, dtype='float32'), 48000)
            with patch('audio_player.sf.read', wraps=audio_player.sf.read) as decode:
                player.load(str(path))
                first_audio = player._audio
                player.seek_to_frame(2400)
                player.load(str(path))
                self.assertEqual(decode.call_count, 1)
                self.assertIs(player._audio, first_audio)
                self.assertEqual(player.position_frame, 0)
                player.load(str(path), 0.01)
                self.assertEqual(decode.call_count, 2)
                self.assertEqual(len(player._audio), 4320)

    def test_windows_audio_worker_initializes_com_before_opening_output(self):
        checked, apartments = threading.Event(), []
        player = audio_player.Player(lambda _: None)
        player._audio, player._sr = np.zeros((48000, 2), dtype='float32'), 48000
        def open_output(**options):
            apartment, qualifier = ctypes.c_int(), ctypes.c_int()
            result = ctypes.WinDLL('ole32').CoGetApartmentType(ctypes.byref(apartment), ctypes.byref(qualifier))
            apartments.append(result)
            checked.set()
            raise RuntimeError('End of initialization probe')
        try:
            with patch('audio_player.sd.query_devices', return_value={'hostapi': 2, 'max_output_channels': 2, 'default_samplerate': 48000}), patch('audio_player.sd.query_hostapis', return_value={'name': 'Windows WASAPI'}), patch('audio_player.sd.OutputStream', side_effect=open_output):
                player.play([74])
                self.assertTrue(checked.wait(2))
                self.assertEqual(apartments, [0], 'WASAPI worker has no initialized Windows COM apartment')
        finally:
            player.stop()

    def test_silent_analysis_follows_audible_position_including_an_output_gap(self):
        audible, silent = [audio_player.Player(lambda _: None) for _ in range(2)]
        for player in (audible, silent):
            player._audio, player._sr = np.zeros((48000, 2), dtype='float32'), 48000
            player.state = 'playing'
        group = Group()
        master = Voice(audible, audible._audio, 48000, group)
        group.master = master
        follower = SilentVoice(silent, group)
        master.history.append((10, 0, 0.02, audible._seek_revision))
        self.assertAlmostEqual(follower.position(10.01), 0.01)
        self.assertAlmostEqual(follower.position(10.09), 0.02)
        master.history.append((10.1, 0.02, 0.02, audible._seek_revision))
        self.assertAlmostEqual(follower.position(10.11), 0.03)
        audible.seek_to_frame(24000)
        self.assertAlmostEqual(follower.position(10.12), 0.5)

    def test_callback_pause_seek_and_mixed_rates_keep_sample_alignment(self):
        players = [audio_player.Player(lambda _: None) for _ in range(2)]
        for player, rate in zip(players, (44100, 48000)):
            player._sr = rate
            player._audio = np.full((rate, 1), 0.1, dtype='float32')
            player._pause_evt.set()
            player._play_gate.set()
        class Stream:
            def __init__(self, **options): self.options = options
            def start(self): pass
            def abort(self): pass
            def close(self): pass
        hub, group = PlaybackHub(), Group()
        with patch('audio_player.sd.query_devices', return_value={'hostapi': 2, 'max_output_channels': 2, 'default_samplerate': 48000}), patch('audio_player.sd.query_hostapis', return_value={'name': 'WASAPI'}), patch('audio_player.sd.OutputStream', side_effect=Stream), patch('audio_player.sd.WasapiSettings', return_value=object()):
            voices = [hub.prepare(player, 74, group) for player in players]
            output = hub.outputs[74]
            block = np.zeros((480, 2), dtype='float32')
            timing, status = SimpleNamespace(currentTime=0, outputBufferDacTime=0), SimpleNamespace(output_underflow=False)
            for _ in range(100): output.callback(block, 480, timing, status)
            self.assertEqual([voice.cursor for voice in voices], [48000, 48000])
            for player in players:
                player._pause_evt.clear()
                player.seek_to_frame(round(0.5 * player._sr))
            output.callback(block, 480, timing, status)
            self.assertFalse(block.any())
            for player in players: player._pause_evt.set()
            output.callback(block, 480, timing, status)
            self.assertEqual([voice.cursor for voice in voices], [24480, 24480])
            np.testing.assert_allclose(block[100:300], 0.2, atol=0.001)
            self.assertEqual(output.underflows, 0)
            hub.detach(voices)
        self.assertFalse(hub.outputs)

    def test_tracks_on_one_speaker_use_one_stream_even_when_analysis_is_slow(self):
        players = [audio_player.Player(lambda _: None) for _ in range(2)]
        for player in players:
            player._audio, player._sr = np.ones((4096, 2), dtype='float32') * 0.1, 48000
        opened, ready, release_analysis = [], threading.Event(), threading.Event()
        class Stream:
            def __init__(self, **options):
                self.options = options
                opened.append(self)
            def start(self): pass
            def stop(self): pass
            def abort(self): pass
            def close(self): pass
            def write(self, _block): pass
        def slow_analysis(*_args):
            release_analysis.wait(2)
            return 0, 0, (0, 0)
        barrier = threading.Barrier(2, action=ready.set)
        try:
            with patch('audio_player.sd.query_devices', return_value={'hostapi': 2, 'max_output_channels': 2, 'default_samplerate': 48000}), patch('audio_player.sd.query_hostapis', return_value={'name': 'Windows WASAPI'}), patch('audio_player.sd.OutputStream', side_effect=Stream), patch('audio_core.measure_features', side_effect=slow_analysis):
                for player in players:
                    player.play([74], barrier)
                self.assertTrue(ready.wait(2), 'Tracks never became ready')
                self.assertEqual(len(opened), 1, 'Each track opened its own stream on the same speaker')
                self.assertTrue(players[0]._play_gate.wait(2))
                callback = opened[0].options['callback']
                for _ in range(2):
                    output = np.zeros((1024, 2), dtype='float32')
                    callback(output, len(output), SimpleNamespace(currentTime=0, outputBufferDacTime=0), SimpleNamespace(output_underflow=False))
                    np.testing.assert_allclose(output, 0.2, atol=1e-6)
        finally:
            release_analysis.set()
            for player in players:
                player.stop()


if __name__ == '__main__':
    unittest.main()
