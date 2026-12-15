![Nexalis](docs/assets/nexalis.png)

English · [Español](README.es.md) · [Download for Windows](https://github.com/Migokc/Audio-Router/releases/latest) · [Run from source](#run-from-source)

**Nexalis turns music into synchronized colors and vibration.** Play a file or
capture a speaker on your Windows PC. Open the room on a phone over Wi-Fi to
see the music, then choose which tracks drive each screen, controller or LED strip.

![Nexalis playing drum and bass tracks alongside a connected browser. Master volume changes while the room pulses and the Volume, Bass and Beat meters respond.](docs/assets/live-room.gif)

In this recording, the drum track drives the color through **Beat**. The demo
uses two generated WAV files in analysis-only mode and a browser connected to
the PC over loopback.

## Setup

### Portable EXE

Download the Windows x64 EXE from [GitHub Releases](https://github.com/Migokc/Audio-Router/releases/latest).
Version 0.4.0 still carries the **Audio Router** name. To try the new Nexalis
interface before its first release, [run from source](#run-from-source).

The portable app runs on Windows 10/11 x64 without a separate Python, Node.js
or FFmpeg installation. On first launch it prepares the Node.js cache. The
manager opens while Nexalis detects speakers and the local network. Check
the progress in the footer.

New portable installs save settings, device identities and logs under
`%APPDATA%\Nexalis` and cache Node.js under `%LOCALAPPDATA%\Nexalis`.
If you already have an `AudioRouter` room, Nexalis keeps using its folders
unless you have a separate Nexalis configuration. Your settings folder
includes third-party notices under `licenses`.

If Windows asks about network access, allow access on the local network where
you want to use the room. The server itself accepts only the detected LAN subnet.

### Run from source

Choose **Code → Download ZIP** on the repository page and extract the ZIP.
Install **64-bit Python 3.12** with pip, venv
and Tkinter (the standard Windows installation), plus **Node.js 20 or newer**
(24 recommended). Python 3.13/3.14 alone does not satisfy this project's Python
3.12 requirement. [Python Windows installer](https://www.python.org/downloads/release/python-31210/)
and [Node.js downloads](https://nodejs.org/).

For Python, enable the launcher/PATH option. Reopen PowerShell after installing
prerequisites. Open PowerShell **inside the extracted project folder** and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
```

Setup checks the prerequisites, creates `.venv`, installs dependencies, creates
initial settings only if missing, validates startup, and opens the Qt manager. It
stops at the first failed step and prints the reason. It does not install Python
or Node.js for you. To install without opening the editor, append `-NoLaunch`.
The execution-policy option applies only to this PowerShell process.

After setup, double-click `Open Editor.cmd`. The editor saves changes to
`website-state.json`, which is excluded from Git, and starts the Node.js server
automatically. Node.js requires no npm dependencies. The pinned SoundFile build
decodes MP3 and other supported formats without FFmpeg.

If Windows says it cannot find `.venv\Scripts\pythonw.exe`, setup did not finish.
Run the setup command above and address its first error. A common cause is that
`py -3.12` could not find an installed Python 3.12 interpreter. If `.venv` was
copied from another computer or is damaged, rename that folder and rerun setup.

## Local network

The editor detects the host's current private IPv4 address and subnet. Open the
URL displayed in the editor from devices on that network. It starts on port 8000
and can select another port if another room occupies it. Reopen the app after
changing networks. If LAN discovery fails, audio playback remains available and
the editor reports the network error.

Run `enable-lan.ps1` from an administrator PowerShell once to allow the scoped
Windows Firewall rule for source mode. If the editor uses a different port, pass
it as `-Port 8001`, for example. The standalone Node.js development entry point
and network tests retain a default of `192.168.0.243:8000`, `192.168.0.0/24`;
the editor overrides these with its detected address through environment variables.

## Manager layout

The manager uses PySide6/Qt Quick. Track tiles reflow into fewer columns as the
window narrows. The tile area scrolls vertically, including at small window
sizes and Windows display scaling. The shared transport and timeline stay at
the bottom. Room settings open from the main **Settings** button.

Each tile has a file label, **Spk**, Play/Pause/Stop, **Realtime**, and **Volume**.
Drop an audio file onto the tile or click its file label to browse. Realtime
keeps the selected file but disables file selection while capturing the speaker.
**Volume** controls playback and analysis for a file. In Realtime mode it adjusts
the captured signal without changing the speaker's system volume.

**Master volume** is available in the main toolbar and in **Settings**.
Both sliders control the same value. At 0.50 master volume, a track set
to 0.80 plays at 0.40 of its original level.

The gear opens that track’s separate, nonmodal settings window. Close and reopen
it freely: the track, playback and saved settings remain. Only the red square
**X** removes a track; hovering darkens the button. Track windows contain Source,
Signals, Routing and Colors pages, with scrolling for smaller displays.

Signals has independent Color/Phone/Rumble input choices and per-track tuning:

- Volume: signal gain, noise floor, attack and release.
- Bass: frequency Min/Max, signal gain, noise floor, attack and release.
- Beat: signal gain, detection threshold, minimum hit interval and pulse decay.

These analysis controls change effect signals without changing speaker loudness.
They work with both the main palette and custom track colors. The custom-color
switch changes only that track's two color endpoints.
Existing per-track routes, palettes, sources and inputs migrate automatically.
The Qt manager additionally retains file paths, offsets, gains and track names.
Settings stay in the same Roaming folder for the EXE and project folder for source.
The first migration keeps the previous settings in `.pre-qt-settings.json`.

## Use

- Load files into tracks and choose the speaker in **Spk**. **Realtime** instead
  analyzes that speaker's live output. **(analysis only)** keeps file effects
  without playing an additional audible copy.
- **For:** chooses color, phone vibration, and controller rumble. **At:** chooses
  the devices affected. Browser devices can edit their own tags on the website;
  controllers receive tags such as `C1` and `C2`. Browser identities are retained
  across visits. Offline numeric tags can be reclaimed without changing the
  saved routing IDs; a returning device receives another free number if needed.
- Each track has **Color**, **Phone**, and **Rumble** input selectors. Choose
  **Volume**, **Bass**, or **Beat** independently for each effect, then use
  **For:** and **At:** to choose the purposes and destinations. Existing tracks
  inherit the previous shared color/phone choices when first opened.
- **Beat** follows percussive attacks such as kicks and snares. It uses positive
  spectral changes across low, middle and high drum bands and suppresses held
  bass tones. It is an onset detector, not instrument separation: sharp attacks
  from other instruments can also trigger it. A separate drum stem improves
  isolation. File and realtime tracks both support Beat. Beat uses a causal
  SuperFlux-inspired detector with frequency-neighborhood suppression and
  separate drum-band thresholds. See [beat detection](docs/beat-detection.md)
  for tuning, limitations and repeatable comparison checks.
- Room settings has **Color smoothing** (0–1000 ms) and **Vibration smoothing**
  (0–500 ms). Zero responds immediately; larger values soften transitions.
  Color smoothing applies to screens, controller LEDs and relayed strips.
  Vibration smoothing applies to phone signals and controller rumble. Defaults
  preserve the previous 100 ms color fade and crisp vibration. For sharp beat
  flashes, reduce color smoothing.
- **Gain stabilizer** reduces effect gain when loud signals would stay at the
  upper end of the range. It keeps headroom and restores gain gradually as the
  input quiets down; quiet background noise is not boosted. Multiple stabilized
  tracks are combined without stacking their levels into saturation. This
  changes only effect signals, never speaker audio. It starts disabled.
- Set the main 0% and 100% colors, or enable **Custom colors** on a track.
  Each custom picker has a hue/saturation wheel and a vertical brightness slider
  on its right, plus RGB sliders and hex entry. Apply saves the selection; Cancel
  keeps the previous color. The popup scrolls on small windows.
  Multiple color tracks targeting one device blend according to signal strength.
- Use **Play All** for synchronized file starts. The shared timeline uses the
  longest file. Tracks on one speaker share one callback mixer; analysis runs
  separately. The timeline shows output and dropout counts.
- The signal offset adjusts outgoing effects: negative anticipates file audio,
  positive delays it. Live capture cannot anticipate samples it has not received.
- **Controller options** supports shared settings or up to four controller sets.
  Each set selects controllers and adjusts rumble and the LED response range.
  The range stretches its selected input interval across the two color endpoints.
  Rumble threshold gates the input before Strength scales it. LED acknowledgements
  run on a separate worker so a slow lighting interface cannot hold up motors.
  **Test pulse** starts immediately and tests connected devices regardless of
  track purposes; controller rumble must be enabled in Controller options.

Rumble uses Windows XInput. LED sync supports Machenike G5 Pro wired USB PC-mode
(`2345:E00B`) and its 2.4 GHz dongle (`2345:E02F`) vendor interfaces; it does not
provide generic RGB support for all XInput controllers. The active LED transport
uses per-device lighting commands only.
Vendor DLLs, firmware, audio files, and device identities are not included.

Phone vibration requires browser support and opting in on each device. Browser
support varies; keep the page visible for live effects.
The local website and the published GitHub Pages interface display separate
Volume, Bass and Beat meters. Separately hosted copies need the matching static
interface assets to show all three meters.

## Phone-relayed LED strips

BJ_LED_M strips can use an Android phone as the Bluetooth relay. The phone
keeps its own visuals and vibration. Strips appear separately as **L1**, **L2**,
etc. in each track’s **At:** dropdown. **LED stips** in the PC editor sets the
strip color Min/Max response range, independently of controllers. Main and
track-specific 0%/100% colors, track purposes and signal offsets apply normally.

The intended setup uses current **Chrome on Android**, with phone and PC on the
same Wi-Fi. Open the PC room on the phone, tap **Connect LED strip** below the
vibration toggle, then **Connect to PC** on the hosted interface and allow local
network access. Tap **Connect LED strip** again and choose **BJ_LED_M**. Keep the
page visible and MohuanLED disconnected. The first Bluetooth connection can
take about 30 seconds. Disconnect from any previous test page before pairing.

No certificate installation is needed. Only the static interface is publicly
hosted; it needs internet to load. Live text, audio levels and commands go
directly to the PC over the LAN. The PC server still accepts only its configured
subnet. A two-minute, single-use connection link preserves this phone’s identity;
the hosted tab can access only its own device and strips. Connection credentials
stay in browser local storage, outside URLs sent to the host. Clearing site data
or using a private browser session creates a new identity, but unused numbers
can be reused. Bluetooth and
local-network permissions can be changed in Chrome’s site settings.

The hosted interface is available at [Nexalis](https://migokc.github.io/Audio-Router/).
Open it through **Connect LED strip** in your local room so it receives the
connection link for your PC. USB is not required for normal use.
The regular HTTP room continues to work without hosting or internet access.
Older browsers that lack the local-network mixed-content exemption cannot use
the hosted relay; the regular room remains available for visuals.

To prepare the static files without publishing them:

```powershell
.\build_web.ps1
```

Only the six interface assets and `.nojekyll` go into `build/hosted-ui`; no room
settings, identities, Python code or server files are included. Publish that
folder as a static site only after testing and approval. For a separately hosted
copy, set `AUDIO_ROUTER_WEB_URL` before starting Nexalis. The server accepts
cross-origin requests only from that URL’s exact HTTPS origin. An HTTP localhost
URL is allowed for USB development previews; public HTTP origins are rejected.

The integration follows Chrome’s [Local Network Access guide](https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access).
BLE RGB packets use the EEA0 service and EE01 characteristic captured from a
successful MohuanLED session. This is specific to the tested BJ_LED_M protocol,
not general compatibility with every Bluetooth strip.

## How effects reach devices

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <img src="docs/assets/architecture.svg" alt="Audio samples pass through the Qt manager and analysis engine, then through Node to browsers or through controller workers to hardware." width="560">
</picture>

Architecture diagram adapted from [G10hdz’s contribution](https://github.com/Migokc/Audio-Router/pull/1), made with [legibify](https://github.com/G10hdz/legibify).

The manager combines per-track signals and routing in
[`manager_core.py`](manager_core.py). [`audio_core.py`](audio_core.py) handles
track playback and analysis, with callback mixing in [`audio_engine.py`](audio_engine.py).
[`server.mjs`](server.mjs) streams the resulting room state to browsers.
Controller motors and lighting use separate workers in
[`controller_support.py`](controller_support.py). A relayed strip receives its
own routed colors through Node → the phone browser → Bluetooth; it remains a
separate device from the phone.

For development, see [Contributing](CONTRIBUTING.md), the
[setup and testing guide](docs/setup-and-testing.md),
[maintainer notes](docs/maintainer-notes.md), and the
[platform roadmap](docs/multiplatform-roadmap.md).

## Checks

The project uses Python's standard unittest runner and Node's built-in test
runner. Python tests below use fake audio/controller devices. Node integration
tests open local sockets and require the configured LAN address on the host.
If the network changed, set `AUDIO_ROUTER_HOST` and `AUDIO_ROUTER_SUBNET` to the
current private IPv4 address and CIDR subnet before running them. The app itself
detects these automatically.

```powershell
.\.venv\Scripts\python.exe -m compileall -q -x '\.venv|__pycache__|build|dist' .
node --check server.mjs
node --check app.js
.\.venv\Scripts\python.exe -m unittest -v test_setup test_portable test_audio_engine test_audio_features test_transport test_controller test_device_routing test_mach_led test_signals test_beat_detector test_manager
npm test
```

Desktop checks require an interactive Windows desktop:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_gui test_qt_manager test_startup
```

The optional hardware playback check sends silence to a real WASAPI speaker,
mixes six tracks at different sample rates, and reports underflows and alignment:

```powershell
.\.venv\Scripts\python.exe check_audio_playback.py --speaker Realtek --seconds 8
```

To test synthesized bass through the real controller pipeline, including LED
traffic, run this separate hardware check. It sends three seconds of gentle
motor/LED pulses, then stops motors and restores the lighting:

```powershell
.\.venv\Scripts\python.exe check_controller_rumble.py
```

## Build the portable release

On Windows x64, complete source setup, then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_portable.ps1
```

The script bundles Qt and its desktop QML controls, installs pinned build tools, verifies the official Node.js download's
SHA-256 checksum, collects redistribution notices, and creates a single EXE and
`SHA256SUMS.txt` in `dist`. Personal settings and identities are never build inputs.
Build dependencies are separate from normal source-install dependencies.
The build also executes the generated extraction-screen drawing script and
checks that the artwork loads and its wheel animates.

The exact EXE can test its bundled website, MP3 decoder, Qt Quick windows, and controller
subprocess without changing normal settings or sending rumble/LED commands:

```powershell
.\dist\Nexalis-Portable-Windows-x64.exe --smoke-test "$env:TEMP\Nexalis-smoke.json"
```

With build dependencies installed, measure startup using disposable settings
and check that the EXE contains the early loading window:

```powershell
.\.venv\Scripts\python.exe check_startup.py .\dist\Nexalis-Portable-Windows-x64.exe
```

The check opens an isolated room with no effects enabled, measures when its
manager initializes, then stops its own process tree. Settings stay untouched.

The supplied artwork lives in `assets`. To regenerate the resized PNG and
multi-size Windows ICO from replacement source images:

```powershell
.\.venv\Scripts\python.exe prepare_artwork.py path\to\icon.png path\to\loading-wheel.png
```
