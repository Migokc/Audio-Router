"""Deterministic, generated audio for onset checks; no recordings or devices."""
import numpy as np


def vibrato(rate=48000, seconds=4, frequency=440):
    t = np.arange(round(rate * seconds)) / rate
    hz = frequency * 2 ** (0.7 * np.sin(2 * np.pi * 6 * t) / 12)
    phase = np.cumsum(hz) * (2 * np.pi / rate)
    return sum(np.sin(phase * harmonic) / harmonic for harmonic in range(1, 6)) * 0.2


def percussion(rate=48000, seconds=4, kind='kick', moments=None, backing=False):
    moments = np.arange(0.5, seconds - 0.2, 0.375) if moments is None else np.asarray(moments)
    t = np.arange(round(rate * seconds)) / rate
    signal = np.zeros(len(t))
    rng = np.random.default_rng(761)
    for moment in moments:
        age = t - moment
        active = (age >= 0) & (age < 0.24)
        a = age[active]
        if kind == 'kick':
            phase = 2 * np.pi * (55 * a + 100 * 0.018 * (1 - np.exp(-a / 0.018)))
            hit = np.sin(phase) * np.exp(-a / 0.045)
        elif kind == 'snare':
            hit = (rng.standard_normal(len(a)) * 0.5 + np.sin(2 * np.pi * 180 * a)) * np.exp(-a / 0.025)
        elif kind == 'hat':
            noise = rng.standard_normal(len(a))
            hit = np.diff(noise, prepend=0) * np.exp(-a / 0.009) * 0.4
        else:
            raise ValueError(kind)
        signal[active] += hit * 0.5
    if backing:
        signal += vibrato(rate, seconds, 440) * 0.6
    return signal, np.asarray(moments)
