"""Color interpolation shared by the desktop preview and controller LEDs."""
import math
import re


def rgb(hex_color):
    if not isinstance(hex_color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', hex_color):
        raise ValueError('Use a six-digit color such as #ff5500.')
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def mix_color(low, high, level):
    level = max(0.0, min(1.0, level))
    values = [math.floor(a + (b - a) * level + 0.5) for a, b in zip(rgb(low), rgb(high))]
    return '#' + ''.join(f'{value:02x}' for value in values)
