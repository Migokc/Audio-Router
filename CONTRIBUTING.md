# Contributing to Audio Router

Migokc maintains Audio Router and reviews decisions about behavior, supported
hardware, licensing and distribution.

1. Confirm the intended base with the maintainer before starting. `main` can lag
   the latest release; the documentation baseline here is v0.3.0. Use a focused
   branch and do not assume an older `main` describes the released application.
   For a bug, include expected behavior, reproduction steps and a regression check.
   Discuss changes to device identity or effect timing before implementing them.
2. Follow the [setup and testing guide](docs/setup-and-testing.md). Include OS,
   Python/Node versions and actual test results. For capture, vibration or LEDs,
   name the browser, device model and connection mode you physically tried.
3. Open a draft against the agreed base with small commits. Explain what changed,
   why, how to verify it and what still needs testing. Keep runtime changes
   separate from documentation-only changes.
4. Keep English and Spanish setup/compatibility instructions consistent. Use
   sample state and generated test audio. Exclude personal settings, device
   registries, recordings, logs, certificates and local connection credentials.

## Where to work

| Change | Start here |
| --- | --- |
| Qt Quick manager and track windows | [`qt_manager.py`](qt_manager.py), [`qml`](qml), [`manager_core.py`](manager_core.py) |
| Startup, storage and network discovery | [`manager_launcher.py`](manager_launcher.py), [`startup.py`](startup.py), [`app_runtime.py`](app_runtime.py) |
| Playback, capture and signal analysis | [`audio_core.py`](audio_core.py), [`audio_engine.py`](audio_engine.py), [`speaker_capture.py`](speaker_capture.py), [`audio_features.py`](audio_features.py), [`signal_controls.py`](signal_controls.py) |
| Device routing and identities | [`device_routing.py`](device_routing.py), [`device_registry.mjs`](device_registry.mjs) |
| LAN server, hosted interface and phone relay | [`server.mjs`](server.mjs), [`app.js`](app.js), [`room_client.mjs`](room_client.mjs), [`strip_relay.mjs`](strip_relay.mjs) |
| Controller motors and lighting | [`controller_support.py`](controller_support.py), [`controller_leds.py`](controller_leds.py), [`mach_led.py`](mach_led.py) |

`editor.py` and `audio_player.py` retain legacy Tk interfaces; the normal launcher
uses Qt Quick. Extend the relevant fake-device tests, then describe a repeatable
hardware check when adding hardware behavior. A passing mock does not establish
support for an untested device.
