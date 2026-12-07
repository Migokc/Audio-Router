"""UI-independent manager state, transport, effects and local room lifecycle."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from queue import SimpleQueue
import json
import math
import os
import re
import subprocess
import threading
import time
import urllib.request
from uuid import uuid4

from audio_backend import sd
from audio_core import Player, RealtimePlayer, get_output_devices, device_label, ANALYSIS_ONLY
from audio_engine import PLAYBACK_HUB
from audio_features import route_levels, SignalDelay, color_response
from app_runtime import DATA_DIR, RESOURCE_DIR, initialize_data, detect_network, node_executable, server_environment, instance_id
from color_tools import rgb, mix_color
from controller_support import ControllerBridge, DEFAULT_CONTROLLER, validate_config, controller_reactive
from device_routing import ConnectedDevices, route_device
from room_state import DEFAULTS, atomic_json
from signal_controls import DEFAULT_SIGNALS, TrackEffects, validate_signals, validate_tuning, smoothing_amount
from strip_settings import DEFAULT_STRIP, validate_strip
from timeline import duration, seek_players

PURPOSES = ('color', 'vibration', 'rumble')
TARGET = re.compile(r'(?:\*|[a-f0-9-]{36}|controller:[0-3]|strip:[a-f0-9-]{36})\Z')


class Track:
    def __init__(self, config):
        self.config = config
        self.id = config['id']
        self.file_player = Player(lambda _state: None)
        self.live_player = RealtimePlayer(lambda _state: None)
        self.effects = TrackEffects()
        self.loading = False
        self.error = ''
        self.revision = 0
        self.alive = True
        self.resume_after_load = False

    @property
    def player(self):
        return self.live_player if self.config['realtime'] else self.file_player

    def stop(self):
        self.file_player.stop()
        self.live_player.stop()

    def dispose(self):
        self.alive = False
        self.revision += 1
        self.stop()
        self.file_player._audio = None
        self.file_player._render_cache.clear()


class Manager:
    def __init__(self, directory=DATA_DIR, *, audio_devices=None, bridge=None, catalog=None,
                 network=None, run_server=True, run_hardware=True, progress=None, defer_discovery=False):
        report = progress or (lambda _message: None)
        report('Reading room settings…')
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.state_path = initialize_data(self.directory)
        self.audio_path = self.directory / '.audio-state.json'
        self.settings = json.loads(self.state_path.read_text(encoding='utf-8'))
        if 'manager_tracks' not in self.settings:
            backup = self.directory / '.pre-qt-settings.json'
            if not backup.exists():
                backup.write_bytes(self.state_path.read_bytes())
        self.settings['reactive'] = {**DEFAULTS, **self.settings.get('reactive', {})}
        self.settings['controller'] = validate_config({**deepcopy(DEFAULT_CONTROLLER), **self.settings.get('controller', {})})
        self.settings['led_strip'] = validate_strip({**DEFAULT_STRIP, **self.settings.get('led_strip', {})})
        self.settings.setdefault('background_high', '#ffffff')
        self.master_gain = self.settings.get('master_gain', 1.0)
        report('Finding audio outputs…')
        self.audio_pending = defer_discovery and audio_devices is None
        self.network_pending = defer_discovery and network is None
        self.audio_error = ''
        self.discovery_results = SimpleQueue()
        self.discovery_threads = {}
        self.audio_devices = [] if self.audio_pending else (get_output_devices() if audio_devices is None else audio_devices)
        self.speakers = [ANALYSIS_ONLY] + [device_label(*item) for item in self.audio_devices]
        if self.audio_pending:
            stored = self.settings.get('manager_tracks', self.settings.get('track_sources', []))
            self.speakers += list(dict.fromkeys(item['speaker'] for item in stored
                if isinstance(item, dict) and item.get('speaker') and item['speaker'] not in self.speakers))
        report('Finding controllers…')
        self.bridge = bridge or ControllerBridge(self.directory / '.controller-light-backup.json')
        self.catalog = catalog or ConnectedDevices(self.directory, atomic_json)
        self.run_hardware = run_hardware
        self.run_server = run_server
        self.server = None
        self.server_retry = 0
        self.server_started = 0
        self.network_error = ''
        report('Checking local network…')
        try:
            self.host, self.subnet = ('127.0.0.1', '127.0.0.1/32') if self.network_pending else (network or detect_network())
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            self.host, self.subnet = '127.0.0.1', '127.0.0.1/32'
            self.network_error = str(error)
        self.port = 8000
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.status = self.network_error or 'Ready'
        self.on_change = lambda _kind, _track=None: None
        self.tracks = []
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='AudioRouter-file')
        self.completed = SimpleQueue()
        self.pending_loads = {}
        self.closed = False
        self.last_catalog = -math.inf
        self.last_server_check = -math.inf
        self.last_tick = time.monotonic()
        self.last_metrics = None
        self.delay = SignalDelay()
        self.color_level = 0
        self.device_levels, self.device_colors = {}, {}
        self.test_until = 0
        self.metrics = {'volume': 0, 'bass': 0, 'beat': 0, 'playing': False, 'tracks': 0}
        self.bridge_led_mode = None
        report('Restoring tracks…')
        self._load_tracks()
        self.save()
        report('Starting controller workers…')
        self._sync_bridge()
        if self.audio_pending:
            self._discover('audio', get_output_devices)
        if self.network_pending:
            self._discover('network', detect_network)
        self._discovery_status()

    def _discover(self, kind, operation):
        def work():
            try: result, error = operation(), ''
            except Exception as exc: result, error = None, str(exc)
            if not self.closed: self.discovery_results.put((kind, result, error))
        thread = threading.Thread(target=work, name='AudioRouter-' + kind, daemon=True)
        self.discovery_threads[kind] = thread
        thread.start()

    def _discovery_status(self):
        pending = []
        if self.audio_pending: pending.append('audio outputs')
        if self.network_pending: pending.append('local network')
        if pending: self.status = 'Finding ' + ' and '.join(pending) + '…'
        elif self.audio_error or self.network_error: self.status = self.audio_error or self.network_error

    def drain_discovery(self):
        while not self.discovery_results.empty():
            kind, result, error = self.discovery_results.get()
            if kind == 'audio':
                self.audio_pending, self.audio_error = False, error
                if not error:
                    self.audio_devices = result
                    self.speakers = [ANALYSIS_ONLY] + [device_label(*item) for item in result]
                    for track in self.tracks:
                        previous = track.config['speaker']
                        if track.auto_speaker:
                            track.config['speaker'] = self.speakers[1] if len(self.speakers) > 1 else ANALYSIS_ONLY
                        elif previous not in self.speakers and previous != ANALYSIS_ONLY:
                            name = previous.split('] ', 1)[-1]
                            track.config['speaker'] = next((device_label(*d) for d in result if d[1] == name), previous)
                        track.auto_speaker = False
                    self.save()
                    for track in self.tracks: self.on_change('track', track.id)
                else:
                    for track in self.tracks:
                        if track.auto_speaker:
                            track.config['speaker'] = ANALYSIS_ONLY
                            track.auto_speaker = False
                            self.on_change('track', track.id)
            else:
                self.network_pending, self.network_error = False, error
                if not error:
                    self.host, self.subnet = result
                    self.last_server_check = -math.inf
            self.status = 'Ready'
            self._discovery_status()
            self.on_change('devices')

    @property
    def site_url(self):
        return f'http://{self.host}:{self.port}/'

    def _load_tracks(self):
        stored = self.settings.get('manager_tracks')
        if isinstance(stored, list):
            for config in stored[:128]:
                self.add_track(config, notify=False)
        else:
            count = len(self.settings['track_routes']) if isinstance(self.settings.get('track_routes'), list) else 2
            reactive = self.settings['reactive']
            for index in range(count):
                config = {}
                for old, new in [('track_routes', 'purposes'), ('track_targets', 'targets'), ('track_colors', 'colors'), ('track_signals', 'signals')]:
                    if index < len(self.settings.get(old, [])):
                        config[new] = self.settings[old][index]
                if index < len(self.settings.get('track_sources', [])):
                    config.update(self.settings['track_sources'][index])
                config.setdefault('signals', {**DEFAULT_SIGNALS, 'color': reactive['mode'] if reactive['mode'] != 'off' else 'volume', 'vibration': reactive['haptics']})
                self.add_track(config, notify=False)

    def add_track(self, config=None, notify=True):
        if len(self.tracks) >= 128:
            raise ValueError('The room supports up to 128 tracks.')
        names = {t.config['name'] for t in self.tracks}
        number = 1
        while f'Track {number}' in names:
            number += 1
        item = dict(id=str(uuid4()), name=f'Track {number}', path='', speaker=self.speakers[1] if len(self.speakers) > 1 else ANALYSIS_ONLY,
                    realtime=False, gain=1.0, offset_ms=0, purposes=list(PURPOSES), targets=['*'],
                    colors={'enabled': False, 'low': self.settings['background'], 'high': self.settings['background_high']}, signals=dict(DEFAULT_SIGNALS))
        item.update(deepcopy(config or {}))
        auto_speaker = self.audio_pending and not (config or {}).get('speaker')
        if auto_speaker: item['speaker'] = ''
        if not isinstance(item['id'], str) or not re.fullmatch(r'[a-f0-9-]{36}', item['id']):
            item['id'] = str(uuid4())
        if any(t.id == item['id'] for t in self.tracks):
            item['id'] = str(uuid4())
        if item['speaker'] not in self.speakers:
            name = item['speaker'].split('] ', 1)[-1]
            item['speaker'] = next((device_label(*d) for d in self.audio_devices if d[1] == name), item['speaker'])
        validate_signals(item['signals'])
        item['tuning'] = validate_tuning(item.get('tuning', {}))
        track = Track(item)
        track.auto_speaker = auto_speaker
        self.tracks.append(track)
        self._apply_gain(track)
        if item['path'] and Path(item['path']).is_file():
            self.load_file(track.id, item['path'], restoring=True)
        if notify:
            self.save(); self.on_change('tracks')
        return track

    def find(self, track_id):
        return next((t for t in self.tracks if t.id == track_id and t.alive), None)

    def remove_track(self, track_id):
        track = self.find(track_id)
        if track is None:
            return
        track.dispose()
        pending = self.pending_loads.pop(track_id, None)
        if pending is not None: pending.cancel()
        self.tracks.remove(track)
        self.delay = SignalDelay()
        self.save(); self.on_change('tracks')

    def _apply_gain(self, track):
        for player in (track.file_player, track.live_player):
            player.volume = track.config['gain'] * self.master_gain
            player.signal_offset_ms = self.settings['reactive']['signal_offset_ms']
            tuning = track.config['tuning']
            player.bass_range = (tuning['bass']['low_hz'], tuning['bass']['high_hz'])
            player.beat_settings = dict(tuning['beat'])

    def load_file(self, track_id, path, restoring=False):
        track = self.find(track_id)
        if track is None:
            return
        if track.config['realtime'] and not restoring:
            raise ValueError('Turn Realtime off before selecting a file.')
        path = str(Path(path))
        if not Path(path).is_file():
            raise ValueError('Choose an existing audio file.')
        track.resume_after_load = track.player.state == 'playing' and not track.config['realtime']
        track.file_player.stop()
        track.config['path'] = path
        track.revision += 1
        revision = track.revision
        track.loading, track.error = True, ''
        offset = track.config['offset_ms'] / 1000
        def decode():
            candidate = Player(lambda _state: None)
            try:
                candidate.load(path, offset)
                self.completed.put((track_id, revision, candidate, ''))
            except Exception as error:
                self.completed.put((track_id, revision, None, str(error)))
        self.pending_loads[track_id] = self.executor.submit(decode)
        if not restoring:
            self.save(); self.on_change('track', track_id)

    def drain_loads(self):
        while not self.completed.empty():
            track_id, revision, candidate, error = self.completed.get()
            track = self.find(track_id)
            if track is None or track.revision != revision:
                continue
            track.loading, track.error = False, error
            self.pending_loads.pop(track_id, None)
            if candidate is not None:
                track.file_player.stop()
                track.file_player = candidate
                self._apply_gain(track)
                if track.resume_after_load and not track.config['realtime']:
                    self.play_track(track_id)
            else:
                # The label now names the failed replacement, so old decoded
                # samples must not remain playable under that label.
                track.file_player._audio = None
                track.file_player._render_cache.clear()
                self.status = error
            self.on_change('track', track_id)

    def update_track(self, track_id, key, value):
        track = self.find(track_id)
        if track is None:
            return
        candidate = deepcopy(track.config)
        if key in ('name', 'speaker'):
            if not isinstance(value, str) or not value.strip() or len(value) > 512:
                raise ValueError('Enter a valid track name or speaker.')
            candidate[key] = value.strip()
        elif key in ('gain', 'offset_ms'):
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Enter a finite track value.')
            lower, upper = (0, 1) if key == 'gain' else (-600000, 600000)
            if not lower <= value <= upper:
                raise ValueError('Track value is outside its range.')
            candidate[key] = float(value) if key == 'gain' else int(value)
        elif key == 'realtime':
            if type(value) is not bool:
                raise ValueError('Invalid Realtime setting.')
            candidate[key] = value
        elif key == 'purposes':
            if not isinstance(value, list) or any(v not in PURPOSES for v in value):
                raise ValueError('Invalid track purposes.')
            candidate[key] = list(dict.fromkeys(value))
        elif key == 'targets':
            if not isinstance(value, list) or len(value) > 164 or any(not isinstance(v, str) or not TARGET.fullmatch(v) for v in value):
                raise ValueError('Invalid destinations.')
            candidate[key] = ['*'] if '*' in value else list(dict.fromkeys(value))
        elif key.startswith('signals.'):
            candidate['signals'][key.split('.')[1]] = value
            validate_signals(candidate['signals'])
        elif key.startswith('tuning.'):
            _, signal, field = key.split('.')
            if signal not in candidate['tuning'] or field not in candidate['tuning'][signal]:
                raise ValueError('Unknown signal tuning field.')
            candidate['tuning'][signal][field] = value
            candidate['tuning'] = validate_tuning(candidate['tuning'])
        elif key.startswith('colors.'):
            field = key.split('.')[1]
            if field not in ('enabled', 'low', 'high') or (field == 'enabled' and type(value) is not bool):
                raise ValueError('Invalid track color setting.')
            if field != 'enabled':
                rgb(value)
            candidate['colors'][field] = value
        else:
            raise ValueError('Unknown track setting.')
        restart = key in ('speaker', 'realtime') and track.player.state == 'playing'
        if key in ('speaker', 'realtime'):
            track.stop()
        track.config = candidate
        if key == 'speaker': track.auto_speaker = False
        self._apply_gain(track)
        self.delay = SignalDelay()
        if key == 'offset_ms' and candidate['path']:
            self.load_file(track_id, candidate['path'], restoring=True)
        if restart:
            self.play_track(track_id)
        self.save(); self.on_change('track', track_id)

    def update_global(self, key, value):
        candidate = deepcopy(self.settings)
        parts = key.split('.')
        if key in ('text', 'background', 'background_high'):
            if key == 'text':
                if not isinstance(value, str) or len(value) > 10000:
                    raise ValueError('Website text must fit in 10,000 characters.')
            else:
                rgb(value)
            candidate[key] = value
        elif key == 'master_gain':
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError('Invalid master gain.')
            candidate[key] = value
        elif len(parts) == 2 and parts[0] in ('reactive', 'controller', 'led_strip'):
            section, field = parts
            if field not in candidate[section]:
                raise ValueError('Unknown room setting.')
            candidate[section][field] = value
        else:
            raise ValueError('Unknown room setting.')
        r = candidate['reactive']
        if r['mode'] not in ('volume', 'bass', 'beat', 'off') or r['haptics'] not in ('volume', 'bass', 'beat'):
            raise ValueError('Invalid effect input.')
        ranges = {'sensitivity': (0.2, 5), 'threshold': (0.05, 1), 'signal_offset_ms': (-2000, 2000),
                  'color_smoothing_ms': (0, 1000), 'vibration_smoothing_ms': (0, 500), 'color_min': (0, 1), 'color_max': (0, 1)}
        for field, (low, high) in ranges.items():
            if type(r[field]) not in (int, float) or not math.isfinite(r[field]) or not low <= r[field] <= high:
                raise ValueError('Invalid effect response value.')
        if type(r['gain_stabilizer']) is not bool or r['color_max'] - r['color_min'] < 0.01 - 1e-9:
            raise ValueError('Color Min and Max must stay at least 1% apart.')
        candidate['controller'] = validate_config(candidate['controller'])
        candidate['led_strip'] = validate_strip(candidate['led_strip'])
        self.settings = candidate
        self.master_gain = candidate.get('master_gain', 1)
        for track in self.tracks:
            self._apply_gain(track)
        self.delay = SignalDelay()
        self._sync_bridge()
        self.save(); self.on_change('settings')

    def set_group(self, index, field, value):
        groups = deepcopy(self.settings['controller']['groups'])
        if field == 'remove':
            if 0 <= index < len(groups):
                groups.pop(index)
        elif field == 'add':
            if len(groups) >= 4:
                raise ValueError('There can be up to four controller sets.')
            groups.append(dict(name=f'Set {len(groups) + 1}', members=[], rumble_enabled=True,
                               gain=self.settings['controller']['gain'], threshold=self.settings['controller']['threshold'], color_min=0, color_max=1))
        elif 0 <= index < len(groups) and field in groups[index]:
            groups[index][field] = value
            if field == 'members':
                assigned = set(f'controller:{i}' for i in range(4)) if '*' in value else set(value)
                for n, group in enumerate(groups):
                    if n != index:
                        members = [f'controller:{i}' for i in range(4)] if '*' in group['members'] else group['members']
                        group['members'] = [m for m in members if m not in assigned]
        else:
            raise ValueError('Unknown controller set.')
        self.update_global('controller.groups', groups)

    def _sync_bridge(self):
        if not self.run_hardware:
            return
        config = self.settings['controller']
        enabled = config['led_enabled'] or config['rumble_enabled']
        if enabled and (self.bridge.process is None or self.bridge_led_mode != config['led_enabled']):
            self.bridge.start(config)
        elif not enabled and self.bridge.process is not None:
            self.bridge.close()
        self.bridge_led_mode = config['led_enabled']

    def save(self):
        self.settings['master_gain'] = self.master_gain
        self.settings['manager_tracks'] = [deepcopy(t.config) for t in self.tracks]
        for old, new in [('track_routes', 'purposes'), ('track_targets', 'targets'), ('track_colors', 'colors'), ('track_signals', 'signals')]:
            self.settings[old] = [deepcopy(t.config[new]) for t in self.tracks]
        self.settings['track_sources'] = [{k: t.config[k] for k in ('realtime', 'speaker')} for t in self.tracks]
        atomic_json(self.state_path, self.settings)

    def device_index(self, track):
        speaker = track.config['speaker']
        return next((index for index, name in self.audio_devices if device_label(index, name) == speaker), None)

    def _check_source(self, track):
        def fail(message):
            track.error = message
            raise ValueError(message)
        if self.audio_pending:
            fail('Audio outputs are still loading. Please wait a moment.')
        if track.loading and not track.config['realtime']:
            fail(f'{track.config["name"]}: audio is still loading.')
        if track.config['realtime']:
            index = self.device_index(track)
            if index is None:
                fail('Select a physical Spk for Realtime.')
            track.live_player.output_name = sd.query_devices(index)['name']
        elif track.file_player._audio is None:
            fail(f'{track.config["name"]}: choose an audio file first.')
        elif track.config['speaker'] != ANALYSIS_ONLY and self.device_index(track) is None:
            fail('The selected speaker is unavailable. Choose another Spk.')

    def play_track(self, track_id):
        track = self.find(track_id)
        if track is None:
            return
        self._check_source(track)
        if track.player.state == 'paused':
            track.player.resume()
        elif track.player.state != 'playing':
            if track.player.position_sec >= track.player.duration_sec and not track.config['realtime']:
                track.file_player.seek_to_frame(0)
            index = self.device_index(track)
            track.player.play([] if index is None else [index])
        track.error = ''

    def pause_track(self, track_id):
        track = self.find(track_id)
        if track:
            if track.player.state == 'playing': track.player.pause()
            elif track.player.state == 'paused': track.player.resume()

    def stop_track(self, track_id):
        track = self.find(track_id)
        if track:
            track.stop()

    def file_tracks(self):
        return [t for t in self.tracks if not t.config['realtime'] and t.file_player._audio is not None]

    def play_all(self):
        active = [t for t in self.tracks if t.config['realtime'] or t.config['path']]
        for track in active:
            self._check_source(track)
        position = max((t.player.position_sec for t in self.file_tracks()), default=0)
        if position >= self.total_duration:
            position = 0
        barrier = threading.Barrier(len(active)) if active else None
        for track in active:
            track.stop()
            if not track.config['realtime']:
                track.file_player.seek_to_frame(round(min(position, track.file_player.duration_sec) * track.file_player._sr))
            index = self.device_index(track)
            track.player.play([] if index is None else [index], start_barrier=barrier)

    def pause_all(self):
        moving = [t for t in self.tracks if t.player.state == 'playing']
        if moving:
            for track in moving: track.player.pause()
        else:
            paused = [t for t in self.tracks if t.player.state == 'paused']
            barrier = threading.Barrier(len(paused)) if paused else None
            for track in paused: track.player.resume(barrier)

    def stop_all(self):
        self.test_until = 0
        for track in self.tracks: track.stop()
        self.delay = SignalDelay()

    @property
    def total_duration(self):
        return duration([t.file_player for t in self.file_tracks()])

    @property
    def position(self):
        tracks = self.file_tracks()
        moving = [t for t in tracks if t.player.state == 'playing']
        return max((t.player.position_sec for t in moving or tracks), default=0)

    def seek_all(self, seconds):
        tracks = self.file_tracks()
        seconds = max(0, min(seconds, self.total_duration))
        moving = [t for t in tracks if t.player.state == 'playing']
        ended = [t for t in tracks if t.player.state == 'idle' and t.player.position_sec >= t.player.duration_sec]
        for track in moving: track.player.pause()
        seek_players([t.file_player for t in tracks], seconds)
        restart = [t for t in ended if moving and seconds < t.player.duration_sec]
        barrier = threading.Barrier(len(moving) + len(restart)) if moving or restart else None
        for track in moving: track.player.resume(barrier)
        for track in restart:
            index = self.device_index(track)
            track.player.play([] if index is None else [index], start_barrier=barrier)
        self.delay = SignalDelay()

    def _reactive_for(self, device_id):
        reactive = self.settings['reactive']
        if device_id.startswith('strip:'):
            return {**reactive, **self.settings['led_strip']}
        if device_id.startswith('controller:'):
            return controller_reactive(self.settings['controller'], int(device_id.split(':')[1]), reactive)
        return reactive

    def tick(self, now=None):
        if self.closed: return
        now = time.monotonic() if now is None else now
        self.drain_discovery()
        self.drain_loads()
        if now - self.last_catalog >= 0.5:
            if self.catalog.refresh(now, self.bridge.led_connected, self.settings['controller']['index'], self.bridge.led_indices):
                self.on_change('devices')
            self.last_catalog = now
        if self.run_server and now - self.last_server_check >= 1:
            self.ensure_server(); self.last_server_check = now
        r = self.settings['reactive']
        readings = []
        for track in self.tracks:
            player = track.player
            reading = dict(volume=player.audio_meter[0], bass=player.audio_meter[1], time=player.audio_meter[2], beat=player.beat_meter,
                           state=player.state, rumble_left=player.rumble_meter[0], rumble_right=player.rumble_meter[1],
                           purposes=track.config['purposes'], targets=track.config['targets'], colors=track.config['colors'], signals=track.config['signals'], tuning=track.config['tuning'])
            readings.append(track.effects.prepare(reading, now, r['sensitivity'], r['gain_stabilizer'], r['vibration_smoothing_ms']))
            if player.error: track.error = player.error
        metrics = route_levels(readings, now)
        metrics['devices'] = {d['id']: route_device(readings, d['id'], self._reactive_for(d['id']), self.settings['background'], self.settings['background_high'], now) for d in self.catalog.devices}
        if now < self.test_until:
            pulse = 1.0 if (3 - (self.test_until - now)) % 0.5 < 0.125 else 0.0
            metrics = dict(volume=pulse, bass=pulse, beat=pulse, playing=True, tracks=0, rumble_left=pulse, rumble_right=pulse * 0.05)
            metrics['devices'] = {d['id']: {**metrics, 'color_assigned': True, 'rumble_assigned': True} for d in self.catalog.devices}
        metrics = self.delay.apply(metrics, r['signal_offset_ms'], now)
        smoothing = smoothing_amount(now - self.last_tick, r['color_smoothing_ms'])
        self.color_level += (color_response(metrics, r) - self.color_level) * smoothing
        amounts, colors = {}, {}
        for device_id, packet in metrics.get('devices', {}).items():
            previous = self.device_levels.get(device_id, 0)
            amounts[device_id] = previous + (color_response(packet, self._reactive_for(device_id)) - previous) * smoothing
            if packet.get('color'):
                colors[device_id] = mix_color(self.device_colors.get(device_id, packet['palette']['low']), packet['color'], smoothing)
        self.device_levels, self.device_colors = amounts, colors
        self.last_tick, self.metrics = now, metrics
        if self.run_hardware:
            self.bridge.update(metrics, self.settings['controller'], self.settings['background'], self.settings['background_high'], self.color_level,
                               device_metrics=metrics.get('devices', {}), device_amounts=amounts, device_colors=colors)
        if metrics != self.last_metrics or metrics['playing']:
            atomic_json(self.audio_path, metrics); self.last_metrics = metrics

    def ensure_server(self):
        if self.network_error or self.network_pending: return
        def next_port():
            if self.server is not None:
                self.server.terminate()
                try: self.server.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.server.kill(); self.server.wait(timeout=1)
                self.server = None
            self.port += 1
            if self.port > 8010:
                self.run_server = False
                self.status = 'Ports 8000–8010 are busy. Close another room.'
        try:
            with self.opener.open(self.site_url + 'health', timeout=0.15) as response:
                health = json.load(response)
            if health.get('instance') == instance_id(self.directory) and health.get('signalControls') == 1:
                return
            next_port()
            return
        except (ValueError, urllib.error.HTTPError):
            next_port()
            return
        except OSError:
            if self.server is not None and self.server.poll() is None and time.monotonic() - self.server_started > 4:
                next_port()
                return
            if self.server is None or self.server.poll() is not None:
                try:
                    node = node_executable(self.directory)
                    with (self.directory / 'server.log').open('a', encoding='utf-8') as out, (self.directory / 'server-error.log').open('a', encoding='utf-8') as err:
                        self.server = subprocess.Popen([str(node), str(RESOURCE_DIR / 'server.mjs')], cwd=self.directory, stdout=out, stderr=err,
                            env=server_environment(self.directory, self.host, self.subnet, self.port), creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                    (self.directory / '.server.pid').write_text(str(self.server.pid))
                    self.server_started = time.monotonic()
                except OSError as error:
                    self.status = str(error)

    def close(self):
        if self.closed: return
        self.closed = True
        self.stop_all(); self.save(); self.bridge.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.server is not None:
            self.server.terminate()
            try: self.server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.server.kill(); self.server.wait(timeout=3)
        atomic_json(self.directory / '.controller-devices.json', {'updated': time.time() * 1000, 'devices': []})
        atomic_json(self.audio_path, {'volume': 0, 'bass': 0, 'playing': False, 'tracks': 0})
