"""Onset regressions using generated percussion and pitched distractors."""
import unittest
import numpy as np
from audio_features import BeatDetector
from beat_examples import percussion, vibrato


def detect(samples, rate=48000, frames=1024, hop=None, detector=None):
    detector = detector or BeatDetector()
    hop = round(rate * 0.02) if hop is None else hop
    window = np.hanning(frames)
    hits, levels = [], []
    for start in range(0, len(samples) - frames + 1, hop):
        block = samples[start:start + frames]
        if block.ndim == 1:
            block = block[:, None]
        magnitude = np.abs(np.fft.rfft(block * window[:, None], axis=0))
        previous = detector.last_hit
        value = detector.update(magnitude, rate, frames, now=start / rate)
        if detector.last_hit != previous:
            hits.append(start / rate)
        levels.append(value)
    return np.asarray(hits), np.asarray(levels)


class BeatDetectorTests(unittest.TestCase):
    def test_pitch_vibrato_does_not_become_repeating_drum_hits(self):
        for frequency in (80, 440, 1760, 6600):
            with self.subTest(frequency=frequency):
                hits, levels = detect(vibrato(frequency=frequency))
                self.assertEqual(len(hits[hits > 0.3]), 0)
                self.assertLess(np.max(levels[50:]), 0.1)

    def test_percussion_survives_a_pitched_backing(self):
        for kind in ('kick', 'snare', 'hat'):
            with self.subTest(kind=kind):
                samples, expected = percussion(kind=kind, backing=True)
                hits, _ = detect(samples)
                for moment in expected:
                    self.assertTrue(np.any(np.abs(hits - moment) <= 0.06), (kind, moment, hits))
                unmatched = [h for h in hits if h > 0.3 and np.all(np.abs(expected - h) > 0.06)]
                self.assertEqual(unmatched, [])

    def test_stereo_polarity_does_not_cancel_drum_hits(self):
        samples, _ = percussion(kind='snare')
        mono, _ = detect(samples)
        stereo, _ = detect(np.column_stack([samples, -samples]))
        np.testing.assert_array_equal(stereo, mono)


if __name__ == '__main__':
    unittest.main()
