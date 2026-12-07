# Qt Quick manager with independent track windows

Status: Accepted

## Context

The Tk manager’s wide rows and large fixed top panel exceed smaller displays.
More per-track signal controls would further crowd the rows. The user approved
PySide6/Qt Quick, responsive tiles, and independent settings windows, and required
that closing a settings window preserve the track and playback.

## Decision

Separate audio playback/capture into audio_core and shared validation into
room_state. Keep a UI-independent manager service owning track lifetimes,
transport, effects, settings and local-server ownership. Qt QObject adapters
publish that service to QML. QML delegates own no audio resources.

Use a scrolling grid of basic track tiles and separate nonmodal settings
windows owned by the main window, not by virtualized tile delegates. Closing
settings hides the window; explicit removal disposes the track and its window.
A red square X darkens on hover. File-label browsing and file drop share the
same asynchronous decoder, with Realtime rejecting both file-selection paths.

Use scrollable settings pages, minimum window dimensions of 480×360 for the
manager and 380×320 for settings, and Qt’s display scaling. Use software rendering
for ordinary controls to support older GPUs. Retain shared timeline behavior,
controller setting sets, strip routing, custom color pickers and signal offsets.

## Consequences

The audio engine stays independent of UI event handling. Tile virtualization and
settings-window closure cannot delete a track. Source launch and packaged launch
use the same Qt manager. The standalone legacy Tk player remains available in
source for compatibility; it is excluded from the portable build. The EXE grows
by the Qt runtime; QML packaging excludes unused WebEngine, PDF and 3D modules.
Testing exercises actual Qt clicks, drops, hover state, small sizes and settings
lifecycle, in addition to the shared engine and packaged-runtime checks.
