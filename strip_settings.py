"""Independent color response range for phone-relayed LED strips."""
import math
from audio_features import remap_color

DEFAULT_STRIP = {'color_min': 0.0, 'color_max': 1.0}


def validate_strip(config):
    if not isinstance(config, dict) or any(type(config.get(key)) not in (int, float) or not math.isfinite(config[key]) for key in DEFAULT_STRIP):
        raise ValueError('Invalid LED strip color range.')
    remap_color(0, config['color_min'], config['color_max'])
    return {key: config[key] for key in DEFAULT_STRIP}
