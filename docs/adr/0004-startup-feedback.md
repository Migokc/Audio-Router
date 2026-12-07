# Loading feedback before single-file extraction

Status: Accepted

## Context

The Qt loading window cannot appear until PyInstaller has extracted the native
libraries and Python has imported Qt. This left a long period with no feedback.
The distributable must remain a single EXE.

## Decision

Use PyInstaller's native splash facility with a small Tcl/Tk runtime, the same
artwork and an animated wheel. It runs during extraction, before Python starts.
Close it only after the Qt loading window renders. Keep Qt as the manager UI;
the legacy Python Tk manager remains excluded.

Ship only the Basic QML style and omit unused PDF/OpenGL fallback components.
Package Node as a compressed archive and expand it into the existing verified
local cache once. Keep hash checks before executing cached or extracted Node.
Import SciPy's resampler only when output preparation needs rate conversion.
Defer PortAudio initialization and network discovery to parallel workers. The
manager opens first, preserves saved speaker choices, and enables playback when
audio discovery finishes. Discovery results are applied on the UI tick; no
server starts until the actual network has been discovered.

## Consequences

The bootloader has a small additional runtime, but extracts fewer and smaller
files overall. Single-file launches still need extraction; feedback covers
that delay. The portable smoke check verifies the early splash connection and
the exact packaged Qt manager, website, decoder, resampler and worker imports.
