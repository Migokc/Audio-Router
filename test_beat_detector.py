"""Onset regressions using generated percussion and pitched distractors."""
import unittest
import numpy as np
from audio_features import BeatDetector
from beat_examples import detect, percussion, vibrato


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

    def test_different_rates_and_overlapping_windows_retain_kicks(self):
        for rate, frames in ((11025, 1024), (22050, 2048), (44100, 1024),
                             (48000, 512), (96000, 1024)):
            with self.subTest(rate=rate, frames=frames):
                samples, expected = percussion(rate=rate, seconds=3)
                hits, _ = detect(samples, rate, frames)
                self.assertEqual(len(hits), len(expected))
                # File analysis starts at the beginning of its forward window.
                self.assertTrue(np.all(hits >= expected - frames / rate))
                self.assertTrue(np.all(hits <= expected + 0.04))

    def test_fast_hats_follow_the_configured_minimum_interval(self):
        samples, expected = percussion(seconds=3, kind='hat', moments=np.arange(0.5, 2.7, 0.08))
        detector = BeatDetector()
        detector.interval = 0.04
        hits, _ = detect(samples, detector=detector)
        self.assertEqual(len(hits), len(expected))
        self.assertTrue(np.all(np.abs(hits - expected) < 0.04))

    def test_format_change_primes_without_inventing_a_hit(self):
        detector = BeatDetector()
        detector.update(np.zeros((513, 1)), 48000, 1024, now=0)
        detector.update(np.ones((513, 1)), 48000, 1024, now=0.1)
        self.assertGreater(detector.value, 0.5)
        self.assertEqual(detector.update(np.ones((513, 1)), 44100, 1024, now=0.2), 0)
        self.assertEqual(detector.update(np.ones((257, 1)), 44100, 512, now=0.3), 0)

    def test_silence_tiny_noise_and_short_final_block_are_safe(self):
        samples = np.random.default_rng(729).normal(0, 0.00001, 48000)
        hits, levels = detect(samples)
        self.assertEqual(len(hits), 0)
        self.assertEqual(np.max(levels), 0)
        detector = BeatDetector()
        for frames in (2, 3, 7, 31):
            self.assertEqual(detector.update(np.zeros((frames // 2 + 1, 2)), 48000, frames, now=frames), 0)

    def test_detection_retains_quieter_and_louder_drum_attacks(self):
        samples, expected = percussion(kind='snare')
        for gain in (0.1, 0.5, 1.5):
            with self.subTest(gain=gain):
                hits, _ = detect(samples * gain)
                self.assertEqual(len(hits), len(expected))
                self.assertTrue(np.all(np.abs(hits - expected) < 0.06))


if __name__ == '__main__':
    unittest.main()
