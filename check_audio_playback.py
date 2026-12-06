"""Manual hardware check (silent): python check_audio_playback.py --device 74.

Exercises the real output callback with six file voices at different rates.
Reports native underflows, callback time, and alignment; never drives haptics.
"""
import argparse
import json
import threading
import time

import numpy as np
import sounddevice as sd
from audio_engine import PLAYBACK_HUB
from audio_player import Player


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--device', type=int)
    parser.add_argument('--speaker', default='Realtek')
    parser.add_argument('--seconds', type=int, default=8)
    args = parser.parse_args()
    if args.device is None:
        apis = sd.query_hostapis()
        matches = [index for index, device in enumerate(sd.query_devices()) if device['max_output_channels'] > 0 and args.speaker.casefold() in device['name'].casefold() and 'WASAPI' in apis[device['hostapi']]['name']]
        if len(matches) != 1:
            raise RuntimeError(f'Expected one WASAPI speaker matching {args.speaker!r}, found {len(matches)}')
        args.device = matches[0]
    device = sd.query_devices(args.device)
    print(json.dumps({'device': args.device, 'speaker': device['name'], 'api': sd.query_hostapis(device['hostapi'])['name']}), flush=True)
    ready = threading.Event()
    players = [Player(lambda _: None) for _ in range(6)]
    barrier = threading.Barrier(len(players), action=ready.set)
    output = None
    try:
        for index, player in enumerate(players):
            player._sr = (44100, 48000, 22050)[index % 3]
            player._audio = np.zeros((player._sr * args.seconds, 2), dtype='float32')
            player.play([args.device], barrier)
        if not ready.wait(15):
            raise RuntimeError(f'Playback never became ready: {[p.error for p in players]}')
        output = PLAYBACK_HUB.outputs[args.device]
        voices = output.voices
        for player in players:
            player._thread.join(args.seconds + 5)
        result = {'voices': len(voices), 'output_streams': 1, 'sample_rate': output.rate,
            'duration_seconds': args.seconds, 'callbacks': output.callbacks,
            'underflows': output.underflows, 'max_callback_ms': round(output.max_callback_seconds * 1000, 3),
            'rendered_frames': [voice.cursor for voice in voices], 'errors': [p.error for p in players if p.error],
            'workers_finished': all(not p._thread.is_alive() for p in players)}
        print(json.dumps(result), flush=True)
        assert result['workers_finished'] and not result['errors'], result
        assert len(set(result['rendered_frames'])) == 1, result
        assert result['underflows'] == 0, result
    finally:
        for player in players:
            player.stop()


if __name__ == '__main__':
    main()
