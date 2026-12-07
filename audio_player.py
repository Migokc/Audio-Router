"""
Audio Player with Per-Track Effect Routing
============================================
Dynamically add/remove file or realtime speaker tracks and assign their effects.
Supports pause/resume, per-track file offsets, and a shared file timeline.

Requirements:
    pip install sounddevice soundfile numpy pydub tkinterdnd2
    pip install PyAudioWPatch  # Windows speaker loopback for Realtime
    Pinned SoundFile builds decode MP3 directly. Only older builds need FFmpeg:
      macOS:   brew install ffmpeg
      Linux:   sudo apt install ffmpeg
      Windows: https://ffmpeg.org/download.html  (add to PATH)

Usage:
    python audio_player.py
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    _DND_OK = True
except ImportError:
    _DND_OK = False
    TkinterDnD = None
import threading
from queue import Empty, SimpleQueue
import numpy as np
import sounddevice as sd
import soundfile as sf
import time
import os
from audio_engine import PLAYBACK_HUB, SilentVoice, AudioThread
from audio_features import measure_block, measure_rumble, measure_features, signal_block, BeatDetector
from track_controls import PurposeChecklist, DeviceChecklist
from color_picker import ColorPicker
from color_tools import rgb
from speaker_capture import SpeakerCapture
from timeline import duration as timeline_duration, seek_players

try:
    from pydub import AudioSegment
    _PYDUB_OK = True
except ImportError:
    _PYDUB_OK = False

# Colour palette
BG        = "#0f0f14"
PANEL     = "#1a1a24"
ACCENT    = "#6c63ff"
TEXT      = "#e8e8f0"
SUBTEXT   = "#888899"
BORDER    = "#2a2a3a"
PLAY_CLR  = "#4ade80"
PAUSE_CLR = "#facc15"
STOP_CLR  = "#f87171"
SEEK_CLR  = "#38bdf8"
ADD_CLR   = "#a78bfa"
REM_CLR   = "#475569"

FONT_H = ("Courier New", 11, "bold")
FONT_B = ("Courier New", 10)
FONT_S = ("Courier New", 9)

CHUNK = 1024
ANALYSIS_ONLY = '(analysis only)'


def get_output_devices():
    devices = []
    apis = sd.query_hostapis()
    wasapi_defaults = {api['default_output_device'] for api in apis if 'WASAPI' in api['name']}
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            devices.append((i, f'{d["name"]} · {apis[d["hostapi"]]["name"]}'))
    return sorted(devices, key=lambda item: (item[0] not in wasapi_defaults, 'WASAPI' not in item[1], item[0]))


def device_label(index, name):
    return f'[{index}] {name}'


def fmt_time(seconds):
    neg = seconds < 0
    s = abs(int(seconds))
    m, s = divmod(s, 60)
    return f"{'-' if neg else ''}{m}:{s:02d}"


class Player:
    def __init__(self, on_state_change):
        self._cb        = on_state_change
        self._audio     = None
        self._sr        = None
        self._pos       = 0
        self._lock      = threading.Lock()
        self._pause_evt = threading.Event()
        self._stop_evt  = threading.Event()
        self._clock_reset = threading.Event()
        self._thread         = None
        self._resume_barrier = None
        self._start_barrier  = None
        self._volume         = 1.0   # 0.0 – 1.0
        self.state           = "idle"
        self.audio_meter     = (0.0, 0.0, 0.0)
        self.rumble_meter    = (0.0, 0.0)
        self.beat_meter = 0.0
        self._beat_detector = BeatDetector()
        self._beat_revision = None
        self.signal_offset_ms = 0
        self.error = ''
        self._seek_revision = 0
        self._render_cache = {}
        self._voice = None
        self._loaded_key = None
        self._transport_group = PLAYBACK_HUB.group_for(None)
        self._play_gate = self._transport_group.gate

    def load(self, filepath, offset_sec=0.0):
        stat = os.stat(filepath)
        key = (os.path.abspath(filepath), stat.st_mtime_ns, stat.st_size, offset_sec)
        if key == self._loaded_key:
            self._pos = 0
            self._seek_revision += 1
            return
        ext = filepath.rsplit(".", 1)[-1].lower()
        if ext == "mp3" and 'MP3' not in sf.available_formats():
            if not _PYDUB_OK:
                raise RuntimeError(
                    "pydub is not installed. Run: pip install pydub\n"
                    "FFmpeg is also required for MP3 decoding.")
            seg     = AudioSegment.from_mp3(filepath)
            sr      = seg.frame_rate
            samples = np.array(seg.get_array_of_samples(), dtype="float32")
            samples /= float(1 << (8 * seg.sample_width - 1))
            data    = samples.reshape(-1, seg.channels)
        else:
            data, sr = sf.read(filepath, dtype="float32", always_2d=True)

        self._sr = sr
        offset_frames = int(offset_sec * sr)
        if offset_frames >= 0:
            self._audio = data[min(offset_frames, len(data)):]
        else:
            silence     = np.zeros((-offset_frames, data.shape[1]), dtype="float32")
            self._audio = np.vstack([silence, data])
        self._loaded_key = key
        self._render_cache.clear()
        self._seek_revision += 1
        self._pos = 0

    def play(self, devices, start_barrier=None):
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError('The previous audio task is still stopping.')
        self.error = ''
        self._beat_revision = None
        self._stop_evt.clear()
        self._pause_evt.set()
        self._resume_barrier = None
        self._start_barrier  = start_barrier
        self._transport_group = PLAYBACK_HUB.group_for(start_barrier)
        self._play_gate = self._transport_group.gate
        self._set_state("playing")
        self._thread = threading.Thread(
            target=self._run, args=(devices,), daemon=True)
        self._thread.start()

    def pause(self):
        """Pause: audio thread blocks at _pause_evt."""
        if self.state == "playing":
            self._pos = self.position_frame
            self._clock_reset.set()
            self._pause_evt.clear()
            self._set_state("paused")

    def resume(self, barrier=None):
        """Resume. If *barrier* given, thread waits until all parties
        arrive before writing audio — lockstep resume across tracks."""
        if self.state == "paused":
            self._clock_reset.set()
            self._resume_barrier = barrier
            self._play_gate = PLAYBACK_HUB.group_for(barrier).gate
            self._pause_evt.set()
            self._set_state("playing")

    def stop(self):
        self._stop_evt.set()
        self._pause_evt.set()
        for barrier in (self._start_barrier, self._resume_barrier):
            if barrier is not None:
                try:
                    barrier.abort()
                except threading.BrokenBarrierError:
                    pass
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)
        self._pos = 0
        self._voice = None
        self.audio_meter = (0.0, 0.0, 0.0)
        self.rumble_meter = (0.0, 0.0)
        self.beat_meter = 0.0
        self._set_state("idle")

    def _measure_signal(self, block):
        revision = (self._seek_revision, self.signal_offset_ms)
        if self._beat_revision != revision:
            self._beat_detector.reset()
            self._beat_revision = revision
        values = measure_features(block, self._sr, self._beat_detector)
        self.beat_meter = self._beat_detector.value
        return values

    def seek(self, delta_sec):
        if self._audio is None or self._sr is None:
            return
        with self._lock:
            self._pos = max(0, min(
                self.position_frame + int(delta_sec * self._sr), len(self._audio)))
            self._seek_revision += 1
        self._clock_reset.set()

    def seek_to_frame(self, frame):
        """Jump to an absolute frame position (used for resync on resume)."""
        if self._audio is None:
            return
        with self._lock:
            self._pos = max(0, min(frame, len(self._audio)))
            self._seek_revision += 1
        self._clock_reset.set()

    @property
    def position_frame(self):
        return round(self.position_sec * self._sr) if self._sr else self._pos

    @property
    def volume(self):
        return self._volume

    @volume.setter
    def volume(self, v):
        self._volume = max(0.0, min(1.0, float(v)))

    @property
    def position_sec(self):
        if self._voice is not None and self._pause_evt.is_set() and self.state == 'playing':
            return self._voice.position()
        return self._pos / self._sr if self._sr else 0.0

    @property
    def duration_sec(self):
        return len(self._audio) / self._sr if (self._audio is not None and self._sr) else 0.0

    def _set_state(self, s):
        self.state = s
        self._cb(s)

    def _run(self, devices):
        if self._audio is None:
            self._set_state("idle")
            return
        voices = []
        apartment = AudioThread()
        try:
            apartment.__enter__()
            for dev in devices:
                voices.append(PLAYBACK_HUB.prepare(self, dev, self._transport_group))
            self._voice = voices[0] if voices else SilentVoice(self, self._transport_group)

            # sync start: wait until all Play All tracks are ready
            sb = self._start_barrier
            if sb is not None:
                try:
                    sb.wait(timeout=5)
                except threading.BrokenBarrierError:
                    return
                finally:
                    self._start_barrier = None

            self._play_gate.set()
            if not voices:
                self._voice.reanchor()
            while not self._stop_evt.is_set():
                self._pause_evt.wait()
                if self._stop_evt.is_set():
                    break
                # if a resume barrier was set, sync with other tracks
                rb = self._resume_barrier
                if rb is not None:
                    try:
                        rb.wait(timeout=5)
                    except threading.BrokenBarrierError:
                        return
                    finally:
                        self._resume_barrier = None
                    if not voices:
                        self._voice.reanchor()
                self._play_gate.set()
                pos = min(round(self._voice.position() * self._sr), len(self._audio))
                if any(not getattr(voice.output.stream, 'active', True) for voice in voices):
                    raise RuntimeError('Audio output stopped or the speaker was disconnected.')
                self._pos = pos
                if pos >= len(self._audio):
                    break
                vol = self._volume
                measured = signal_block(self._audio, pos, CHUNK, self._sr, vol, self.signal_offset_ms)
                rms, bass, self.rumble_meter = self._measure_signal(measured)
                self.audio_meter = (rms, bass, time.monotonic())
                self._stop_evt.wait(0.02)

        except Exception as exc:
            self.error = str(exc)
            if self._start_barrier is not None:
                self._start_barrier.abort()
            print(f"[Playback error]: {exc}", flush=True)
        finally:
            try:
                PLAYBACK_HUB.detach(voices)
            finally:
                apartment.__exit__()
            self._voice = None
            if not self._stop_evt.is_set():
                self._set_state('error' if self.error else 'idle')


class RealtimePlayer(Player):
    def __init__(self, on_state_change):
        super().__init__(on_state_change)
        self.output_name = None

    def _run(self, _devices):
        try:
            with SpeakerCapture(self.output_name, CHUNK) as capture:
                self._sr = capture.sample_rate
                if self._start_barrier is not None:
                    self._start_barrier.wait(timeout=5)
                    self._start_barrier = None
                while not self._stop_evt.is_set():
                    if self._pause_evt.is_set() and self._resume_barrier is not None:
                        barrier = self._resume_barrier
                        try:
                            barrier.wait(timeout=5)
                        finally:
                            self._resume_barrier = None
                    block = capture.read_latest()
                    if self._stop_evt.is_set():
                        break
                    if block is None or not self._pause_evt.is_set():
                        continue
                    measured = block * self.volume
                    volume, bass, self.rumble_meter = self._measure_signal(measured)
                    self.audio_meter = (volume, bass, time.monotonic())
        except threading.BrokenBarrierError:
            pass
        except Exception as error:
            self.error = str(error)
            print(f'[Realtime capture error]: {error}', flush=True)
            if self._start_barrier is not None:
                self._start_barrier.abort()
        finally:
            self.audio_meter = (0.0, 0.0, 0.0)
            self.rumble_meter = (0.0, 0.0)
            if not self._stop_evt.is_set():
                self._set_state('error' if self.error else 'idle')


class TrackRow(tk.Frame):
    def __init__(self, parent, track_num, devices, on_remove, **kw):
        super().__init__(parent, bg=PANEL, **kw)
        self.devices    = devices
        self.filepath   = None
        self._state_events = SimpleQueue()
        self._file_player = Player(self._on_state)
        self._live_player = RealtimePlayer(self._on_state)
        self._player = self._file_player
        self.realtime = tk.BooleanVar(value=False)
        defaults = getattr(self.winfo_toplevel(), 'settings', {})
        self.custom_colors = tk.BooleanVar(value=False)
        self.custom_low = tk.StringVar(value=defaults.get('background', '#000000'))
        self.custom_high = tk.StringVar(value=defaults.get('background_high', '#ffffff'))
        self._tick_id   = None
        self._on_remove    = on_remove
        self._track_num    = track_num
        self._num_var      = tk.StringVar(value=self._label())
        self._master_vol   = 1.0   # set by App when global slider moves
        self._build()
        self._state_poll_id = self.after(30, self._poll_states)

    def _label(self):
        return f"TRACK {self._track_num + 1}"

    def set_track_num(self, n):
        self._track_num = n
        self._num_var.set(self._label())

    def _build(self):
        self.configure(bd=1, relief="flat", padx=10, pady=8)

        # left column: label + remove button
        lbl_frame = tk.Frame(self, bg=PANEL)
        lbl_frame.grid(row=0, column=0, rowspan=4, sticky="nw", padx=(0, 6), pady=(2, 0))

        tk.Label(lbl_frame, textvariable=self._num_var, font=FONT_H,
                 bg=PANEL, fg=ACCENT, width=8, anchor="w").pack(side="top", anchor="w")

        tk.Button(lbl_frame, text="x remove", font=("Courier New", 8),
                  bg=REM_CLR, fg=TEXT, activebackground=STOP_CLR,
                  relief="flat", padx=4, pady=1,
                  command=self._remove).pack(side="top", anchor="w", pady=(3, 0))

        # file
        self.lbl_file = tk.Label(self, text="- no file -", font=FONT_S,
                                  bg=PANEL, fg=SUBTEXT, width=30, anchor="w")
        self.lbl_file.grid(row=0, column=1, sticky="w", padx=(0, 4))

        self.btn_browse = tk.Button(self, text="Browse", font=FONT_S,
                  bg=BORDER, fg=TEXT, activebackground=ACCENT,
                  relief="flat", padx=5, pady=1,
                  command=self._browse)
        self.btn_browse.grid(row=0, column=2, padx=(0, 10))

        # speakers
        tk.Label(self, text="Spk 1:", font=FONT_S,
                 bg=PANEL, fg=SUBTEXT).grid(row=0, column=3, sticky="e")
        dev_names = [device_label(*d) for d in self.devices] or ["(no output devices)"]
        self.var_dev1 = tk.StringVar(value=dev_names[0] if self.devices else ANALYSIS_ONLY)
        self.cb_dev1  = ttk.Combobox(self, textvariable=self.var_dev1,
                                      values=[ANALYSIS_ONLY] + dev_names, state="readonly",
                                      width=28, font=FONT_S)
        self.cb_dev1.grid(row=0, column=4, padx=(3, 10))
        self.cb_dev1.bind('<<ComboboxSelected>>', self._output_changed)

        destinations = tk.Frame(self, bg=PANEL)
        destinations.grid(row=0, column=5, columnspan=2, sticky='e')
        tk.Label(destinations, text='For:', font=FONT_S, bg=PANEL, fg=SUBTEXT).grid(row=0, column=0, sticky='e')
        self.purpose_selector = PurposeChecklist(destinations, self._notify_routing_change)
        self.purpose_selector.grid(row=0, column=1, padx=(3, 0))
        tk.Label(destinations, text='At:', font=FONT_S, bg=PANEL, fg=SUBTEXT).grid(row=1, column=0, sticky='e', pady=(5, 0))
        self.device_selector = DeviceChecklist(destinations, self._notify_routing_change)
        self.device_selector.grid(row=1, column=1, padx=(3, 0), pady=(5, 0))

        # transport + offset
        ctrl = tk.Frame(self, bg=PANEL)
        ctrl.grid(row=1, column=1, columnspan=6, sticky="w", pady=(6, 2))

        def mkbtn(text, color, cmd):
            return tk.Button(ctrl, text=text, font=FONT_B,
                             bg=color, fg="#000", activebackground=color,
                             relief="flat", padx=8, pady=2, command=cmd)

        self.btn_play  = mkbtn("Play",    PLAY_CLR,  self.play)
        self.btn_pause = mkbtn("Pause",   PAUSE_CLR, self.pause)
        self.btn_stop  = mkbtn("Stop",    STOP_CLR,  self.stop)
        btn_back = self.btn_back = mkbtn("-10s", SEEK_CLR, lambda: self.seek(-10))
        btn_fwd = self.btn_fwd = mkbtn("+10s", SEEK_CLR, lambda: self.seek(+10))

        self.btn_play .pack(side="left", padx=(0, 4))
        self.btn_pause.pack(side="left", padx=(0, 4))
        self.btn_stop .pack(side="left", padx=(0, 12))
        btn_back      .pack(side="left", padx=(0, 2))
        btn_fwd       .pack(side="left", padx=(0, 18))

        offset_controls = tk.Frame(ctrl, bg=PANEL)
        offset_controls.pack(side='left')
        tk.Label(offset_controls, text="Offset (ms):", font=FONT_S,
                 bg=PANEL, fg=SUBTEXT).grid(row=0, column=0)
        self.var_offset = tk.StringVar(value="0")
        vcmd = (self.register(self._validate_offset), "%P")
        self.offset_entry = tk.Entry(offset_controls, textvariable=self.var_offset,
                 validate="key", validatecommand=vcmd,
                 width=7, font=FONT_S,
                 bg=BORDER, fg=TEXT, insertbackground=TEXT,
                 relief="flat", justify="center")
        self.offset_entry.grid(row=0, column=1, padx=(3, 4))
        self.offset_hint = tk.Label(offset_controls, text="(neg = silence pad)", font=FONT_S, bg=PANEL, fg=SUBTEXT)
        self.offset_hint.grid(row=0, column=2)
        self.realtime_toggle = tk.Checkbutton(offset_controls, text='Realtime · capture Spk 1', variable=self.realtime,
            command=self._toggle_realtime, bg=PANEL, fg=TEXT, selectcolor=BORDER,
            activebackground=PANEL, activeforeground=TEXT, font=FONT_S)
        self.realtime_toggle.grid(row=1, column=0, columnspan=3, sticky='w', pady=(4, 0))

        # volume row
        vol_row = tk.Frame(self, bg=PANEL)
        vol_row.grid(row=2, column=1, columnspan=6, sticky="w", pady=(2, 0))

        self.volume_label = tk.Label(vol_row, text="Vol:", font=FONT_S, bg=PANEL, fg=SUBTEXT)
        self.volume_label.pack(side="left")
        self._vol_var = tk.IntVar(value=100)
        self._vol_slider = tk.Scale(
            vol_row, from_=0, to=100, orient="horizontal",
            variable=self._vol_var, length=160,
            bg=PANEL, fg=TEXT, troughcolor=BORDER,
            highlightthickness=0, relief="flat",
            showvalue=False, sliderlength=12,
            command=self._on_vol_change)
        self._vol_slider.pack(side="left", padx=(4, 4))
        self._vol_pct_var = tk.StringVar(value="100%")
        tk.Label(vol_row, textvariable=self._vol_pct_var, font=FONT_S,
                 bg=PANEL, fg=TEXT, width=5, anchor="w").pack(side="left")
        tk.Checkbutton(vol_row, text='Custom colors', variable=self.custom_colors, command=self._palette_changed,
            bg=PANEL, fg=TEXT, selectcolor=BORDER, activebackground=PANEL, activeforeground=TEXT, font=FONT_S).pack(side='left', padx=(20, 8))
        self.palette_buttons = []
        for label, variable in [('0%', self.custom_low), ('100%', self.custom_high)]:
            button = tk.Button(vol_row, text=label, font=FONT_S, relief='flat', width=6,
                command=lambda var=variable, label=label: ColorPicker(self.winfo_toplevel(), var.get(), f'{self._label()} · {label} color', var.set))
            button.pack(side='left', padx=(0, 5))
            self.palette_buttons.append(button)
            variable.trace_add('write', lambda *_args: self._palette_changed())
        self._palette_changed(notify=False)

        self.signal_variables = {}
        signals_row = tk.Frame(self, bg=PANEL)
        signals_row.grid(row=3, column=1, columnspan=6, sticky='w', pady=(5, 2))
        for key, label, default in [('color', 'Color', 'Volume'), ('vibration', 'Phone', 'Bass'), ('rumble', 'Rumble', 'Bass')]:
            tk.Label(signals_row, text=label + ':', font=FONT_S, bg=PANEL, fg=SUBTEXT).pack(side='left', padx=(0 if key == 'color' else 14, 5))
            variable = tk.StringVar(value=default)
            self.signal_variables[key] = variable
            selector = ttk.Combobox(signals_row, textvariable=variable, values=['Volume', 'Bass', 'Beat'], state='readonly', width=8, font=FONT_S)
            selector.pack(side='left')
            variable.trace_add('write', lambda *_: self._notify_routing_change())

        # status
        self.var_status = tk.StringVar(value="idle")
        self.var_time   = tk.StringVar(value="0:00 / 0:00")

        srow = tk.Frame(self, bg=PANEL)
        srow.grid(row=4, column=1, columnspan=6, sticky="w")
        tk.Label(srow, textvariable=self.var_status, font=FONT_S,
                 bg=PANEL, fg=SUBTEXT, width=28, anchor="w").pack(side="left")
        self.error_button = tk.Button(srow, text='Details…', command=self.show_error,
            bg=BORDER, fg=TEXT, activebackground=ACCENT, relief='flat', font=FONT_S, padx=7)
        self.time_label = tk.Label(srow, textvariable=self.var_time, font=FONT_S, bg=PANEL, fg=ACCENT, anchor='w')
        self.time_label.pack(side='left')

        self._refresh_btn_states()
        self._setup_dnd()

    def _setup_dnd(self):
        """Register this frame (and all its children) as a DnD drop target."""
        if not _DND_OK:
            return

        # The overlay canvas — sits on top, hidden until a file is dragged over
        self._overlay = tk.Canvas(self, bg=PANEL, highlightthickness=0,
                                   cursor="hand2")
        self._overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._overlay_visible = False
        self._overlay.place_forget()   # hidden initially

        # Register drop on the main frame and overlay
        for widget in (self, self._overlay):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<DropEnter>>", self._on_drag_enter)
            widget.dnd_bind("<<DropLeave>>", self._on_drag_leave)
            widget.dnd_bind("<<Drop>>",      self._on_drop)

        # Also register children so entering sub-widgets doesn't flicker
        self._register_children_dnd(self)

    def _register_children_dnd(self, parent):
        for child in parent.winfo_children():
            if child is getattr(self, "_overlay", None):
                continue
            try:
                child.drop_target_register(DND_FILES)
                child.dnd_bind("<<DropEnter>>", self._on_drag_enter)
                child.dnd_bind("<<DropLeave>>", self._on_drag_leave)
                child.dnd_bind("<<Drop>>",      self._on_drop)
            except Exception:
                pass
            self._register_children_dnd(child)

    def _on_drag_enter(self, event):
        if self.realtime.get():
            return 'refuse_drop'
        self._show_overlay()

    def _on_drag_leave(self, event):
        # Only hide if the pointer truly left this row
        self.after(50, self._check_hide_overlay)

    def _check_hide_overlay(self):
        try:
            x = self.winfo_pointerx() - self.winfo_rootx()
            y = self.winfo_pointery() - self.winfo_rooty()
            w = self.winfo_width()
            h = self.winfo_height()
            if not (0 <= x < w and 0 <= y < h):
                self._hide_overlay()
        except Exception:
            self._hide_overlay()

    def _show_overlay(self):
        if self._overlay_visible:
            return
        self._overlay_visible = True
        ov = self._overlay
        ov.place(relx=0, rely=0, relwidth=1, relheight=1)
        # Canvas.lift raises canvas items; this raises the overlay widget itself.
        ov.tk.call('raise', str(ov))
        ov.delete("all")

        w = self.winfo_width()  or 600
        h = self.winfo_height() or 80

        # dark translucent fill via stipple
        ov.create_rectangle(0, 0, w, h,
                             fill="#000000", stipple="gray50", outline="")
        # coloured border
        ov.create_rectangle(2, 2, w-2, h-2,
                             outline=ACCENT, width=2, fill="")
        # big + sign
        cx, cy = w // 2, h // 2
        ov.create_text(cx, cy, text="+", fill=ACCENT,
                       font=("Courier New", 36, "bold"), anchor="center")

    def _hide_overlay(self):
        if not getattr(self, '_overlay_visible', False):
            return
        self._overlay_visible = False
        self._overlay.place_forget()

    def _parse_drop_path(self, data):
        """
        tkinterdnd2 delivers drop data differently across platforms:
          - Single path, no spaces:   C:/Music/song.wav
          - Single path WITH spaces:  {C:/My Music/song.wav}
          - Multiple paths:           {C:/a/b.wav} {C:/c/d.wav}
        We always take the first file.
        """
        data = data.strip()
        paths = []
        i = 0
        while i < len(data):
            if data[i] == "{":
                end = data.find("}", i)
                if end != -1:
                    paths.append(data[i+1:end])
                    i = end + 1
                else:
                    paths.append(data[i+1:])
                    break
            elif data[i] == " ":
                i += 1
            else:
                # unquoted token — read to next space or brace
                end = i
                while end < len(data) and data[end] not in (" ", "{"):
                    end += 1
                token = data[i:end].strip()
                if token:
                    paths.append(token)
                i = end
        return paths[0] if paths else data

    def _on_drop(self, event):
        self._hide_overlay()
        if self.realtime.get():
            return 'refuse_drop'
        path = self._parse_drop_path(event.data)
        ext = path.rsplit(".", 1)[-1].lower()
        allowed = {"wav", "flac", "ogg", "aiff", "aif", "mp3"}
        if ext not in allowed:
            messagebox.showwarning("Unsupported file",
                f"'{path}' is not a supported audio format.")
            return
        self.filepath = path
        self.lbl_file.configure(text=path.split("/")[-1][:42], fg=TEXT)
        self.var_status.set("ready")
        self._player.stop()
        try:
            self._player.load(path, self._get_offset())
        except RuntimeError as e:
            messagebox.showerror("MP3 support unavailable", str(e))
        self._notify_timeline()

    def _validate_offset(self, value):
        if value in ("", "-"):
            return True
        try:
            int(value); return True
        except ValueError:
            return False

    def _browse(self):
        if self.realtime.get():
            return
        path = filedialog.askopenfilename(
            title=f"Select audio for {self._label()}",
            filetypes=[("Audio files", "*.wav *.flac *.ogg *.aiff *.aif *.mp3"),
                       ("All files", "*.*")])
        if path:
            self.filepath = path
            self.lbl_file.configure(text=path.split("/")[-1][:42], fg=TEXT)
            self.var_status.set("ready")
            self._player.stop()
            try:
                self._player.load(path, self._get_offset())
            except RuntimeError as e:
                messagebox.showerror("MP3 support unavailable", str(e))
            self._notify_timeline()

    def _get_offset(self):
        """Return offset in seconds (input is milliseconds)."""
        try:
            return float(self.var_offset.get()) / 1000.0
        except ValueError:
            return 0.0

    def _on_vol_change(self, _=None):
        """Called when the per-track slider moves. Applies track * master."""
        pct = self._vol_var.get()
        self._vol_pct_var.set(f"{pct}%")
        self._apply_volume()

    def _apply_volume(self):
        """Effective volume = track% * master (both 0-1)."""
        track_vol  = self._vol_var.get() / 100.0
        self._player.volume = track_vol * self._master_vol

    def set_master_vol(self, master_fraction):
        """Called by App when the global slider changes."""
        self._master_vol = master_fraction
        self._apply_volume()

    def _dev_index(self, name):
        for idx, n in self.devices:
            if device_label(idx, n) == name:
                return idx
        return None

    def _get_devices(self):
        dev1 = self._dev_index(self.var_dev1.get())
        return [dev1] if dev1 is not None else []

    @property
    def purposes(self):
        return self.purpose_selector.selected()

    @property
    def targets(self):
        return self.device_selector.selected()

    @property
    def signals(self):
        return {key: variable.get().lower() for key, variable in self.signal_variables.items()}

    @property
    def colors(self):
        return {'enabled': self.custom_colors.get(), 'low': self.custom_low.get(), 'high': self.custom_high.get()}

    def _palette_changed(self, notify=True):
        for button, variable in zip(self.palette_buttons, [self.custom_low, self.custom_high]):
            color = variable.get()
            channels = rgb(color)
            button.configure(bg=color, fg='#000000' if sum(channels) > 382 else '#ffffff', state='normal' if self.custom_colors.get() else 'disabled')
        if notify:
            self._notify_routing_change()

    def _notify_routing_change(self):
        callback = getattr(self.winfo_toplevel(), 'routing_changed', None)
        if callback:
            callback()

    def prepare_play(self, start_sec=0):
        self._player.stop()
        if self.realtime.get():
            index = self._dev_index(self.var_dev1.get())
            if index is None:
                raise RuntimeError('Select a physical speaker in Spk 1 for Realtime.')
            self._live_player.output_name = sd.query_devices(index)['name']
        else:
            if not self.filepath:
                raise RuntimeError(f'{self._label()}: select an audio file first.')
            self._file_player.load(self.filepath, self._get_offset())
            self._file_player.seek_to_frame(round(min(start_sec, self._file_player.duration_sec) * self._file_player._sr))
            if not self._get_devices() and self.var_dev1.get() != ANALYSIS_ONLY:
                raise RuntimeError('No valid output device selected.')

    def play(self, start_barrier=None, start_sec=None):
        if start_sec is None:
            start_sec = self._player.position_sec
            if start_sec >= self._player.duration_sec:
                start_sec = 0
        try:
            self.prepare_play(start_sec)
            self._player.play(self._get_devices(), start_barrier=start_barrier)
            self._notify_timeline()
        except Exception as error:
            if start_barrier is not None:
                start_barrier.abort()
            messagebox.showerror('Audio source', str(error))

    def _toggle_realtime(self):
        was_playing = self._player.state == 'playing'
        self._player.stop()
        live = self.realtime.get()
        self._player = self._live_player if live else self._file_player
        self._apply_volume()
        self.btn_browse.configure(state='disabled' if live else 'normal')
        self.volume_label.configure(text='Gain:' if live else 'Vol:')
        self.offset_entry.configure(state='disabled' if live else 'normal')
        self.offset_hint.configure(text='(file offset inactive)' if live else '(neg = silence pad)')
        self.btn_back.configure(state='disabled' if live else 'normal')
        self.btn_fwd.configure(state='disabled' if live else 'normal')
        self._hide_overlay()
        self._update_source_label()
        self._refresh_btn_states()
        self._notify_routing_change()
        self._notify_timeline()
        if was_playing:
            self.play()

    def _update_source_label(self):
        if self.realtime.get():
            self.lbl_file.configure(text='LIVE · ' + self.var_dev1.get()[:32], fg=PLAY_CLR)
        else:
            name = self.filepath.replace('\\', '/').split('/')[-1] if self.filepath else '- no file -'
            self.lbl_file.configure(text=name[:42], fg=TEXT if self.filepath else SUBTEXT)

    def _output_changed(self, _event=None):
        if self.realtime.get():
            running = self._player.state == 'playing'
            self._player.stop()
            self._update_source_label()
            self._refresh_btn_states()
            if running:
                self.play()
        self._notify_routing_change()

    def _notify_timeline(self):
        callback = getattr(self.winfo_toplevel(), '_refresh_timeline', None)
        if callback:
            callback()

    def pause(self, barrier=None):
        """Toggle pause/resume for this track. barrier is used by Pause All."""
        if self._player.state == "playing":
            self._player.pause()
        elif self._player.state == "paused":
            self._player.resume(barrier=barrier)

    def stop(self):
        self._player.stop()

    def seek(self, delta):
        if not self.realtime.get():
            self._player.seek(delta)
            self._notify_timeline()

    def _remove(self):
        self._player.stop()
        self._stop_tick()
        self._on_remove(self)

    def _on_state(self, state):
        self._state_events.put(state)

    def _poll_states(self):
        changed = False
        try:
            while True:
                self._state_events.get_nowait()
                changed = True
        except Empty:
            pass
        if changed:
            self._apply_state(self._player.state)
        self._state_poll_id = self.after(30, self._poll_states)

    def _apply_state(self, state):
        icons = {"playing": "playing", "paused": "paused", "idle": "idle"}
        self.var_status.set('Audio error · see Details' if state == 'error' else icons.get(state, state))
        if state == 'error':
            self.error_button.pack(side='left', before=self.time_label, padx=(0, 10))
        else:
            self.error_button.pack_forget()
        self._refresh_btn_states()
        if state == "playing":
            self._start_tick()
        else:
            self._stop_tick()
            if state == "idle":
                self.var_time.set('LIVE' if self.realtime.get() else f'{fmt_time(self._player.position_sec)} / {fmt_time(self._player.duration_sec)}')

    def show_error(self):
        if not self._player.error:
            return None
        existing = getattr(self, '_error_dialog', None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return existing
        dialog = self._error_dialog = tk.Toplevel(self)
        dialog.title(f'{self._label()} · Audio error details')
        dialog.configure(bg=BG)
        dialog.geometry('720x330')
        dialog.minsize(540, 250)
        dialog.transient(self.winfo_toplevel())
        tk.Label(dialog, text='AUDIO ERROR DETAILS', bg=BG, fg=STOP_CLR, font=FONT_H).pack(anchor='w', padx=18, pady=(16, 12))
        frame = tk.Frame(dialog, bg=BG)
        frame.pack(fill='both', expand=True, padx=18)
        text = tk.Text(frame, wrap='word', bg=PANEL, fg=TEXT, font=FONT_B, padx=12, pady=12, relief='flat')
        scroll = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        text.pack(fill='both', expand=True)
        context = f'{self._player.error}\n\nSpeaker: {self.var_dev1.get()}'
        if self._player._sr:
            context += f'\nSource sample rate: {self._player._sr} Hz'
        if self._player._audio is not None:
            context += f'\nSource channels: {self._player._audio.shape[1]}'
        text.insert('1.0', context)
        text.configure(state='disabled')
        actions = tk.Frame(dialog, bg=BG)
        actions.pack(fill='x', padx=18, pady=14)
        def copy_details():
            dialog.clipboard_clear()
            dialog.clipboard_append(context)
        tk.Button(actions, text='Copy details', command=copy_details, bg=BORDER, fg=TEXT, relief='flat', padx=12, pady=5).pack(side='left')
        tk.Button(actions, text='Close', command=dialog.destroy, bg=ACCENT, fg=TEXT, relief='flat', padx=16, pady=5).pack(side='right')
        return dialog

    def _refresh_btn_states(self):
        s = self._player.state
        no_live_source = self.realtime.get() and self._dev_index(self.var_dev1.get()) is None
        self.btn_play.configure(state="disabled" if s == "playing" or no_live_source else "normal")
        self.btn_pause.configure(
            text="Resume" if s == "paused" else "Pause",
            state="normal" if s in ("playing", "paused") else "disabled")
        self.btn_stop.configure(state="disabled" if s == "idle" else "normal")

    def _start_tick(self):
        self._stop_tick(); self._tick()

    def _stop_tick(self):
        if self._tick_id:
            self.after_cancel(self._tick_id)
            self._tick_id = None

    def _tick(self):
        p = self._player
        if p.state in ("playing", "paused"):
            self.var_time.set('LIVE · not seekable' if self.realtime.get() else f'{fmt_time(p.position_sec)} / {fmt_time(p.duration_sec)}')
            self._tick_id = self.after(250, self._tick)

    def refresh_devices(self, devices):
        self.devices = devices
        names = [device_label(*d) for d in devices] or ["(no output devices)"]
        self.cb_dev1.configure(values=[ANALYSIS_ONLY] + names)

    def destroy(self):
        self._stop_tick()
        if getattr(self, '_state_poll_id', None):
            self.after_cancel(self._state_poll_id)
            self._state_poll_id = None
        self._file_player.stop()
        self._live_player.stop()
        super().destroy()


class ScrollableTrackList(tk.Frame):
    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG, **kw)

        self._canvas    = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self._scrollbar = ttk.Scrollbar(self, orient="vertical",
                                        command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._scrollbar.set)

        self._scrollbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._inner  = tk.Frame(self._canvas, bg=BG)
        self._window = self._canvas.create_window((0, 0), window=self._inner,
                                                   anchor="nw")

        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        # cross-platform scroll
        self._canvas.bind_all("<MouseWheel>", self._on_scroll)
        self._canvas.bind_all("<Button-4>",   self._on_scroll)
        self._canvas.bind_all("<Button-5>",   self._on_scroll)

    def _on_inner_configure(self, _=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self._canvas.itemconfig(self._window, width=event.width)

    def _on_scroll(self, event):
        if event.num == 4:
            self._canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self._canvas.yview_scroll(1, "units")
        else:
            self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def scroll_to_bottom(self):
        self._canvas.yview_moveto(1.0)

    @property
    def inner(self):
        return self._inner


class App(TkinterDnD.Tk if _DND_OK else tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AudioRouter - Dynamic Multi-Track Player")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.geometry("1300x520")
        self._style_ttk()
        self.devices = get_output_devices()
        self.tracks  = []
        self._build_ui()
        routes = getattr(self, 'settings', {}).get('track_routes')
        for _ in range(len(routes) if isinstance(routes, list) else 2):
            self._add_track()
        self._timeline_timer = self.after(100, self._tick_timeline)

    def _style_ttk(self):
        s = ttk.Style(self)
        s.theme_use("default")
        s.configure("TCombobox",
                    fieldbackground=BORDER, background=BORDER,
                    foreground=TEXT, selectbackground=ACCENT,
                    selectforeground=TEXT, arrowcolor=ACCENT)
        s.map("TCombobox",
              fieldbackground=[("readonly", BORDER)],
              foreground=[("readonly", TEXT)])
        s.configure("Vertical.TScrollbar",
                    background=BORDER, troughcolor=BG,
                    arrowcolor=SUBTEXT, relief="flat")

    def _build_ui(self):
        hdr = tk.Frame(self, bg=BG, pady=12, padx=18)
        hdr.pack(fill="x")
        tk.Label(hdr, text="AUDIO ROUTER", font=("Courier New", 15, "bold"),
                 bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(hdr, text="dynamic tracks  |  per-speaker routing  |  seek  |  offset  |  synced resume",
                 font=FONT_S, bg=BG, fg=SUBTEXT).pack(side="left", padx=10)
        tk.Button(hdr, text="Refresh Devices", font=FONT_S,
                  bg=BORDER, fg=TEXT, activebackground=ACCENT,
                  relief="flat", padx=8, pady=3,
                  command=self._refresh_devices).pack(side="right")

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=18)

        self._scroll = ScrollableTrackList(self)
        self._scroll.pack(fill="both", expand=True, padx=14, pady=10)

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", padx=18)

        foot = tk.Frame(self, bg=BG, pady=8, padx=18)
        foot.pack(fill="x")

        tk.Button(foot, text="+ Add Track", font=FONT_B,
                  bg=ADD_CLR, fg="#000", activebackground=ADD_CLR,
                  relief="flat", padx=12, pady=4,
                  command=self._add_track).pack(side="left")

        tk.Label(foot, text="Offset (ms): positive = skip  |  negative = silence pad",
                 font=FONT_S, bg=BG, fg=SUBTEXT).pack(side="left", padx=14)

        # global master volume
        tk.Label(foot, text="Master vol:", font=FONT_S,
                 bg=BG, fg=SUBTEXT).pack(side="left", padx=(18, 2))
        self._master_vol_var = tk.IntVar(value=100)
        tk.Scale(foot, from_=0, to=100, orient="horizontal",
                 variable=self._master_vol_var, length=140,
                 bg=BG, fg=TEXT, troughcolor=BORDER,
                 highlightthickness=0, relief="flat",
                 showvalue=False, sliderlength=12,
                 command=self._on_master_vol).pack(side="left")
        self._master_pct_var = tk.StringVar(value="100%")
        tk.Label(foot, textvariable=self._master_pct_var, font=FONT_S,
                 bg=BG, fg=TEXT, width=5).pack(side="left", padx=(3, 0))

        for text, color, cmd in [
            ("Stop All",  STOP_CLR, self._stop_all),
            ("Play All",  PLAY_CLR, self._play_all),
        ]:
            tk.Button(foot, text=text, font=FONT_B,
                      bg=color, fg="#000", activebackground=color,
                      relief="flat", padx=10, pady=4,
                      command=cmd).pack(side="right", padx=(0, 6))

        self._pause_all_var = tk.StringVar(value="Pause All")
        self._btn_pause_all = tk.Button(foot, textvariable=self._pause_all_var,
                      font=FONT_B, bg=PAUSE_CLR, fg="#000",
                      activebackground=PAUSE_CLR, relief="flat",
                      padx=10, pady=4, command=self._pause_all)
        self._btn_pause_all.pack(side="right", padx=(0, 6))
        timeline = tk.Frame(self, bg=PANEL, padx=18, pady=10)
        timeline.pack(side='bottom', fill='x')
        self.timeline_var = tk.DoubleVar(value=0)
        self.timeline_text = tk.StringVar(value='0:00 / 0:00')
        self._timeline_dragging = False
        self._timeline_resume = []
        top = tk.Frame(timeline, bg=PANEL)
        top.pack(fill='x')
        tk.Label(top, text='ALL FILE TRACKS', font=FONT_H, bg=PANEL, fg=ACCENT).pack(side='left')
        self.audio_health = tk.StringVar(value='Outputs 0 · Dropouts 0')
        tk.Label(top, textvariable=self.audio_health, font=FONT_S, bg=PANEL, fg=SUBTEXT).pack(side='left', padx=24)
        tk.Label(top, textvariable=self.timeline_text, font=FONT_B, bg=PANEL, fg=TEXT).pack(side='right')
        self.timeline_bar = tk.Scale(timeline, from_=0, to=1, resolution=0.01, orient='horizontal',
            variable=self.timeline_var, command=self._preview_timeline, showvalue=False,
            bg=PANEL, fg=TEXT, troughcolor=BORDER, highlightthickness=0, sliderlength=14, state='disabled')
        self.timeline_bar.pack(fill='x')
        self.timeline_bar.bind('<ButtonPress-1>', self._begin_timeline_seek)
        self.timeline_bar.bind('<ButtonRelease-1>', self._end_timeline_seek)
        self.timeline_bar.bind('<KeyRelease>', self._keyboard_timeline_seek)
        tk.Label(timeline, text='Longest file sets the duration · Realtime tracks stay live · Live audio cannot anticipate future samples',
            font=FONT_S, bg=PANEL, fg=SUBTEXT).pack(anchor='w')

    def _file_rows(self):
        return [row for row in self.tracks if not row.realtime.get() and row._file_player._audio is not None]

    def _refresh_timeline(self):
        if not hasattr(self, 'timeline_bar') or self._timeline_dragging:
            return
        outputs, dropouts = PLAYBACK_HUB.diagnostics()
        self.audio_health.set(f'Outputs {outputs} · Dropouts {dropouts}')
        rows = self._file_rows()
        total = timeline_duration([row._file_player for row in rows])
        self.timeline_bar.configure(to=total or 1, state='normal' if total > 0 else 'disabled')
        moving = [row for row in rows if row._player.state == 'playing']
        position = max((row._player.position_sec for row in (moving or rows)), default=0)
        self.timeline_var.set(min(position, total))
        self.timeline_text.set(f'{fmt_time(position)} / {fmt_time(total)}')

    def _tick_timeline(self):
        self._refresh_timeline()
        self._timeline_timer = self.after(100, self._tick_timeline)

    def _preview_timeline(self, _value=None):
        if self._timeline_dragging:
            total = timeline_duration([row._file_player for row in self._file_rows()])
            self.timeline_text.set(f'{fmt_time(self.timeline_var.get())} / {fmt_time(total)}')

    def _begin_timeline_seek(self, _event=None):
        self._timeline_dragging = True
        self._timeline_resume = [row for row in self._file_rows() if row._player.state == 'playing']
        for row in self._timeline_resume:
            row._player.pause()

    def _end_timeline_seek(self, _event=None):
        position = self.timeline_var.get()
        self._timeline_dragging = False
        self.seek_all(position, self._timeline_resume)
        self._timeline_resume = []

    def _keyboard_timeline_seek(self, event):
        if event.keysym in ('Left', 'Right', 'Home', 'End', 'Prior', 'Next', 'Up', 'Down'):
            self.seek_all(self.timeline_var.get())

    def seek_all(self, seconds, resume_rows=None):
        rows = self._file_rows()
        total = timeline_duration([row._file_player for row in rows])
        seconds = max(0, min(seconds, total))
        if resume_rows is None:
            resume_rows = [row for row in rows if row._player.state == 'playing']
            for row in resume_rows:
                row._player.pause()
        ended = [row for row in rows if row._player.state == 'idle' and row._player.duration_sec > 0 and row._player.position_sec >= row._player.duration_sec]
        seek_players([row._file_player for row in rows], seconds)
        restart = [row for row in ended if resume_rows and seconds < row._player.duration_sec]
        participants = list(resume_rows) + restart
        barrier = threading.Barrier(len(participants)) if participants else None
        for row in participants:
            if row in restart:
                row._player.play(row._get_devices(), start_barrier=barrier)
            else:
                row._player.resume(barrier)
        self.timeline_var.set(seconds)
        callback = getattr(self, 'routing_changed', None)
        if callback:
            callback()
        self._refresh_timeline()

    def _on_master_vol(self, _=None):
        pct = self._master_vol_var.get()
        self._master_pct_var.set(f"{pct}%")
        frac = pct / 100.0
        for t in self.tracks:
            t.set_master_vol(frac)

    def _add_track(self):
        parent = self._scroll.inner
        idx    = len(self.tracks)

        if self.tracks:
            tk.Frame(parent, bg=BORDER, height=1).pack(fill="x")

        row = TrackRow(parent, idx, self.devices, on_remove=self._remove_track)
        row.pack(fill="x", pady=4)
        row.set_master_vol(self._master_vol_var.get() / 100.0)
        self.tracks.append(row)
        self.after(50, self._scroll.scroll_to_bottom)
        self._refresh_timeline()

    def _remove_track(self, row):
        if row not in self.tracks:
            return

        siblings = row.master.pack_slaves()
        idx_in_master = siblings.index(row)
        # remove the separator immediately before this row
        if idx_in_master > 0:
            prev = siblings[idx_in_master - 1]
            if isinstance(prev, tk.Frame) and str(prev.cget("height")) == "1":
                prev.destroy()

        self.tracks.remove(row)
        row.destroy()

        # renumber
        for i, t in enumerate(self.tracks):
            t.set_track_num(i)
        self._refresh_timeline()

    def _play_all(self):
        ready = [t for t in self.tracks if t.filepath or t.realtime.get()]
        if not ready:
            return
        # Load all tracks first so positions and sample rates are known
        start = self.timeline_var.get()
        total = timeline_duration([row._file_player for row in self._file_rows()])
        if total and start >= total:
            start = 0
        try:
            for row in ready:
                row.prepare_play(start)
        except Exception as error:
            messagebox.showerror('Audio source', str(error))
            return
        ready = [row for row in ready if row.realtime.get() or row._player.position_sec < row._player.duration_sec]
        if not ready:
            return
        # Snap every track to the furthest-behind start position (max frame
        # among all tracks when expressed in the same time, i.e. frame 0 for
        # all since load() already applied the offset). A single barrier then
        # ensures the first audio chunk is written by every track simultaneously.
        start_barrier = threading.Barrier(len(ready))
        for t in ready:
            t._player.play(t._get_devices(), start_barrier=start_barrier)

    def _pause_all(self):
        """
        If any track is playing  -> pause all playing tracks.
        If all active tracks are paused -> resume all with a shared barrier
        so they restart in lockstep.
        """
        playing = [t for t in self.tracks if t._player.state == "playing"]
        paused  = [t for t in self.tracks if t._player.state == "paused"]

        if playing:
            for t in playing:
                t._player.pause()
            self._pause_all_var.set("Resume All")
        elif paused:
            # Find the track that is furthest behind (smallest frame position)
            # and snap every track to that position so they all start from
            # the same point — then release them simultaneously via a barrier.
            file_players = [row._player for row in paused if not row.realtime.get()]
            if file_players:
                common_time = min(p.position_sec for p in file_players)
                seek_players(file_players, common_time)
            barrier = threading.Barrier(len(paused))
            for t in paused:
                t.pause(barrier=barrier)  # TrackRow.pause toggles -> calls resume()
            self._pause_all_var.set("Pause All")

    def _stop_all(self):
        for t in self.tracks:
            t.stop()
        self._refresh_timeline()

    def destroy(self):
        if getattr(self, '_timeline_timer', None):
            self.after_cancel(self._timeline_timer)
            self._timeline_timer = None
        super().destroy()

    def _refresh_devices(self):
        self.devices = get_output_devices()
        for t in self.tracks:
            t.refresh_devices(self.devices)
        messagebox.showinfo("Devices refreshed",
                            f"Found {len(self.devices)} output device(s).")


if __name__ == "__main__":
    app = App()
    app.mainloop()
