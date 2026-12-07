"""Audio playback/capture independent of the manager's UI toolkit."""
import threading
import os
import time
import numpy as np
from audio_backend import sd
import soundfile as sf
from audio_engine import PLAYBACK_HUB, SilentVoice, AudioThread
from audio_features import measure_features, signal_block, BeatDetector
from speaker_capture import SpeakerCapture
try:
    from pydub import AudioSegment
    _PYDUB_OK = True
except ImportError:
    _PYDUB_OK = False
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
        self.bass_range = (40, 180)
        self.beat_settings = {'threshold': 0.015, 'interval_ms': 90, 'decay_ms': 90}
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
        revision = (self._seek_revision, self.signal_offset_ms, self.bass_range, tuple(sorted(self.beat_settings.items())))
        if self._beat_revision != revision:
            self._beat_detector.reset()
            self._beat_revision = revision
        self._beat_detector.threshold = self.beat_settings['threshold']
        self._beat_detector.interval = self.beat_settings['interval_ms'] / 1000
        self._beat_detector.decay = self.beat_settings['decay_ms'] / 1000
        values = measure_features(block, self._sr, self._beat_detector, self.bass_range)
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


