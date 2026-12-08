# Maintainer notes

The contributor's architecture audit examined
[`df48e77`](https://github.com/Migokc/Audio-Router/tree/df48e77bd65f319b75587bae6ac906086f2ff3a5),
an older `main`. This integration reconciles those findings with the released
[v0.3.0 source](https://github.com/Migokc/Audio-Router/tree/v0.3.0). Do not use the
historical audit as a description of the current manager or as hardware sign-off.

## Findings reconciled with the release

| Original observation | Released behavior and remaining work |
| --- | --- |
| Setup requires editing IP constants and test fixtures | [`app_runtime.py`](../app_runtime.py) discovers the adapter; [`manager_core.py`](../manager_core.py) passes one host/subnet configuration to Node. [`enable-lan.ps1`](../enable-lan.ps1) discovers its firewall scope. Standalone server/tests accept environment overrides; use the [loopback profile](setup-and-testing.md#configure-the-local-network). |
| Tk editor owns analysis, routing, persistence and UI | [`qt_manager.py`](../qt_manager.py) and [`qml`](../qml) provide the active UI over [`manager_core.py`](../manager_core.py). [`audio_core.py`](../audio_core.py), [`device_routing.py`](../device_routing.py) and [`signal_controls.py`](../signal_controls.py) own track audio and effect calculations. Legacy Tk entry points remain but are not the normal launcher. |
| A slow controller lighting call could delay motors | [`controller_support.py`](../controller_support.py) uses separate rumble and LED workers. [`mach_led.py`](../mach_led.py) supports the named USB and dongle interfaces. Keep per-controller routing and safe stop as regression targets. |
| Mobile and BLE are future experiments | Android Chrome can relay the tested BJ_LED_M protocol. [`strip_relay.mjs`](../strip_relay.mjs), [`device_registry.mjs`](../device_registry.mjs) and [`room_client.mjs`](../room_client.mjs) preserve separate phone/strip identities. The hosted HTTPS interface is functional and has Volume/Bass/Beat meters. This does not establish iOS or generic-strip support. |
| Tests assume the original network | Subnet fixtures derive from environment configuration. Socket tests run with a loopback host/subnet without editing source. A tracked app-test workflow is still a candidate; a Pages deployment does not validate audio or hardware. |

## Remaining review candidates

These are proposals for focused follow-ups, not changes made by this integration.

| Area | Evidence and next useful check |
| --- | --- |
| Packet/default compatibility | Python publishes atomic room/audio JSON and Node validates a browser projection. Share representative fixtures if a second publisher or incompatible packet change is introduced. Preserve defaults and device identity migration. |
| Timing and recovery | The callback mixer, analysis, worker queues, SSE and browser rendering have different schedules. Measure a synthetic cue and missed deadlines before adding timestamps or buffering. Verify Node exit/restart, stale signal expiry and reconnect after network loss. |
| Test automation | Add a focused Windows test workflow when agreed by the maintainer. Separate fake-device checks, interactive Qt checks and physical WASAPI/XInput/HID/BLE acceptance; passing one layer does not prove another. |
| Additional platforms | The current dependency lock and distributed EXE target Windows x64. Validate a source install and file playback on one other OS before advertising it. See the [platform roadmap](multiplatform-roadmap.md). |
| Legacy code and labels | A vendor-DLL lighting adapter and legacy Tk interfaces remain referenced by tests. Verify callers before removing them. `package.json` still uses the early `lan-hello-world` package name; a rename is independent polish. |
| Project metadata | No project license file is present at this baseline. Choosing one and reviewing adapted-code provenance are maintainer decisions. Bundled third-party notices are handled by [`collect_licenses.py`](../collect_licenses.py). No license or GitHub About/topics changes are made here. |

The LAN room uses plain HTTP and permits readers in the configured subnet. The
hosted interface uses scoped, single-use connection links and per-device access;
it does not make the PC server a public service. Keep state, registries, logs,
certificates and connection credentials out of source and static deployments.

## Historical contributor verification

The following was reported by the contributor for `df48e77`, rather than rerun
as evidence of v0.3.0 compatibility:

- Windows x64 wheels resolved for all 11 entries in the older Python 3.12 lock;
  physical Windows audio, controllers and phone vibration were not tested there.
- Node 24 syntax checks passed; seven tests passed and two failed with
  `EADDRNOTAVAIL`. A temporary loopback copy with adjusted fixtures passed nine.
- A different macOS/Python 3.11 dependency setup passed 35 of 36 Python checks and
  five Tk GUI checks. The Windows COM case failed due to missing `ctypes.WinDLL`.
  This is not support for the current Qt manager, lock or speaker playback.
- Playwright exercised browser registration, tag saving, generated-WAV
  analysis-only colors/meters and return to idle. The GIF in the READMEs is from
  that run, not a physical haptics or synchronized multi-device recording.
- A Gitleaks scan reported zero findings across 24 commits available in that
  checkout. That historical result does not cover later commits or local files.

For current verification commands and manual device acceptance, use the
[setup and testing guide](setup-and-testing.md). Record actual versions/results
when repeating checks; do not carry historical counts forward as a release gate.
