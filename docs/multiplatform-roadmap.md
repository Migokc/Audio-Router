# Multiplatform roadmap

Windows x64 is the distributed desktop baseline. Keep the browser as the mobile
client and earn additional support by running the named checks on real systems.
This is a roadmap, not a promise of untested platforms or generic hardware support.

## Implemented baseline

| Component | Status |
| --- | --- |
| Windows desktop | Qt Quick manager, callback-mixed file audio, WASAPI loopback, automatic LAN configuration and portable EXE. |
| Browser room | LAN HTTP visuals, Volume/Bass/Beat meters, persistent tags, per-track routing and vibration where the browser supports it and the user opts in. |
| Controllers | Windows XInput rumble; Machenike G5 Pro USB PC mode and 2.4 GHz dongle LEDs. Separate worker paths and controller groups. |
| Android LED relay | The hosted HTTPS interface in Android Chrome forwards colors over the tested BJ_LED_M BLE protocol. Phone and strip remain independently routed devices. Wi-Fi pulse and song tests worked with a physical strip; this is not a compatibility list for other phones or strips. |
| Linux/macOS desktop | Not validated for the current Qt manager, pinned Windows dependencies or distributed packaging. Historical macOS Tk/loopback checks are recorded in [maintainer notes](maintainer-notes.md#historical-contributor-verification). |
| iOS | No validated device/browser pair or native client is claimed. Gate optional vibration and Bluetooth controls by capabilities, then verify physical behavior. |

## Acceptance by phase

1. **Preserve Windows behavior.** Use source setup and the portable EXE on a second
   network. Verify file playback, realtime, pause/seek, shared outputs, no-output
   errors, reconnect and safe stop. Check USB and dongle LEDs separately from
   XInput rumble. Run fake-device and loopback tests before physical checks.
2. **Validate another desktop in file mode.** Choose one Linux distribution or
   macOS version. Resolve native Qt/audio dependencies without applying the
   Windows lock blindly. Test the current Qt launcher, file playback, analysis
   only, two tracks on one output and device removal. Disable unsupported capture
   and hardware controls before claiming support; package only after source works.
3. **Broaden physical mobile coverage.** Test browser tag reuse, all three meters,
   routing, Wi-Fi interruption and foreground recovery. On Android, test vibration
   opt-in and the existing strip relay including Bluetooth denial/disconnect.
   Record OS/browser/device versions. Test iPhone visuals independently; do not
   assume Chromium desktop or Android results transfer to iOS.
4. **PWA only if installation is useful.** A hosted HTTPS interface already exists;
   preserve its direct LAN access and scoped connection flow. An install manifest
   or offline landing screen is optional. Keep live state and credentials out of
   service-worker caches. Installation does not grant unsupported APIs or reliable
   background effect delivery. See [MDN installability](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).
5. **Native only for a measured gap.** Measure missed requirements on the target
   phone before adding a second client. Investigate native haptics and LAN
   permissions only if browser capabilities cannot meet that requirement. Test
   foreground interruptions, power use and background lifecycle separately.
6. **Capture and hardware on demand.** Preserve WASAPI while adding one tested
   capture backend at a time. Candidate references are
   [PipeWire loopback](https://pipewire.pages.freedesktop.org/pipewire/page_module_loopback.html)
   and [ScreenCaptureKit](https://developer.apple.com/documentation/screencapturekit/capturing-screen-content-in-macos).
   For another strip, first establish its exact BLE service/characteristic and
   safe packets on physical hardware; reuse the existing phone relay only after
   verifying protocol compatibility. A browser install does not make host USB
   lighting portable. See [Chrome Web Bluetooth](https://developer.chrome.com/docs/capabilities/bluetooth).

Each additional backend needs permission-denial feedback, recovery after device
removal, an audio-file fallback and a repeatable physical acceptance procedure.
Do not replace tested Windows paths merely to make the module layout look portable.
