"""Desktop regression check. Run explicitly outside the sandbox."""
import unittest
import audio_player
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import editor
import time
import tkinter as tk
import numpy as np
from types import SimpleNamespace
from color_picker import ColorPicker


class DropOverlayTest(unittest.TestCase):
    def test_drop_overlay_raises_the_canvas_widget(self):
        app = audio_player.App()
        app.withdraw()
        try:
            if not audio_player._DND_OK:
                self.fail('Drag and drop dependency is required for this check.')
            row = app.tracks[0]
            row._show_overlay()
            self.assertEqual(row._overlay.winfo_manager(), 'place')
            row._hide_overlay()
            self.assertEqual(row._overlay.winfo_manager(), '')
        finally:
            app.destroy()


class RoomGuiTest(unittest.TestCase):
    def test_track_signals_smoothing_and_stabilizer_persist_and_migrate(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000', 'reactive': {'mode': 'bass', 'haptics': 'volume'}}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom(); app.withdraw()
                try:
                    self.assertEqual(app.tracks[0].signals, {'color': 'bass', 'vibration': 'volume', 'rumble': 'bass'})
                    app.tracks[0].signal_variables['color'].set('Beat')
                    app.color_smoothing.set(0); app.vibration_smoothing.set(150)
                    app.gain_stabilizer.set(True); app.apply()
                    saved = json.loads(state_path.read_text())
                    self.assertEqual(saved['track_signals'][0]['color'], 'beat')
                    self.assertEqual(saved['reactive']['color_smoothing_ms'], 0)
                    self.assertEqual(saved['reactive']['vibration_smoothing_ms'], 150)
                    self.assertTrue(saved['reactive']['gain_stabilizer'])
                finally: app.close()
                restored = editor.AudioRoom(); restored.withdraw()
                try:
                    self.assertEqual(restored.tracks[0].signals['color'], 'beat')
                    self.assertEqual(restored.color_smoothing.get(), 0)
                    self.assertEqual(restored.vibration_smoothing.get(), 150)
                    self.assertTrue(restored.gain_stabilizer.get())
                finally: restored.close()

    def test_track_beat_selection_reaches_offset_packet_and_preserves_audio_gain(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom(); app.withdraw()
                try:
                    row = app.tracks[0]
                    row.signal_variables['color'].set('Beat')
                    row.signal_variables['vibration'].set('Volume')
                    row.signal_variables['rumble'].set('Beat')
                    app.sensitivity.set(1); app.signal_offset.set(200); app.apply()
                    row._player.state = 'playing'
                    row._player.beat_meter = 0.25
                    app.last_device_refresh = app.last_tick = 10
                    volume = row._player.volume
                    for moment in (10, 10.2):
                        row._player.audio_meter = (0.4, 0.1, moment)
                        with patch('editor.time.monotonic', return_value=moment): app.tick_audio()
                        output = json.loads(editor.AUDIO_FILE.read_text())
                        if moment == 10: self.assertFalse(output['playing'])
                    self.assertAlmostEqual(output['color_level'], 0.25)
                    self.assertGreater(output['vibration_level'], 0.8)
                    self.assertAlmostEqual(output['rumble_left'], 0.25)
                    self.assertEqual(row._player.volume, volume)
                finally: app.close()

    def test_strip_thresholds_and_L_destination_survive_reload_independently(self):
        strip_id = 'strip:11111111-1111-4111-8111-111111111111'
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom(); app.withdraw()
                try:
                    app.color_range.set_minimum(0.1)
                    app.strip_color_range.set_minimum(0.2)
                    app.strip_color_range.set_maximum(0.6)
                    app.strip_color_range.set_minimum(1)
                    self.assertEqual(app.strip_color_range.get(), (0.59, 0.6))
                    app.strip_color_range.set_minimum(0.2)
                    app.tracks[0].device_selector.set_devices([{'id': strip_id, 'kind': 'strip', 'tag': 'L1', 'connected': True}])
                    app.tracks[0].device_selector.set_selected([strip_id])
                    app.apply()
                    saved = json.loads(state_path.read_text())
                    self.assertEqual(saved['led_strip'], {'color_min': 0.2, 'color_max': 0.6})
                    self.assertEqual(saved['reactive']['color_min'], 0.1)
                    self.assertEqual(saved['track_targets'][0], [strip_id])
                finally: app.close()
                restored = editor.AudioRoom(); restored.withdraw()
                try:
                    self.assertEqual(restored.strip_color_range.get(), (0.2, 0.6))
                    self.assertEqual(restored.tracks[0].targets, [strip_id])
                finally: restored.close()

    def test_strip_gets_its_own_offset_signal_and_palette_while_phone_keeps_its_signal(self):
        strip_id, phone_id = 'strip:11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000', 'background_high': '#ffffff'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom(); app.withdraw()
                try:
                    app._add_track()
                    app.sensitivity.set(1); app.signal_offset.set(200)
                    app.strip_color_range.set_minimum(0.2); app.strip_color_range.set_maximum(0.6)
                    devices = [{'id': strip_id, 'kind': 'strip', 'tag': 'L1', 'connected': True}, {'id': phone_id, 'kind': 'browser', 'tag': '1', 'connected': True}]
                    app.device_catalog.devices = app.device_catalog.known = devices
                    for row, target in zip(app.tracks, (strip_id, phone_id)):
                        row.device_selector.set_devices(devices); row.device_selector.set_selected([target])
                        row.purpose_selector.set_selected(['color']); row._player.state = 'playing'
                    strip = app.tracks[0]
                    strip.custom_low.set('#0000ff'); strip.custom_high.set('#ff0000'); strip.custom_colors.set(True)
                    app.apply(); app.last_device_refresh = app.last_tick = 10
                    for moment in (10, 10.2):
                        for row, level in zip(app.tracks, (0.083, 0.323)): row._player.audio_meter = (level, level, moment)
                        with patch('editor.time.monotonic', return_value=moment): app.tick_audio()
                        metrics = json.loads(editor.AUDIO_FILE.read_text())
                        if moment == 10: self.assertFalse(metrics['playing'])
                    purple = editor.rgb(metrics['devices'][strip_id]['color'])
                    self.assertLessEqual(abs(purple[0] - 128), 1)
                    self.assertEqual(purple[1], 0)
                    self.assertLessEqual(abs(purple[2] - 128), 1)
                    self.assertAlmostEqual(metrics['devices'][phone_id]['volume'], 0.8)
                    self.assertEqual(metrics['devices'][phone_id]['color'], '#cccccc')
                finally: app.close()

    def test_test_pulse_starts_with_rumble_on_the_first_frame(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom()
                app.withdraw()
                try:
                    app.test_until = 13
                    app.last_device_refresh = 10
                    app.last_tick = 10
                    app.device_catalog.devices = [{'id': 'controller:0', 'kind': 'controller'}]
                    with patch('editor.time.monotonic', return_value=10):
                        app.tick_audio()
                    metrics = json.loads(editor.AUDIO_FILE.read_text())
                    self.assertGreater(metrics['devices']['controller:0']['rumble_left'], 0.5)
                finally:
                    app.close()

    def test_controller_sets_move_members_and_survive_shared_mode_and_reload(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom()
                app.withdraw()
                try:
                    app.controller_grouped.set(True)
                    app._toggle_controller_groups()
                    app._add_controller_group()
                    first, second = app.controller_groups.rows
                    second.members.set_selected(['controller:2', 'controller:3'])
                    self.assertEqual(first.members.selected(), ['controller:0', 'controller:1'])
                    first.gain.set(0.3)
                    second.gain.set(0.9)
                    second.color_range.set_minimum(0.2)
                    app.apply()
                    grouped = json.loads(state_path.read_text())['controller']
                    self.assertTrue(grouped['grouped'])
                    self.assertEqual(grouped['groups'][1]['gain'], 0.9)
                    app.controller_grouped.set(False)
                    app._toggle_controller_groups()
                    app.apply()
                    shared = json.loads(state_path.read_text())['controller']
                    self.assertFalse(shared['grouped'])
                    self.assertEqual(shared['groups'], grouped['groups'])
                finally:
                    app.close()
                restored = editor.AudioRoom()
                restored.withdraw()
                try:
                    self.assertEqual(restored.controller_groups.snapshot(), grouped['groups'])
                    restored.controller_grouped.set(True)
                    restored._toggle_controller_groups()
                    restored.apply()
                    self.assertTrue(json.loads(state_path.read_text())['controller']['grouped'])
                finally:
                    restored.close()

    def test_audio_errors_have_a_full_readable_details_window(self):
        app = audio_player.App()
        app.withdraw()
        try:
            row = app.tracks[0]
            row._player.error = 'Error opening OutputStream: Invalid sample rate [PaErrorCode -9997]'
            row._player.state = 'error'
            row._apply_state('error')
            self.assertEqual(row.error_button.winfo_manager(), 'pack')
            dialog = row.show_error()
            self.assertTrue(dialog.winfo_exists())
            self.assertIs(row.show_error(), dialog)
            text_widgets = [widget for frame in dialog.winfo_children() for widget in frame.winfo_children() if isinstance(widget, tk.Text)]
            self.assertEqual(len(text_widgets), 1)
            self.assertEqual(text_widgets[0].cget('state'), 'disabled')
            row._player.state = 'idle'
            row._apply_state('idle')
            self.assertEqual(row.error_button.winfo_manager(), '')
            dialog.destroy()
        finally:
            app.destroy()

    def test_realtime_disables_file_inputs_and_shared_timeline_uses_longest_file(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': '', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom()
                app.withdraw()
                try:
                    first, second = app.tracks
                    first.filepath = 'remembered.wav'
                    for row, rate, seconds in [(first, 44100, 2), (second, 48000, 5)]:
                        row._file_player._sr = rate
                        row._file_player._audio = np.zeros((rate * seconds, 1), dtype='float32')
                    app._refresh_timeline()
                    self.assertEqual(float(app.timeline_bar.cget('to')), 5)
                    app.seek_all(4)
                    self.assertEqual(first._file_player.position_sec, 2)
                    self.assertEqual(second._file_player.position_sec, 4)
                    first.realtime.set(True)
                    first._toggle_realtime()
                    self.assertEqual(first.btn_browse.cget('state'), 'disabled')
                    self.assertEqual(first.offset_entry.cget('state'), 'disabled')
                    self.assertIs(first._player, first._live_player)
                    with patch('audio_player.filedialog.askopenfilename') as browse:
                        first._browse()
                        browse.assert_not_called()
                    first._on_drop(SimpleNamespace(data='unwanted.wav'))
                    self.assertEqual(first.filepath, 'remembered.wav')
                    first._live_player.state = 'playing'
                    with patch.object(first._live_player, 'seek_to_frame', side_effect=AssertionError('Live capture must stay live')):
                        app.seek_all(1.5)
                    self.assertEqual(second._file_player.position_sec, 1.5)
                    self.assertEqual(first._live_player.state, 'playing')
                    app.apply()
                    self.assertTrue(json.loads(state_path.read_text())['track_sources'][0]['realtime'])
                    first._live_player.state = 'idle'
                    first.realtime.set(False)
                    first._toggle_realtime()
                    self.assertIs(first._player, first._file_player)
                    self.assertEqual(first.btn_browse.cget('state'), 'normal')
                    self.assertEqual(first.filepath, 'remembered.wav')
                finally:
                    app.close()

    def test_custom_picker_updates_saved_endpoint_and_tabs_switch(self):
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / 'settings.json'
            state_path.write_text(json.dumps({'text': 'test', 'background': '#000000'}), encoding='utf-8')
            with patch.object(editor, 'STATE_FILE', state_path), patch.object(editor, 'AUDIO_FILE', Path(directory) / 'audio.json'), patch.object(editor.AudioRoom, 'ensure_server', lambda self: None):
                app = editor.AudioRoom()
                app.withdraw()
                try:
                    app.tabs.select(app.controller_tab)
                    self.assertEqual(app.tabs.select(), str(app.controller_tab))
                    app.tabs.select(app.website_tab)
                    self.assertEqual(app.tabs.select(), str(app.website_tab))
                    app.tracks[0].purpose_selector.set_selected(['color'])
                    app.tracks[1].purpose_selector.set_selected(['vibration', 'rumble'])
                    self.assertEqual(app.tracks[0].purposes, ('color',))
                    self.assertEqual(app.tracks[1].purposes, ('vibration', 'rumble'))
                    phone = '11111111-1111-4111-8111-111111111111'
                    devices = [{'id': phone, 'tag': '1', 'kind': 'browser', 'connected': True}, {'id': 'controller:0', 'tag': 'c1', 'kind': 'controller', 'connected': True}]
                    for row in app.tracks:
                        row.device_selector.set_devices(devices)
                    app.tracks[0].device_selector.set_selected([phone])
                    app.tracks[1].device_selector.set_selected(['controller:0'])
                    renamed = [{**devices[0], 'tag': 'Drums'}, devices[1]]
                    app.tracks[0].device_selector.set_devices(renamed)
                    self.assertEqual(app.tracks[0].targets, [phone])
                    self.assertEqual(app.tracks[0].device_selector.known[phone]['tag'], 'Drums')
                    app.tracks[0].custom_low.set('#110000')
                    app.tracks[0].custom_high.set('#ff3300')
                    app.tracks[0].custom_colors.set(True)
                    app.tracks[0]._palette_changed()
                    self.assertEqual(app.tracks[0].palette_buttons[0].cget('state'), 'normal')
                    self.assertFalse(hasattr(app.tracks[0], 'cb_dev2'))
                    app.tracks[0].var_dev1.set(audio_player.ANALYSIS_ONLY)
                    self.assertEqual(app.tracks[0]._get_devices(), [])
                    app.color_range.set_minimum(0.2)
                    app.color_range.set_maximum(0.6)
                    app.color_range.set_minimum(1)
                    self.assertEqual(app.color_range.get(), (0.59, 0.6))
                    app.color_range.set_maximum(0)
                    self.assertEqual(app.color_range.get(), (0.59, 0.6))
                    app.color_range.set_minimum(0.2)
                    picker = ColorPicker(app, '#ffffff', '100% color', app.background_high.set)
                    picker.hex_value.set('#ff5500')
                    picker.confirm()
                    app.apply()
                    saved = json.loads(state_path.read_text())
                    self.assertEqual(saved['background'], '#000000')
                    self.assertEqual(saved['background_high'], '#ff5500')
                    self.assertEqual(saved['track_routes'], [['color'], ['vibration', 'rumble']])
                    self.assertEqual(saved['track_targets'], [[phone], ['controller:0']])
                    self.assertEqual(saved['track_colors'][0], {'enabled': True, 'low': '#110000', 'high': '#ff3300'})
                    self.assertEqual(saved['reactive']['color_min'], 0.2)
                    self.assertEqual(saved['reactive']['color_max'], 0.6)
                    self.assertFalse(saved['controller']['led_enabled'])
                    self.assertFalse(saved['controller']['rumble_enabled'])
                    for row, volume in zip(app.tracks, (0.1, 0.4)):
                        row._player.audio_meter = (volume, volume, time.monotonic())
                        row._player.rumble_meter = (volume, volume * 0.05)
                        row._player.state = 'playing'
                    app.device_catalog.devices = devices
                    app.tick_audio()
                    packet = json.loads(editor.AUDIO_FILE.read_text())
                    self.assertLess(packet['volume'], packet['vibration_volume'])
                    self.assertEqual(packet['rumble_left'], 0.4)
                    self.assertTrue(packet['color_playing'])
                    self.assertTrue(packet['vibration_playing'])
                    self.assertEqual(packet['devices'][phone]['rumble_left'], 0)
                    self.assertEqual(packet['devices']['controller:0']['rumble_left'], 0.4)
                    self.assertIn('color', packet['devices'][phone])
                finally:
                    app.close()
