# Contributing to Audio Router

Migokc maintains Audio Router and reviews decisions about its behavior, supported hardware, licensing and distribution.

1. Open a focused branch from `main`. For a bug, record the expected behavior, how to reproduce it and the smallest regression check. If your change alters how a device is identified or how effects are timed, discuss the design with Migokc before implementing it.
2. Follow the [setup and test guide](docs/setup-and-testing.md). Include your OS, Python/Node versions and test results in the PR. For capture, vibration or LEDs, name the browser or device model and mode you actually tried.
3. Open a draft against `main` with small commits. Explain what changed, why, how to verify it and which decisions need maintainer review. Keep changes to runtime behavior in their own PRs.
4. Update both READMEs when setup or compatibility changes. Use sample state and local test files. Keep device registries, LAN addresses from real installations, recordings and server logs out of the diff.

## Where to work

| Change | Start here |
| --- | --- |
| Editor controls and saved settings | [`editor.py`](editor.py), [`track_controls.py`](track_controls.py), [`controller_groups.py`](controller_groups.py) |
| Playback, capture and signal analysis | [`audio_player.py`](audio_player.py), [`audio_engine.py`](audio_engine.py), [`speaker_capture.py`](speaker_capture.py), [`audio_features.py`](audio_features.py) |
| Device routing and identities | [`device_routing.py`](device_routing.py), [`device_registry.mjs`](device_registry.mjs) |
| LAN server and browser effects | [`server.mjs`](server.mjs), [`index.html`](index.html), [`app.js`](app.js), [`reactive.mjs`](reactive.mjs) |
| Controller rumble and USB lighting | [`controller_support.py`](controller_support.py), [`mach_led.py`](mach_led.py) |

Keep code and tests near their current entry points. When you add a hardware behavior, prefer extending the existing fake-device tests and add a hardware smoke check with a repeatable procedure.
