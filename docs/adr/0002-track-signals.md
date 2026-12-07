# Per-track signals and shared effect processing

Status: Accepted

## Context

Shared volume/bass selectors cannot represent stems that drive different
effects. Fixed color smoothing cannot be tuned for drum attacks. Loud passages
can hold effects at full strength. Reconnecting browsers can also accumulate
saved numeric labels after losing their tab-scoped identity.

## Decision

Each track selects Volume, Bass or Beat independently for color, phone vibration
and rumble. Existing settings migrate from the shared selectors. Shared controls
set effect sensitivity, color/vibration smoothing, and optional gain stabilization.
Beat uses adaptive positive spectral flux in the existing analysis worker and
shares its FFT with volume/bass measurements. Stabilization attenuates only effect
signals, using fast peak capture and gradual release. It never changes audio.
Smoothing is time-based, with zero disabling the filter. Offsets still apply to
the complete outgoing packet after routing and effect-signal preparation.

Persist device-scoped browser credentials across visits. Permit offline numeric
labels to be reclaimed while preserving UUIDs, credentials and strip ownership.
Reserve pending registrations briefly to avoid duplicate active labels.

## Consequences

Different effects can follow different inputs without extra tracks. Beat detects
percussive onsets rather than isolating a drum instrument. Synthetic drum and
sustained-tone cases exercise this distinction. Existing uniform signal mixes
retain their original response with stabilization disabled. Persisted browser
credentials remain scoped to that browser and its strips and are never exposed
in the public device catalog. Clearing browser data still creates a new identity.
