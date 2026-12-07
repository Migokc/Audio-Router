"""Shared room settings; importing this module creates no UI."""
import json
import math
import os
import re
import time
from pathlib import Path
from audio_features import remap_color
from color_tools import rgb
from controller_support import DEFAULT_CONTROLLER, validate_config
from strip_settings import DEFAULT_STRIP, validate_strip
from signal_controls import validate_signals
from app_runtime import DATA_DIR
PURPOSES = ('color', 'vibration', 'rumble')
STATE_FILE = DATA_DIR / 'website-state.json'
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


def save_state(text, background, reactive=None, background_high='#ffffff', controller=None, track_routes=None, track_sources=None, track_targets=None, track_colors=None, led_strip=None, track_signals=None, state_path=None):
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
    atomic_json(STATE_FILE if state_path is None else state_path, state)
    return state

