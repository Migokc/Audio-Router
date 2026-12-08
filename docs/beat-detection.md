# Beat effect detection

The **Beat** signal follows attacks, such as kicks, snares and hi-hats. It does
not estimate BPM, invent a regular beat grid, or separate drums from a mixed
recording. Other sharp instrument attacks can still trigger it. A drum stem
remains the best input when only percussion should drive an effect.

## Method

The detector is an independently implemented, causal adaptation inspired by
Böck and Widmer's
[SuperFlux onset detector](https://www.cp.jku.at/research/papers/Boeck_Widmer_DAFx_2013.pdf).
The original method compares log-frequency spectra against frequency-neighborhood
maxima to suppress spurious onsets from moving tonal peaks. The
[librosa demonstration](https://librosa.org/doc/latest/auto_tutorials/03-advanced/plot_superflux.html)
illustrates that distinction from ordinary spectral flux.

Audio Router adapts this principle to its existing analysis stream:

1. Reuse the shared Hann-window FFT. Pool power with sparse triangular filters
   spaced at 24 bands per octave, merging centers the FFT cannot resolve.
   Smooth adjacent frequency bands, take the square root, then log-compress.
2. Compare against the preceding spectrum's neighboring-frequency maximum.
   This is frequency smoothing, with no future-frame buffer or extra FFT.
3. Measure positive novelty independently in low, middle and high bands.
   Each band uses its own trailing 800 ms median/deviation threshold and peak
   normalization, so a strong kick does not raise the hi-hat band's threshold.
4. Require relative spectral contrast as well as the user threshold. Small
   ripples of held notes are suppressed; heavily overlapping long windows use
   a scaled contrast floor. Apply the configured minimum interval and decay
   to produce the effect pulse.

This is **SuperFlux-inspired**, not the reference implementation or a claim to
its published accuracy. Power pooling, contrast gating, band-local statistics,
and the app's slower update cadence differ from the original system. It uses
only the existing NumPy dependency and keeps bounded per-track history.

## Tuning and limits

The track's Beat gain, threshold, minimum hit interval and pulse decay still
apply. Lower the threshold for weaker attacks; shorten the minimum interval
for fast percussion. Lower room color smoothing for sharper flashes. Existing
saved settings are retained, but detection response can differ from the former
algorithm, so compare your usual songs before choosing new thresholds.

The detector adds no look-ahead buffer. File analysis already examines a forward
window, whereas capture can examine only received audio. Existing signal offsets
continue to shift outgoing effects. The analysis window and update cadence still
bound timing resolution; this change does not provide sample-accurate device sync.

Very low sustained notes, noise fluctuations, smooth attacks and dense mixes
remain difficult. Reducing pitch-induced flashes does not make this a classifier
that can reliably distinguish every drum from vocals or other instruments.

## Repeatable checks

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_beat_detector test_signals test_audio_features
.\.venv\Scripts\python.exe check_beat_detection.py --json build\beat-comparison.json
```

The comparison generates vibrato and percussion at several sample rates and
intervals. It counts matched attacks, extra hits and FFT/onset processing time.
Use `--baseline path\to\trusted_old_audio_features.py` to compare with a trusted
older module exporting `BeatDetector`. That module is executed as Python code.
Reports belong in ignored `build`, not in the source history.

These are controlled synthetic checks, not a real-song benchmark. Verify familiar
songs, quiet passages, drum stems and realtime capture separately before release;
inspect the timing and dropout counters while multiple tracks run.
