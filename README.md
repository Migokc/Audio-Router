# Audio Router

A Windows audio player and LAN website for synchronized colors, phone vibration,
and controller effects. A Python desktop editor controls the room; Node.js serves
the website and sends live updates to connected devices.

## Setup

### Portable EXE

Download **AudioRouter-Portable-Windows-x64.exe** from
[GitHub Releases](https://github.com/Migokc/Audio-Router/releases/latest) and run it
on Windows 10/11 x64. Python, Node.js, and FFmpeg do not need to be installed.
The first launch unpacks the bundled runtime and can take a little longer.

Settings, device identities, and logs are saved in **`%APPDATA%\AudioRouter`**
(`AppData\Roaming\AudioRouter`). Updating or moving the EXE preserves these files.
The bundled Node.js runtime is cached in `%LOCALAPPDATA%\AudioRouter`.
Third-party redistribution notices are available in the settings folder's
`licenses` directory. Binaries are distributed through Releases; the source
branch contains the app and build recipe.

If Windows asks about network access, allow access on the local network where
you want to use the room. The server itself accepts only the detected LAN subnet.

### Run from source

Extract the downloaded ZIP first. Install **64-bit Python 3.12** with pip, venv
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
initial settings only if missing, validates startup, and opens the editor. It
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

## Use

- Load files into tracks and choose the speaker in **Spk 1**. **Realtime** instead
  analyzes that speaker's live output. **(analysis only)** keeps file effects
  without playing an additional audible copy.
- **For:** chooses color, phone vibration, and controller rumble. **At:** chooses
  the devices affected. Browser devices can edit their own tags on the website;
  controllers receive tags such as `c1` and `c2`.
- Set the main 0% and 100% colors, or enable **Custom colors** on a track.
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

## Checks

The project uses Python's standard unittest runner and Node's built-in test
runner. Python tests below use fake audio/controller devices. Node integration
tests open local sockets and require the configured LAN address on the host.

```powershell
.\.venv\Scripts\python.exe -m compileall -q -x '\.venv|__pycache__|build|dist' .
node --check server.mjs
node --check app.js
.\.venv\Scripts\python.exe -m unittest -v test_setup test_portable test_audio_engine test_audio_features test_transport test_controller test_device_routing test_mach_led
node --test server.test.mjs device_registry.test.mjs
```

Desktop checks require an interactive Windows desktop:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_gui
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

The script installs pinned build tools, verifies the official Node.js download's
SHA-256 checksum, collects redistribution notices, and creates a single EXE and
`SHA256SUMS.txt` in `dist`. Personal settings and identities are never build inputs.
Build dependencies are separate from normal source-install dependencies.

The exact EXE can test its bundled website, MP3 decoder, GUI assets, and controller
subprocess without changing normal settings or sending rumble/LED commands:

```powershell
.\dist\AudioRouter-Portable-Windows-x64.exe --smoke-test "$env:TEMP\AudioRouter-smoke.json"
```
