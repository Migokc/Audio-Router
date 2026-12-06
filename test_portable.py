import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np
import soundfile as sf
import app_runtime
from audio_player import Player


class PortableTests(unittest.TestCase):
    def test_frozen_settings_use_roaming_and_source_settings_stay_local(self):
        with TemporaryDirectory() as directory:
            roaming = Path(directory) / 'AppData/Roaming'
            self.assertEqual(app_runtime.storage_directory(True, {'APPDATA': str(roaming)}), roaming / 'AudioRouter')
            self.assertEqual(app_runtime.storage_directory(False, {'APPDATA': str(roaming)}), app_runtime.RESOURCE_DIR)

    def test_mp3_load_uses_bundled_decoder_without_ffmpeg(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'test.mp3'
            sf.write(path, np.sin(np.arange(4800) * 0.05).astype('float32') * 0.1, 48000, format='MP3')
            player = Player(lambda _: None)
            with patch('audio_player.AudioSegment.from_mp3', side_effect=AssertionError('External FFmpeg must not be needed')):
                player.load(str(path))
            self.assertEqual(player._sr, 48000)
            self.assertGreater(len(player._audio), 4000)

    def test_settings_created_once_and_node_cache_checked(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            assets, data = root / 'assets', root / 'data'
            (assets / 'runtime').mkdir(parents=True)
            (assets / 'website-state.example.json').write_text('{"text":"Hello World!"}')
            (assets / 'runtime/node.exe').write_bytes(b'trusted bundled runtime')
            with patch.object(app_runtime, 'RESOURCE_DIR', assets), patch.object(app_runtime, 'FROZEN', True):
                state = app_runtime.initialize_data(data)
                self.assertEqual(json.loads(state.read_text())['text'], 'Hello World!')
                state.write_text('{"text":"Keep me"}')
                app_runtime.initialize_data(data)
                self.assertEqual(json.loads(state.read_text())['text'], 'Keep me')
                node = app_runtime.node_executable(data)
                node.write_bytes(b'changed on disk')
                self.assertEqual(app_runtime.node_executable(data).read_bytes(), b'trusted bundled runtime')

    def test_network_uses_real_prefix_and_primary_route_and_rejects_public(self):
        records = [{'IPAddress': '10.50.2.3', 'PrefixLength': 20}, {'IPAddress': '192.168.7.9', 'PrefixLength': 23}, {'IPAddress': '127.0.0.1', 'PrefixLength': 8}]
        self.assertEqual(app_runtime.choose_network(records, '192.168.7.9'), ('192.168.7.9', '192.168.6.0/23'))
        with self.assertRaises(OSError):
            app_runtime.choose_network([{'IPAddress': '8.8.8.8', 'PrefixLength': 24}])
        with self.assertRaises(OSError):
            app_runtime.choose_network([{'IPAddress': '192.168.7.9', 'PrefixLength': 0}])


if __name__ == '__main__':
    unittest.main()
