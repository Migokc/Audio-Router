import math
import unittest
from unittest.mock import patch
import numpy as np
from audio_features import BeatDetector, measure_features, route_levels, color_response
from signal_controls import TrackEffects, smoothing_amount, validate_signals


class SignalTests(unittest.TestCase):
    def beat_series(self, samples, rate=48000):
        detector = BeatDetector()
        values = []
        for start in range(0, len(samples) - 1024, 960):
            with patch('audio_features.time.monotonic', return_value=start / rate):
                measure_features(samples[start:start + 1024], rate, detector)
            values.append(detector.value)
        return np.array(values)

    def test_drums_trigger_beats_but_sustained_bass_settles(self):
        rate = 48000
        t = np.arange(rate * 3) / rate
        sustained = 0.5 * np.sin(2 * np.pi * 80 * t)
        steady = self.beat_series(sustained)
        self.assertLess(np.max(steady[50:]), 0.1)
        for frequency in (80, 1800, 6000):
            drums = np.zeros_like(t)
            for moment in (0.5, 1, 1.5, 2, 2.5):
                age = t - moment
                drums += np.where(age >= 0, np.exp(-np.maximum(0, age) / 0.025) * np.sin(2 * np.pi * frequency * age) * 0.7, 0)
            beats = self.beat_series(drums)
            for index in (25, 50, 75, 100, 125):
                self.assertGreater(np.max(beats[index - 2:index + 4]), 0.6)
            self.assertLess(beats[45], 0.1)

    def test_reset_does_not_invent_a_hit_after_a_seek(self):
        detector = BeatDetector()
        spectrum = np.ones((513, 2))
        detector.update(np.zeros_like(spectrum), 48000, 1024, 0)
        self.assertGreater(detector.update(spectrum, 48000, 1024, 0.2), 0.5)
        detector.reset()
        self.assertEqual(detector.update(spectrum, 48000, 1024, 1), 0)

    def reading(self, **changes):
        return dict(volume=0.8, bass=0.3, beat=0.2, rumble_left=0.7, rumble_right=0.03,
            time=1, state='playing', purposes=['color', 'vibration', 'rumble'],
            signals={'color': 'beat', 'vibration': 'volume', 'rumble': 'bass'}, **changes)

    def test_effects_choose_independent_track_signals(self):
        reading = self.reading()
        packet = route_levels([TrackEffects().prepare(reading, 1, 1)], 1)
        self.assertAlmostEqual(color_response(packet, {'mode': 'bass', 'sensitivity': 1}), 0.2)
        self.assertGreater(packet['vibration_level'], 0.9)
        self.assertEqual(packet['rumble_left'], 0.7)
        self.assertNotIn('effect_levels', reading)

    def test_stabilizer_prevents_saturation_and_keeps_loudness_changes(self):
        processor = TrackEffects()
        profile = {'color': 'volume', 'vibration': 'volume', 'rumble': 'beat'}
        loud = self.reading(); loud['signals'] = profile
        first = processor.prepare(loud, 1, 3, True)
        quieter = {**loud, 'volume': 0.4, 'time': 1.05}
        second = processor.prepare(quieter, 1.05, 3, True)
        for purpose in ('color', 'vibration'):
            self.assertLessEqual(first['effect_levels'][purpose] * 3, 0.85 + 1e-9)
            self.assertLess(second['effect_levels'][purpose], first['effect_levels'][purpose])
        combined = route_levels([first, first], 1)
        self.assertLessEqual(combined['color_level'] * 3, 0.85 + 1e-9)
        self.assertEqual(loud['volume'], 0.8)
        self.assertEqual(loud['rumble_left'], 0.7)

    def test_vibration_smoothing_and_stop_are_independent_of_color(self):
        fast = TrackEffects().prepare(self.reading(), 1, 1, False, 0)
        processor = TrackEffects()
        slow = processor.prepare(self.reading(), 1, 1, False, 200)
        self.assertEqual(fast['effect_levels']['color'], slow['effect_levels']['color'])
        self.assertLess(slow['effect_levels']['vibration'], fast['effect_levels']['vibration'])
        stopped = self.reading(); stopped['state'] = 'paused'
        self.assertEqual(processor.prepare(stopped, 1.1, 1, False, 200)['effect_levels']['vibration'], 0)
        self.assertEqual(smoothing_amount(0.05, 0), 1)
        self.assertAlmostEqual(smoothing_amount(0.1, 100), 1 - math.exp(-1))

    def test_rumble_smoothing_decays_during_silence_and_stops_on_pause(self):
        processor = TrackEffects()
        first = processor.prepare(self.reading(), 1, 1, True, 200)
        quiet = self.reading(); quiet.update(time=1.05, rumble_left=0, rumble_right=0)
        tail = processor.prepare(quiet, 1.05, 1, True, 200)
        self.assertGreater(tail['rumble_left'], 0)
        self.assertLess(tail['rumble_left'], first['rumble_left'])
        combined = route_levels([first] * 4, 1)
        self.assertLessEqual(combined['rumble_left'], 0.85)
        quiet['state'] = 'paused'
        self.assertEqual(processor.prepare(quiet, 1.1, 1, True, 200)['rumble_left'], 0)

    def test_signal_validation_rejects_unknown_effects_and_inputs(self):
        for profile in ({}, {'color': 'treble', 'vibration': 'bass', 'rumble': 'beat'}, {'color': 'volume'}):
            with self.assertRaises(ValueError): validate_signals(profile)

    def test_track_tuning_applies_gain_floor_attack_and_release_to_routed_effects(self):
        processor = TrackEffects()
        row = self.reading(tuning={'volume': {'gain': 0.5, 'floor': 0.1, 'attack_ms': 200, 'release_ms': 400}})
        row['signals'] = {'color': 'volume', 'vibration': 'volume', 'rumble': 'volume'}
        first = processor.prepare(row, 1, 1)
        target = math.sqrt((row['volume'] - 0.1) * 2) * 0.5
        self.assertAlmostEqual(first['effect_levels']['color'], target * (1 - math.exp(-0.05 / 0.2)))
        packet = route_levels([first], 1)
        self.assertAlmostEqual(packet['color_level'], first['effect_levels']['color'])
        quiet = {**row, 'volume': 0.05, 'time': 1.1}
        tail = processor.prepare(quiet, 1.1, 1)
        self.assertAlmostEqual(tail['effect_levels']['vibration'], first['effect_levels']['vibration'] * math.exp(-0.1 / 0.4))
        quiet['state'] = 'paused'
        self.assertEqual(processor.prepare(quiet, 1.2, 1)['effect_levels']['color'], 0)
        self.assertEqual(row['volume'], 0.8)

    def test_beat_threshold_interval_and_decay_change_hit_response(self):
        silent, hit = np.zeros((513, 2)), np.ones((513, 2))
        fast, slow, insensitive = BeatDetector(), BeatDetector(), BeatDetector()
        slow.decay = 0.5
        insensitive.threshold = 1
        for detector in (fast, slow, insensitive):
            detector.update(silent, 48000, 1024, 0)
            detector.update(hit, 48000, 1024, 0.2)
        self.assertGreater(fast.value, 0.5)
        self.assertEqual(insensitive.value, 0)
        fast.update(hit, 48000, 1024, 0.3)
        slow.update(hit, 48000, 1024, 0.3)
        self.assertGreater(slow.value, fast.value)
        fast.interval = 0.5
        fast.update(silent, 48000, 1024, 0.31)
        before = fast.value
        fast.update(hit, 48000, 1024, 0.4)
        self.assertLess(fast.value, before)

    def test_migrated_tracks_keep_legacy_summed_energy_without_stabilization(self):
        readings = [self.reading(), self.reading()]
        legacy = route_levels([{key: value for key, value in row.items() if key != 'signals'} for row in readings], 1)
        for row in readings: row['signals'] = {'color': 'volume', 'vibration': 'bass', 'rumble': 'bass'}
        current = route_levels([TrackEffects().prepare(row, 1, 1) for row in readings], 1)
        self.assertEqual(current['color_level'], legacy['volume'])
        self.assertEqual(current['vibration_level'], legacy['vibration_bass'])


if __name__ == '__main__': unittest.main()
