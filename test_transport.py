import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import audio_player
from speaker_capture import SpeakerCapture, find_loopback
from timeline import duration, seek_players
from audio_engine import PlaybackHub


class TransportTests(unittest.TestCase):
    def test_wasapi_converts_file_format_before_speaker_playback(self):
        player = audio_player.Player(lambda _state: None)
        player._audio = np.zeros((1024, 1), dtype='float32')
        player._sr = 44100
        player._pause_evt.set()
        written = []
        class Stream:
            def start(self): pass
            def abort(self): pass
            def stop(self): pass
            def close(self): pass
            def write(self, block): written.append(block.copy())
        def open_output(**options):
            settings = options.get('extra_settings')
            if not settings or not settings.auto_convert:
                raise audio_player.sd.PortAudioError('Error opening OutputStream: Invalid sample rate', -9997)
            return Stream()
        hub = PlaybackHub()
        with patch('audio_player.sd.query_devices', return_value={'hostapi': 2, 'max_output_channels': 2, 'default_samplerate': 48000}), patch('audio_player.sd.query_hostapis', return_value={'name': 'Windows WASAPI'}), patch('audio_player.sd.WasapiSettings', side_effect=lambda **kwargs: SimpleNamespace(**kwargs)), patch('audio_player.sd.OutputStream', side_effect=open_output):
            voice = hub.prepare(player, 74, player._transport_group)
            player._play_gate.set()
            output = np.zeros((1024, 2), dtype='float32')
            hub.outputs[74].callback(output, 1024, SimpleNamespace(currentTime=0, outputBufferDacTime=0), SimpleNamespace(output_underflow=False))
            written.append(output)
            self.assertEqual(voice.rate, 48000)
            hub.detach([voice])
        self.assertEqual(player.error, '')
        self.assertEqual(player.state, 'idle')
        self.assertEqual(len(written), 1)
        self.assertEqual(written[0].shape, (1024, 2))
        self.assertEqual(player._sr, 44100)

    def test_other_output_apis_keep_their_existing_settings(self):
        player = audio_player.Player(lambda _state: None)
        player._audio, player._sr = np.zeros((1024, 2), dtype='float32'), 44100
        player._pause_evt.set()
        class Stream:
            def start(self): pass
            def abort(self): pass
            def stop(self): pass
            def close(self): pass
            def write(self, _block): pass
        hub = PlaybackHub()
        with patch('audio_player.sd.query_devices', return_value={'hostapi': 0, 'max_output_channels': 2, 'default_samplerate': 44100}), patch('audio_player.sd.query_hostapis', return_value={'name': 'MME'}), patch('audio_player.sd.WasapiSettings', side_effect=AssertionError('WASAPI settings cannot be passed to MME')), patch('audio_player.sd.OutputStream', return_value=Stream()) as output:
            voice = hub.prepare(player, 0, player._transport_group)
            hub.detach([voice])
        self.assertEqual(player.error, '')
        self.assertNotIn('extra_settings', output.call_args.kwargs)

    def test_loopback_matches_only_the_selected_speaker(self):
        devices = [{'name': 'Speakers A [Loopback]', 'index': 1}, {'name': 'Headphones B [Loopback]', 'index': 2}]
        self.assertEqual(find_loopback('Headphones B', devices)['index'], 2)
        with self.assertRaises(RuntimeError):
            find_loopback('Unrelated speakers', devices)
        with self.assertRaises(RuntimeError):
            find_loopback('Speakers A', [devices[0], devices[0]])

    def test_capture_queue_keeps_latest_block_without_recording(self):
        capture = SpeakerCapture('test')
        capture.channels, capture.backend = 2, SimpleNamespace(paContinue=0)
        first = np.ones((32, 2), dtype='float32')
        latest = np.full((32, 2), 0.25, dtype='float32')
        capture.callback(first.tobytes(), 32, None, 0)
        capture.callback(latest.tobytes(), 32, None, 0)
        np.testing.assert_equal(capture.read_latest(), latest)
        self.assertTrue(capture.blocks.empty())

    def test_realtime_analyzes_capture_without_playing_it_again(self):
        player = audio_player.RealtimePlayer(lambda _state: None)
        player.output_name, player.volume = 'Chosen speakers', 0.5
        player._pause_evt.set()
        block = np.ones((1024, 2), dtype='float32') * 0.2
        observed = []
        class Capture:
            sample_rate = 48000
            calls = 0
            closed = False
            def __enter__(self): return self
            def __exit__(self, *_args): self.closed = True
            def read_latest(self):
                self.calls += 1
                if self.calls == 1:
                    return block
                observed.append(player.audio_meter[0])
                player._stop_evt.set()
                return None
        capture = Capture()
        with patch('audio_player.SpeakerCapture', return_value=capture) as factory, patch('audio_player.sd.OutputStream', side_effect=AssertionError('Loopback must not echo audio')):
            player._run([])
        factory.assert_called_once_with('Chosen speakers', audio_player.CHUNK)
        self.assertAlmostEqual(observed[0], 0.1, places=5)
        self.assertTrue(capture.closed)
        self.assertEqual(player.audio_meter, (0, 0, 0))

    def test_failed_live_source_aborts_a_shared_start(self):
        states = []
        player = audio_player.RealtimePlayer(states.append)
        barrier = threading.Barrier(2)
        player._start_barrier = barrier
        with patch('audio_player.SpeakerCapture', side_effect=RuntimeError('Speaker disconnected')):
            player._run([])
        self.assertTrue(barrier.broken)
        self.assertEqual(player.state, 'error')
        self.assertIn('disconnected', player.error)

    def test_longest_duration_and_shared_seek_use_seconds_not_equal_frame_numbers(self):
        players = []
        for rate, seconds in [(44100, 2), (48000, 5)]:
            player = audio_player.Player(lambda _state: None)
            player._sr = rate
            player._audio = np.zeros((rate * seconds, 1), dtype='float32')
            players.append(player)
        self.assertEqual(duration(players), 5)
        seek_players(players, 1.25)
        self.assertEqual([p.position_frame for p in players], [55125, 60000])
        seek_players(players, 4)
        self.assertEqual([p.position_sec for p in players], [2, 4])
        seek_players(players, 50)
        self.assertEqual([p.position_sec for p in players], [2, 5])

    def test_stop_interrupts_a_waiting_start_barrier(self):
        player = audio_player.Player(lambda _state: None)
        player._audio, player._sr = np.zeros((48000, 1), dtype='float32'), 48000
        entered = threading.Event()
        barrier = threading.Barrier(2)
        original_wait = barrier.wait
        def wait(*args, **kwargs):
            entered.set()
            return original_wait(*args, **kwargs)
        try:
            with patch.object(barrier, 'wait', side_effect=wait):
                player.play([], start_barrier=barrier)
                self.assertTrue(entered.wait(timeout=2))
                player.stop()
                self.assertFalse(player._thread.is_alive())
        finally:
            barrier.abort()
            player._thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
