"""Compare onset detectors on generated audio; no playback or hardware output.

Optional --baseline is a trusted Python source file exporting BeatDetector.
Reports controlled synthetic performance, not a real-music accuracy estimate.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import numpy as np
from audio_features import BeatDetector
from beat_examples import detect, percussion, vibrato


def score(hits, expected, tolerance=0.06):
    unmatched = list(hits)
    matched = 0
    for target in expected:
        if unmatched:
            index = min(range(len(unmatched)), key=lambda i: abs(unmatched[i] - target))
            if abs(unmatched[index] - target) <= tolerance:
                unmatched.pop(index)
                matched += 1
    return matched, int(sum(hit > 0.3 for hit in unmatched))


def evaluate(factory):
    timings, details = [], []
    result = dict(expected=0, matched=0, percussion_false_hits=0, vibrato_false_hits=0)
    for rate in (22050, 44100, 48000, 96000):
        for frequency in (65, 110, 220, 330, 880, 1400, 3500):
            samples = vibrato(rate=rate, seconds=3, frequency=frequency)
            hits, _ = detect(samples, rate, detector=factory(), timings=timings)
            false = int(np.count_nonzero(hits > 0.5))
            result['vibrato_false_hits'] += false
            details.append(dict(kind='vibrato', rate=rate, frequency=frequency, false_hits=false))
        for kind in ('kick', 'snare', 'hat'):
            for gap in (0.15, 0.23, 0.5):
                samples, expected = percussion(rate=rate, seconds=3, kind=kind,
                    moments=np.arange(0.5, 2.7, gap), backing=True)
                hits, _ = detect(samples, rate, detector=factory(), timings=timings)
                matched, false = score(hits, expected)
                result['expected'] += len(expected)
                result['matched'] += matched
                result['percussion_false_hits'] += false
                details.append(dict(kind=kind, rate=rate, interval=gap,
                                    expected=len(expected), matched=matched, false_hits=false))
    result['fft_and_onset_ms'] = dict(zip(('median', 'p95', 'p99'),
        [round(float(value), 3) for value in np.percentile(timings, (50, 95, 99))]))
    result['cases'] = details
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, help='Trusted older source exporting BeatDetector')
    parser.add_argument('--json', type=Path, help='Write the detailed comparison report')
    args = parser.parse_args()
    factories = {}
    if args.baseline:
        spec = importlib.util.spec_from_file_location('beat_baseline', args.baseline)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        factories['baseline'] = module.BeatDetector
    factories['current'] = BeatDetector
    report = {}
    for name, factory in factories.items():
        result = evaluate(factory)
        report[name] = result
        print(f"{name}: percussion {result['matched']}/{result['expected']}; "
              f"extra percussion hits {result['percussion_false_hits']}; "
              f"vibrato false hits {result['vibrato_false_hits']}; "
              f"FFT/onset ms {result['fft_and_onset_ms']}", flush=True)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
