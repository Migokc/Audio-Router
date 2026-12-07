"""Audio Router + Live Room. Launch with Open Editor.cmd."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time
import tkinter as tk
from tkinter import ttk
import urllib.request
import webbrowser

import audio_player as player
from audio_features import route_levels, SignalDelay, remap_color, color_response
from track_controls import ColorRange, PURPOSES
from color_picker import ColorPicker
from color_tools import rgb
from controller_support import ControllerBridge, DEFAULT_CONTROLLER, validate_config, controller_reactive
from controller_groups import ControllerGroups
from device_routing import ConnectedDevices, route_device
from color_tools import mix_color
from strip_settings import DEFAULT_STRIP, validate_strip
from signal_controls import TrackEffects, validate_signals, smoothing_amount
from app_runtime import DATA_DIR, RESOURCE_DIR, initialize_data, detect_network, node_executable, server_environment, instance_id

DIRECTORY = DATA_DIR
STATE_FILE = DIRECTORY / 'website-state.json'
AUDIO_FILE = DIRECTORY / '.audio-state.json'
DEFAULTS = {'mode': 'volume', 'haptics': 'bass', 'sensitivity': 1.5, 'threshold': 0.45, 'signal_offset_ms': 0, 'color_min': 0.0, 'color_max': 1.0, 'color_smoothing_ms': 100, 'vibration_smoothing_ms': 0, 'gain_stabilizer': False}


def atomic_json(path, state):
    temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(state, ensure_ascii=False) + '\n', encoding='utf-8')
    for attempt in range(5):
        try:
            os.replace(temporary, path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.005 * (attempt + 1))


def save_state(text, background, reactive=None, background_high='#ffffff', controller=None, track_routes=None, track_sources=None, track_targets=None, track_colors=None, led_strip=None, track_signals=None):
    if len(text) > 10000:
        raise ValueError('Text must be 10,000 characters or fewer.')
    rgb(background)
    rgb(background_high)
    reactive = reactive or dict(DEFAULTS)
    remap_color(0, reactive.get('color_min', 0), reactive.get('color_max', 1))
    for key, limit in [('color_smoothing_ms', 1000), ('vibration_smoothing_ms', 500)]:
        if type(reactive.get(key, DEFAULTS[key])) not in (int, float) or not math.isfinite(reactive.get(key, DEFAULTS[key])) or not 0 <= reactive.get(key, DEFAULTS[key]) <= limit:
            raise ValueError('Invalid effect smoothing.')
    if type(reactive.get('gain_stabilizer', False)) is not bool:
        raise ValueError('Invalid gain stabilizer setting.')
    state = {'text': text, 'background': background.lower(), 'background_high': background_high.lower(), 'reactive': reactive, 'controller': validate_config(controller or dict(DEFAULT_CONTROLLER))}
    state['led_strip'] = validate_strip(DEFAULT_STRIP if led_strip is None else led_strip)
    if track_routes is not None:
        if not isinstance(track_routes, list) or len(track_routes) > 128 or any(not isinstance(route, list) or any(key not in PURPOSES for key in route) for route in track_routes):
            raise ValueError('Invalid per-track purposes.')
        state['track_routes'] = track_routes
    if track_sources is not None:
        if not isinstance(track_sources, list) or len(track_sources) > 128 or any(type(item.get('realtime')) is not bool or not isinstance(item.get('speaker'), str) for item in track_sources):
            raise ValueError('Invalid per-track source settings.')
        state['track_sources'] = track_sources
    if track_targets is not None:
        if not isinstance(track_targets, list) or any(not isinstance(targets, list) or any(not isinstance(key, str) or (key != '*' and not re.fullmatch(r'[a-f0-9-]{36}|controller:[0-3]|strip:[a-f0-9-]{36}', key)) for key in targets) for targets in track_targets):
            raise ValueError('Invalid track destinations.')
        state['track_targets'] = track_targets
    if track_colors is not None:
        for colors in track_colors:
            if type(colors.get('enabled')) is not bool:
                raise ValueError('Invalid track palette.')
            rgb(colors['low'])
            rgb(colors['high'])
        state['track_colors'] = track_colors
    if track_signals is not None:
        if not isinstance(track_signals, list) or len(track_signals) > 128:
            raise ValueError('Invalid track signals.')
        state['track_signals'] = [validate_signals(profile) for profile in track_signals]
    atomic_json(STATE_FILE, state)
    return state


class AudioRoom(player.App):
    def __init__(self):
        self.ready = False
        self.settings = json.loads(STATE_FILE.read_text(encoding='utf-8'))
        self.settings['reactive'] = {**DEFAULTS, **self.settings.get('reactive', {})}
        self.settings.setdefault('background_high', '#ffffff')
        self.settings['controller'] = {**DEFAULT_CONTROLLER, **self.settings.get('controller', {})}
        self.settings['led_strip'] = validate_strip({**DEFAULT_STRIP, **self.settings.get('led_strip', {})})
        self.pairing_info = {}
        self.controller_bridge = ControllerBridge(DIRECTORY / '.controller-light-backup.json')
        self.controller_signature = None
        self.device_catalog = ConnectedDevices(STATE_FILE.parent, atomic_json)
        self.last_device_refresh = -1
        self.track_effects = {}
        self.device_color_levels = {}
        self.device_display_colors = {}
        self.color_level = 0
        self.last_tick = time.monotonic()
        self.signal_delay = SignalDelay()
        self.pending = None
        self.test_until = 0
        self.last_metrics = None
        self.starting = False
        self.check_attempts = 0
        self.server_process = None
        self.network_error = ''
        try:
            self.network_host, self.network_subnet = detect_network()
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            self.network_host, self.network_subnet = '127.0.0.1', '127.0.0.1/32'
            self.network_error = str(error)
        self.site_url = f'http://{self.network_host}:8000/'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        super().__init__()
        self.ready = True
        self.title('AudioRouter — Live Room')
        self.geometry('1320x820')
        self.minsize(1120, 700)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.after(100, self.ensure_server)
        self.after(50, self.tick_audio)
        self.apply()

    def _build_ui(self):
        super()._build_ui()
        p = player
        style = ttk.Style(self)
        style.configure('Room.TNotebook', background=p.BG, borderwidth=0)
        style.configure('Room.TNotebook.Tab', background=p.BORDER, foreground=p.SUBTEXT, padding=(18, 9), font=p.FONT_B)
        style.map('Room.TNotebook.Tab', background=[('selected', p.PANEL)], foreground=[('selected', p.TEXT)])
        self.tabs = ttk.Notebook(self, style='Room.TNotebook')
        self.tabs.pack(fill='x', padx=18, pady=(12, 0), before=self._scroll)
        self.website_tab = tk.Frame(self.tabs, bg=p.PANEL)
        self.controller_tab = tk.Frame(self.tabs, bg=p.PANEL)
        self.strip_tab = tk.Frame(self.tabs, bg=p.PANEL)
        self.tabs.add(self.website_tab, text='Website & signal')
        self.tabs.add(self.controller_tab, text='Controller options')
        self.tabs.add(self.strip_tab, text='LED stips')
        panel = tk.Frame(self.website_tab, bg=p.PANEL, padx=16, pady=14)
        panel.pack(fill='both', expand=True)
        panel.columnconfigure(0, weight=3)
        panel.columnconfigure(1, weight=2)
        panel.columnconfigure(2, weight=2)
        tk.Label(panel, text='LIVE ROOM  /  LOCAL NETWORK', font=p.FONT_H, bg=p.PANEL, fg=p.PLAY_CLR).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 12))
        text_panel = tk.Frame(panel, bg=p.PANEL)
        text_panel.grid(row=1, column=0, sticky='nsew', padx=(0, 20))
        self.label(text_panel, 'WEBSITE TEXT').pack(anchor='w')
        self.text = tk.Text(text_panel, height=3, width=38, wrap='word', font=('Courier New', 13), bg=p.BG, fg=p.TEXT, insertbackground=p.TEXT, relief='flat', padx=10, pady=8, undo=True)
        self.text.pack(fill='x', pady=(6, 10))
        self.text.insert('1.0', self.settings['text'])
        self.text.edit_modified(False)
        self.text.bind('<<Modified>>', self.text_changed)
        self.background = tk.StringVar(value=self.settings['background'])
        self.background_high = tk.StringVar(value=self.settings['background_high'])
        self.color_swatches = []
        for label, variable in [('0% COLOR', self.background), ('100% COLOR', self.background_high)]:
            row = tk.Frame(text_panel, bg=p.PANEL)
            row.pack(fill='x', pady=(0, 7))
            tk.Label(row, text=label, bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, width=11, anchor='w').pack(side='left')
            swatch = tk.Label(row, bg=variable.get(), width=3)
            swatch.pack(side='left', padx=(0, 8), ipady=3)
            self.color_swatches.append(swatch)
            tk.Entry(row, textvariable=variable, width=9, bg=p.BORDER, fg=p.TEXT, insertbackground=p.TEXT, relief='flat', font=p.FONT_B).pack(side='left', ipady=4)
            self.button(row, 'Pick', p.BORDER, lambda var=variable, title=label: self.choose_color(var, title)).pack(side='left', padx=8)
        self.led_enabled = tk.BooleanVar(value=self.settings['controller']['led_enabled'])
        tk.Checkbutton(text_panel, text='Sync controller LEDs with these colors', variable=self.led_enabled, bg=p.PANEL, fg=p.TEXT, selectcolor=p.BORDER, activebackground=p.PANEL, activeforeground=p.TEXT, font=p.FONT_S).pack(anchor='w', pady=(3, 0))
        self.led_status = tk.StringVar(value='LED sync off')
        tk.Label(text_panel, textvariable=self.led_status, bg=p.PANEL, fg=p.SUBTEXT, wraplength=370, justify='left', font=p.FONT_S).pack(anchor='w', pady=(4, 0))

        controls = tk.Frame(panel, bg=p.PANEL)
        controls.grid(row=1, column=1, sticky='nsew', padx=(0, 20))
        reactive = self.settings['reactive']
        self.mode = tk.StringVar(value=reactive['mode'].title())
        self.haptics = tk.StringVar(value=reactive['haptics'].title())
        self.sensitivity = tk.DoubleVar(value=reactive['sensitivity'])
        self.threshold = tk.DoubleVar(value=reactive['threshold'])
        self.signal_offset = tk.IntVar(value=reactive['signal_offset_ms'])
        self.color_smoothing = tk.IntVar(value=reactive['color_smoothing_ms'])
        self.vibration_smoothing = tk.IntVar(value=reactive['vibration_smoothing_ms'])
        self.gain_stabilizer = tk.BooleanVar(value=reactive['gain_stabilizer'])
        self.colors_enabled = tk.BooleanVar(value=reactive['mode'] != 'off')
        for index, (label, variable, maximum) in enumerate([('COLOR SMOOTHING (ms)', self.color_smoothing, 1000), ('VIBRATION SMOOTHING (ms)', self.vibration_smoothing, 500)]):
            self.label(controls, label).grid(row=index, column=0, sticky='w')
            self.scale(controls, variable, 0, maximum, 10).grid(row=index, column=1, sticky='ew')
        self.label(controls, 'SENSITIVITY').grid(row=2, column=0, sticky='w', pady=(8, 0))
        self.scale(controls, self.sensitivity, 0.2, 5, 0.1).grid(row=2, column=1, sticky='ew')
        self.label(controls, 'PULSE THRESHOLD').grid(row=3, column=0, sticky='w')
        self.scale(controls, self.threshold, 0.05, 1, 0.05).grid(row=3, column=1, sticky='ew')
        self.label(controls, 'SIGNAL OFFSET (ms)').grid(row=4, column=0, sticky='w', pady=(8, 0))
        tk.Spinbox(controls, from_=-2000, to=2000, increment=10, textvariable=self.signal_offset, width=10, bg=p.BORDER, fg=p.TEXT, insertbackground=p.TEXT, buttonbackground=p.ACCENT, relief='flat', font=p.FONT_B).grid(row=4, column=1, sticky='e', pady=(8, 0))
        tk.Label(controls, text='− anticipates · + delays\nApplied before transmission', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, justify='left').grid(row=5, column=0, columnspan=2, sticky='w', pady=(6, 0))

        tk.Checkbutton(controls, text='Gain stabilizer · effects only', variable=self.gain_stabilizer, bg=p.PANEL, fg=p.TEXT, selectcolor=p.BORDER, activebackground=p.PANEL, activeforeground=p.TEXT, font=p.FONT_S).grid(row=6, column=0, columnspan=2, sticky='w', pady=(6, 0))
        tk.Checkbutton(controls, text='Enable color effects', variable=self.colors_enabled, command=lambda: self.mode.set('Volume' if self.colors_enabled.get() else 'Off'), bg=p.PANEL, fg=p.TEXT, selectcolor=p.BORDER, activebackground=p.PANEL, activeforeground=p.TEXT, font=p.FONT_S).grid(row=7, column=0, columnspan=2, sticky='w')
        tk.Label(controls, text='Choose Volume / Bass / Beat per track below.\n0 ms = immediate; higher = softer transitions.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, justify='left').grid(row=8, column=0, columnspan=2, sticky='w', pady=(4, 0))

        monitor = tk.Frame(panel, bg=p.PANEL)
        monitor.grid(row=1, column=2, sticky='nsew')
        self.meters = {}
        for name, color in [('VOLUME', p.ACCENT), ('BASS 40–180 Hz', p.SEEK_CLR), ('BEAT', p.PLAY_CLR)]:
            row = tk.Frame(monitor, bg=p.PANEL)
            row.pack(fill='x', pady=(0, 8))
            self.label(row, name).pack(anchor='w')
            meter = tk.Canvas(row, width=230, height=10, bg=p.BORDER, highlightthickness=0)
            meter.pack(fill='x', pady=(5, 0))
            bar = meter.create_rectangle(0, 0, 0, 10, fill=color, outline='')
            self.meters[name] = (meter, bar)
        actions = tk.Frame(monitor, bg=p.PANEL)
        actions.pack(fill='x', pady=(6, 0))
        self.button(actions, 'Open room', p.PLAY_CLR, lambda: webbrowser.open(self.site_url)).pack(side='left', padx=(0, 8))
        self.button(actions, 'Test pulse', p.SEEK_CLR, self.test_pulse).pack(side='left')
        self.site_url_label = tk.StringVar(value=self.site_url)
        tk.Label(monitor, textvariable=self.site_url_label, bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S).pack(anchor='w', pady=(10, 0))
        self.pairing_status = tk.StringVar(value='LED pairing: preparing…')
        tk.Label(monitor, textvariable=self.pairing_status, bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S).pack(anchor='w', pady=(5, 0))
        self.button(monitor, 'LED pairing details', p.SEEK_CLR, self.show_pairing_details).pack(anchor='w', pady=(6, 0))
        self.status = tk.StringVar(value='Connecting…')
        tk.Label(panel, textvariable=self.status, bg=p.PANEL, fg=p.PLAY_CLR, font=p.FONT_S, anchor='w').grid(row=2, column=0, columnspan=3, sticky='ew', pady=(12, 0))
        tk.Label(panel, text='Audio plays on routed speakers. Phones follow the signal. Tap Enable vibration on each supported phone.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, anchor='w').grid(row=3, column=0, columnspan=3, sticky='ew', pady=(4, 0))
        self.build_controller_tab()
        self.build_strip_tab()
        for variable in (self.background, self.background_high, self.mode, self.haptics, self.sensitivity, self.threshold, self.signal_offset, self.led_enabled, self.rumble_enabled, self.rumble_slot, self.rumble_gain, self.rumble_threshold, self.controller_grouped, self.color_smoothing, self.vibration_smoothing, self.gain_stabilizer):
            variable.trace_add('write', lambda *_: self.schedule_save())

    def build_strip_tab(self):
        p = player
        frame = tk.Frame(self.strip_tab, bg=p.PANEL, padx=24, pady=18)
        frame.pack(fill='both', expand=True)
        tk.Label(frame, text='LED STRIP COLOR RANGE', bg=p.PANEL, fg=p.PLAY_CLR, font=p.FONT_H).pack(anchor='w')
        tk.Label(frame, text='Min → 0% color · Max → 100% color\nL devices use the main or track colors, with their own input range.\nPair on the phone below Enable vibration; choose the L tag in At:.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, justify='left').pack(anchor='w', pady=(10, 14))
        config = self.settings['led_strip']
        self.strip_color_range = ColorRange(frame, config['color_min'], config['color_max'], self.schedule_save)
        self.strip_color_range.pack(fill='x')

    def reactive_for_device(self, device_id):
        if device_id.startswith('strip:'):
            return {**self.settings['reactive'], **self.settings['led_strip']}
        if device_id.startswith('controller:'):
            return controller_reactive(self.settings['controller'], int(device_id.split(':')[1]), self.settings['reactive'])
        return self.settings['reactive']

    def show_pairing_details(self):
        dialog = tk.Toplevel(self)
        dialog.title('Local LED pairing')
        dialog.configure(bg=player.PANEL)
        details = (f"Phone room: {self.site_url}\n\n"
            'On the phone, open the room and tap Connect LED strip below Enable vibration. '
            'It opens the hosted HTTPS interface. Tap Connect to PC and allow local network access, '
            'then tap Connect LED strip and choose BJ_LED_M. No certificate installation is needed.\n\n'
            'Keep the phone on the PC’s Wi-Fi with this page visible and MohuanLED disconnected. '
            'Each strip appears separately as L1, L2, etc. in the tracks’ At: list. '
            'The phone keeps its own visuals and vibration.\n\n'
            'The hosted page needs internet to load; live signals stay on your local network. '
            'Use current Chrome on Android. The hosted interface must be published before this setup link works.')
        text = tk.Text(dialog, width=76, height=18, wrap='word', bg=player.PANEL, fg=player.TEXT, font=player.FONT_S, relief='flat', padx=18, pady=18)
        text.insert('1.0', details)
        text.configure(state='disabled')
        text.pack(fill='both', expand=True)

    def build_controller_tab(self):
        p = player
        config = self.settings['controller']
        frame = tk.Frame(self.controller_tab, bg=p.PANEL, padx=24, pady=18)
        frame.pack(fill='both', expand=True)
        self.rumble_enabled = tk.BooleanVar(value=config['rumble_enabled'])
        self.rumble_slot = tk.StringVar(value=str(config['index'] + 1))
        self.rumble_gain = tk.DoubleVar(value=config['gain'])
        self.rumble_threshold = tk.DoubleVar(value=config['threshold'])
        self.controller_grouped = tk.BooleanVar(value=config.get('grouped', False))
        tk.Label(frame, text='CONTROLLER OPTIONS', bg=p.PANEL, fg=p.PLAY_CLR, font=p.FONT_H).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 14))
        left = tk.Frame(frame, bg=p.PANEL)
        left.grid(row=1, column=0, columnspan=2, rowspan=5, sticky='nw')
        tk.Checkbutton(left, text='Enable audio-driven rumble', variable=self.rumble_enabled, bg=p.PANEL, fg=p.TEXT, selectcolor=p.BORDER, activebackground=p.PANEL, activeforeground=p.TEXT, font=p.FONT_B).pack(anchor='w')
        tk.Checkbutton(left, text='Use controller setting groups', variable=self.controller_grouped, command=self._toggle_controller_groups,
            bg=p.PANEL, fg=p.TEXT, selectcolor=p.BORDER, activebackground=p.PANEL, activeforeground=p.TEXT, font=p.FONT_B).pack(anchor='w', pady=(5, 10))
        self.shared_controller_controls = tk.Frame(left, bg=p.PANEL)
        for index, (label, variable) in enumerate([('SHARED STRENGTH', self.rumble_gain), ('SHARED THRESHOLD', self.rumble_threshold)]):
            self.label(self.shared_controller_controls, label).grid(row=index, column=0, sticky='w')
            self.scale(self.shared_controller_controls, variable, 0, 1, 0.05).grid(row=index, column=1, padx=18)
        self.controller_groups = ControllerGroups(left, config.get('groups', []), self._controller_groups_changed)
        self.controller_groups.set_devices(self.device_catalog.known)
        self.controller_footer = tk.Frame(left, bg=p.PANEL)
        self.controller_footer.pack(fill='x')
        self.add_controller_set_button = self.button(self.controller_footer, '+ Add settings set', p.ADD_CLR, self._add_controller_group)
        slot = tk.Frame(self.controller_footer, bg=p.PANEL)
        slot.pack(fill='x', pady=(10, 0))
        self.label(slot, 'MOTOR METER CONTROLLER').pack(side='left')
        ttk.Combobox(slot, textvariable=self.rumble_slot, values=['1', '2', '3', '4'], state='readonly', width=5, font=p.FONT_B).pack(side='left', padx=10)
        self.button(self.controller_footer, 'Connect / reconnect', p.SEEK_CLR, self.reconnect_controller).pack(anchor='w', pady=(10, 8))
        tk.Label(self.controller_footer, text='For: Rumble enables track input. At: chooses destinations.\nThreshold measures input before Strength. Unassigned controllers use shared defaults.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, wraplength=500, justify='left').pack(anchor='w')
        details = tk.Frame(frame, bg=p.PANEL, padx=35)
        details.grid(row=1, column=2, rowspan=5, sticky='nw')
        tk.Label(details, text='WEBSITE / SHARED COLOR RANGE', bg=p.PANEL, fg=p.TEXT, font=p.FONT_H).pack(anchor='w')
        tk.Label(details, text='Min → 0% color · Max → 100% color\nThe range is stretched across the gradient.\nController sets can override this range for their LEDs.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, justify='left').pack(anchor='w', pady=(10, 14))
        reactive = self.settings['reactive']
        self.color_range = ColorRange(details, reactive['color_min'], reactive['color_max'], self.schedule_save)
        self.color_range.pack(fill='x')
        self.color_range_status = tk.StringVar(value='Color input 0% → output 0%')
        tk.Label(details, textvariable=self.color_range_status, bg=p.PANEL, fg=p.PLAY_CLR, font=p.FONT_S).pack(anchor='w', pady=(6, 4))
        tk.Label(details, text='Drag either handle. Arrows adjust; Space selects the other.\nInput range is measured after Sensitivity.', bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, justify='left').pack(anchor='w', pady=(0, 12))
        self.motor_status = tk.StringVar(value='LEFT 0%   RIGHT 0%')
        tk.Label(details, textvariable=self.motor_status, bg=p.PANEL, fg=p.ACCENT, font=p.FONT_H).pack(anchor='w')
        self.controller_status = tk.StringVar(value='Controller rumble off')
        tk.Label(frame, textvariable=self.controller_status, bg=p.PANEL, fg=p.SUBTEXT, font=p.FONT_S, wraplength=1000, justify='left').grid(row=6, column=0, columnspan=3, sticky='w')
        self._toggle_controller_groups()

    def _add_controller_group(self):
        minimum, maximum = self.color_range.get()
        self.controller_groups.add({'name': f'Set {len(self.controller_groups.rows) + 1}', 'members': [], 'rumble_enabled': True,
            'gain': self.rumble_gain.get(), 'threshold': self.rumble_threshold.get(), 'color_min': minimum, 'color_max': maximum})

    def _toggle_controller_groups(self):
        self.shared_controller_controls.pack_forget()
        self.controller_groups.pack_forget()
        self.add_controller_set_button.pack_forget()
        if self.controller_grouped.get():
            if not self.controller_groups.rows:
                minimum, maximum = self.color_range.get()
                self.controller_groups.add({'name': 'Set 1', 'members': ['*'], 'rumble_enabled': True,
                    'gain': self.rumble_gain.get(), 'threshold': self.rumble_threshold.get(), 'color_min': minimum, 'color_max': maximum}, notify=False)
            self.controller_groups.pack(fill='both', expand=True, before=self.controller_footer)
            self.add_controller_set_button.pack(anchor='w', pady=(0, 5))
        else:
            self.shared_controller_controls.pack(anchor='w', before=self.controller_footer)
        if self.ready:
            self.schedule_save()

    def _controller_groups_changed(self):
        if self.ready:
            self.signal_delay = SignalDelay()
            self.schedule_save()

    def _add_track(self):
        super()._add_track()
        index = len(self.tracks) - 1
        saved = self.settings.get('track_routes', [])
        if not self.ready and index < len(saved):
            self.tracks[index].purpose_selector.set_selected(saved[index], notify=False)
        elif self.ready:
            self.routing_changed()
        sources = self.settings.get('track_sources', [])
        if not self.ready and index < len(sources):
            row = self.tracks[index]
            stored = sources[index]
            speaker = stored.get('speaker', row.var_dev1.get())
            without_index = speaker.split('] ', 1)[-1]
            matches = [player.device_label(*device) for device in row.devices if device[1] == without_index]
            row.var_dev1.set(matches[0] if len(matches) == 1 else speaker)
            row.realtime.set(bool(stored.get('realtime')))
            row._toggle_realtime()
        row = self.tracks[index]
        self.track_effects[row] = TrackEffects()
        saved_signals = self.settings.get('track_signals', [])
        legacy = {'color': self.settings['reactive']['mode'] if self.settings['reactive']['mode'] != 'off' else 'volume', 'vibration': self.settings['reactive']['haptics'], 'rumble': 'bass'}
        profile = validate_signals(saved_signals[index] if not self.ready and index < len(saved_signals) else legacy)
        for key, variable in row.signal_variables.items():
            variable.set(profile[key].title())
        row.device_selector.set_devices(self.device_catalog.known)
        if not self.ready:
            targets = self.settings.get('track_targets', [])
            if index < len(targets):
                row.device_selector.set_selected(targets[index], notify=False)
            palettes = self.settings.get('track_colors', [])
            if index < len(palettes):
                row.custom_low.set(palettes[index]['low'])
                row.custom_high.set(palettes[index]['high'])
                row.custom_colors.set(palettes[index]['enabled'])
                row._palette_changed(notify=False)

    def _remove_track(self, row):
        super()._remove_track(row)
        self.track_effects.pop(row, None)
        self.routing_changed()

    def routing_changed(self):
        if self.ready:
            self.signal_delay = SignalDelay()
            self.last_metrics = None
            self.schedule_save()

    def label(self, parent, text):
        return tk.Label(parent, text=text, bg=player.PANEL, fg=player.SUBTEXT, font=player.FONT_S)

    def button(self, parent, text, color, command):
        return tk.Button(parent, text=text, font=player.FONT_B, bg=color, fg=player.TEXT if color == player.BORDER else '#000000', activebackground=color, relief='flat', padx=10, pady=5, command=command)

    def scale(self, parent, variable, minimum, maximum, step):
        return tk.Scale(parent, from_=minimum, to=maximum, resolution=step, orient='horizontal', variable=variable, length=135, bg=player.PANEL, fg=player.TEXT, troughcolor=player.BORDER, highlightthickness=0, font=player.FONT_S, sliderlength=12)

    def text_changed(self, _event=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self.schedule_save()

    def schedule_save(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
        self.pending = self.after(100, self.apply)

    def apply(self):
        self.pending = None
        try:
            offset = self.signal_offset.get()
            if not -2000 <= offset <= 2000:
                raise ValueError('Signal offset must be between −2000 and +2000 ms.')
            minimum, maximum = self.color_range.get()
            reactive = {'mode': self.mode.get().lower(), 'haptics': self.haptics.get().lower(), 'sensitivity': self.sensitivity.get(), 'threshold': self.threshold.get(), 'signal_offset_ms': offset, 'color_min': minimum, 'color_max': maximum, 'color_smoothing_ms': self.color_smoothing.get(), 'vibration_smoothing_ms': self.vibration_smoothing.get(), 'gain_stabilizer': self.gain_stabilizer.get()}
            for row in self.tracks:
                row._player.signal_offset_ms = offset
            controller = {'led_enabled': self.led_enabled.get(), 'rumble_enabled': self.rumble_enabled.get(), 'index': int(self.rumble_slot.get()) - 1, 'gain': self.rumble_gain.get(), 'threshold': self.rumble_threshold.get(),
                'grouped': self.controller_grouped.get(), 'groups': self.controller_groups.snapshot()}
            strip_minimum, strip_maximum = self.strip_color_range.get()
            self.settings = save_state(self.text.get('1.0', 'end-1c'), self.background.get(), reactive, self.background_high.get(), controller,
                [list(row.purposes) for row in self.tracks], [{'realtime': row.realtime.get(), 'speaker': row.var_dev1.get()} for row in self.tracks],
                [row.targets for row in self.tracks], [row.colors for row in self.tracks], {'color_min': strip_minimum, 'color_max': strip_maximum}, [row.signals for row in self.tracks])
            for swatch, color in zip(self.color_swatches, [self.settings['background'], self.settings['background_high']]):
                swatch.configure(bg=color)
            active = controller['led_enabled'] or controller['rumble_enabled']
            if active and (self.controller_bridge.process is None or self.controller_signature != controller['led_enabled']):
                self.controller_bridge.start(controller)
            elif not active and self.controller_bridge.process is not None:
                self.controller_bridge.close()
            self.controller_signature = controller['led_enabled']
            self.status.set('LIVE  /  Changes saved · connected screens update automatically')
        except (OSError, ValueError, tk.TclError) as error:
            self.status.set(str(error))

    def choose_color(self, variable, title):
        ColorPicker(self, variable.get(), title, variable.set)

    def reconnect_controller(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
        self.apply()
        config = self.settings['controller']
        if config['led_enabled'] or config['rumble_enabled']:
            self.controller_bridge.start(config)
        else:
            self.controller_status.set('Enable controller rumble first.')

    def test_pulse(self):
        self.test_until = time.monotonic() + 3
        detail = 'visual + controller/phone pulses' if self.rumble_enabled.get() else 'visual + phone pulses; controller rumble is off'
        self.status.set(f'TEST PULSE  /  Three seconds of {detail}; no sound')

    def _stop_all(self):
        self.test_until = 0
        super()._stop_all()

    def tick_audio(self):
        now = time.monotonic()
        if now - self.last_device_refresh >= 0.5:
            try:
                changed = self.device_catalog.refresh(now, self.controller_bridge.led_connected, self.settings['controller']['index'], self.controller_bridge.led_indices)
                if changed:
                    for row in self.tracks:
                        row.device_selector.set_devices(self.device_catalog.known)
                    self.controller_groups.set_devices(self.device_catalog.known)
            except OSError as error:
                self.status.set(f'Device discovery: {error}')
            self.last_device_refresh = now
        readings = [{'volume': row._player.audio_meter[0], 'bass': row._player.audio_meter[1], 'time': row._player.audio_meter[2],
                     'state': row._player.state, 'rumble_left': row._player.rumble_meter[0], 'rumble_right': row._player.rumble_meter[1],
                     'purposes': row.purposes, 'targets': row.targets, 'colors': row.colors, 'signals': row.signals, 'beat': row._player.beat_meter} for row in self.tracks]
        reactive = self.settings['reactive']
        readings = [self.track_effects[row].prepare(reading, now, reactive['sensitivity'], reactive['gain_stabilizer'], reactive['vibration_smoothing_ms']) for row, reading in zip(self.tracks, readings)]
        metrics = route_levels(readings, now)
        metrics['devices'] = {device['id']: route_device(readings, device['id'],
            self.reactive_for_device(device['id']),
            self.settings['background'], self.settings['background_high'], now) for device in self.device_catalog.devices}
        offset = self.settings['reactive']['signal_offset_ms']
        for row in self.tracks:
            row._player.signal_offset_ms = offset
        if now < self.test_until:
            # Start the diagnostic immediately; positive outgoing offsets still
            # delay its complete packet below. There is no file to look ahead in.
            pulse = 1.0 if (3 - (self.test_until - now)) % 0.5 < 0.125 else 0.0
            metrics = {'volume': pulse, 'bass': pulse, 'beat': pulse, 'playing': True, 'tracks': 0, 'rumble_left': pulse, 'rumble_right': pulse * 0.05}
            metrics['devices'] = {device['id']: {**metrics, 'color_assigned': True, 'rumble_assigned': True} for device in self.device_catalog.devices}
        metrics = self.signal_delay.apply(metrics, offset, now)
        reactive = self.settings['reactive']
        target = color_response(metrics, reactive)
        color_input = min(1, metrics.get('color_level', metrics.get(reactive['mode'], 0)) * reactive['sensitivity']) if metrics['playing'] and reactive['mode'] != 'off' else 0
        self.color_range.set_level(color_input)
        self.strip_color_range.set_level(max((min(1, packet.get('color_level', packet.get(reactive['mode'], 0)) * reactive['sensitivity']) for device_id, packet in metrics.get('devices', {}).items() if device_id.startswith('strip:') and packet.get('playing') and reactive['mode'] != 'off'), default=0))
        self.color_range_status.set(f'Color input {color_input:.0%} → output {target:.0%}')
        smoothing = smoothing_amount(now - self.last_tick, reactive['color_smoothing_ms'])
        self.color_level += (target - self.color_level) * smoothing
        packets = metrics.get('devices', {})
        amounts, colors = {}, {}
        for device_id, packet in packets.items():
            device_reactive = self.reactive_for_device(device_id)
            value = color_response(packet, device_reactive)
            previous = self.device_color_levels.get(device_id, 0)
            amounts[device_id] = previous + (value - previous) * smoothing
            if packet.get('color'):
                previous_color = self.device_display_colors.get(device_id, packet['palette']['low'])
                colors[device_id] = mix_color(previous_color, packet['color'], smoothing)
        self.device_color_levels, self.device_display_colors = amounts, colors
        self.last_tick = now
        self.controller_bridge.update(metrics, self.settings['controller'], self.settings['background'], self.settings['background_high'], self.color_level,
            device_metrics=packets, device_amounts=amounts, device_colors=colors)
        self.led_status.set(self.controller_bridge.status if self.settings['controller']['led_enabled'] else 'LED sync off')
        self.controller_status.set(self.controller_bridge.status)
        self.motor_status.set('LEFT %d%%   RIGHT %d%%' % tuple(round(value * 100) for value in self.controller_bridge.motors))
        for name, key in [('VOLUME', 'volume'), ('BASS 40–180 Hz', 'bass'), ('BEAT', 'beat')]:
            canvas, bar = self.meters[name]
            canvas.coords(bar, 0, 0, metrics.get(key, 0) * canvas.winfo_width(), 10)
        try:
            if metrics != self.last_metrics or metrics['playing']:
                atomic_json(AUDIO_FILE, metrics)
                self.last_metrics = metrics
        except OSError as error:
            self.status.set(f'Could not publish audio: {error}')
        self.after(50, self.tick_audio)

    def advance_server_port(self):
        port = int(self.site_url.rsplit(':', 1)[1].rstrip('/')) + 1
        if port > 8010:
            self.status.set('Website ports 8000-8010 are in use. Close another Audio Router instance.')
            return
        self.site_url = f'http://{self.network_host}:{port}/'
        self.site_url_label.set(self.site_url)
        self.after(10, self.ensure_server)

    def ensure_server(self):
        if self.network_error:
            self.status.set(self.network_error)
            return
        try:
            with self.opener.open(self.site_url + 'health', timeout=0.3) as response:
                health = json.load(response)
            if health.get('instance') != instance_id(STATE_FILE.parent) or health.get('stripRelay') != 2 or health.get('signalControls') != 1:
                if self.starting:
                    raise OSError('Another app is using the website port.')
                self.advance_server_port()
                return
            self.pairing_info = health
            self.pairing_status.set('LED pairing: hosted interface · Chrome on Android')
            return
        except (OSError, ValueError) as error:
            if isinstance(error, urllib.error.HTTPError) and not self.starting:
                self.advance_server_port()
                return
            if not self.starting:
                try:
                    node = node_executable(STATE_FILE.parent)
                    port = int(self.site_url.rsplit(':', 1)[1].rstrip('/'))
                    with (DIRECTORY / 'server.log').open('a', encoding='utf-8') as output, (DIRECTORY / 'server-error.log').open('a', encoding='utf-8') as errors:
                        process = subprocess.Popen([str(node), str(RESOURCE_DIR / 'server.mjs')], cwd=STATE_FILE.parent, stdout=output, stderr=errors,
                            env=server_environment(STATE_FILE.parent, self.network_host, self.network_subnet, port), creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                    self.server_process = process
                    (DIRECTORY / '.server.pid').write_text(str(process.pid), encoding='utf-8')
                    self.starting = True
                except OSError as error:
                    self.status.set(f'Could not start server: {error}')
                    return
            self.check_attempts += 1
            if self.check_attempts < 12:
                self.after(500, self.ensure_server)
            else:
                self.status.set('Server unavailable. Check server-error.log and your Wi-Fi address.')

    def close(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.apply()
        self._stop_all()
        self.controller_bridge.close()
        if self.server_process is not None:
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.server_process.kill()
                self.server_process.wait(timeout=3)
        atomic_json(STATE_FILE.parent / '.controller-devices.json', {'updated': time.time() * 1000, 'devices': []})
        atomic_json(AUDIO_FILE, {'volume': 0, 'bass': 0, 'playing': False, 'tracks': 0})
        self.destroy()


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    initialize_data()
    app = AudioRoom()
    (DIRECTORY / '.editor.pid').write_text(str(os.getpid()), encoding='utf-8')
    app.mainloop()
