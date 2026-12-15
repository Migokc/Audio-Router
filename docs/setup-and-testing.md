# Setup and testing

For normal use, download the Windows x64 EXE from
[Releases](https://github.com/Migokc/Audio-Router/releases/latest). No separate
Python, Node.js or FFmpeg installation is needed. Settings live in
`%APPDATA%\Nexalis`; the Node runtime cache lives in `%LOCALAPPDATA%\Nexalis`.

Existing installations keep their original `AudioRouter` folders when upgrading.

For source development, use 64-bit Python 3.12 with pip, venv and Tkinter from the
standard Windows installer, plus Node.js 20+ (24 recommended). Extract the source
ZIP, open PowerShell in its folder and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
```

Append `-NoLaunch` to install and validate without opening the manager. Setup
checks prerequisites and installs the pinned requirements. It reports the first
failure; it does not install Python or Node. MP3 decoding uses bundled libsndfile
through SoundFile, without an external FFmpeg install. Later, use `Open Editor.cmd`
or `.\.venv\Scripts\python.exe manager_launcher.py`. Source settings stay in the
project folder and must not be committed. See [README setup](../README.md#setup).

## Configure the local network

The manager detects its private IPv4 address/subnet and passes them to Node.
Open the URL shown by the manager on another device in that subnet. Do not edit
IP addresses in source files or test fixtures. Restart the app after changing
networks. If needed, run `enable-lan.ps1` once from administrator PowerShell;
`-Port 8001` selects a different port for the firewall rule.

For standalone server development and Node tests, override the development
defaults explicitly. This loopback profile needs no LAN address or firewall rule:

```powershell
$env:AUDIO_ROUTER_HOST = '127.0.0.1'
$env:AUDIO_ROUTER_SUBNET = '127.0.0.0/8'
npm test
```

These variables apply to the current shell; remove them before other manual
server tests if needed. The regular room uses HTTP and restricts access by subnet.
Keep it on a trusted network; do not expose the room with internet port forwarding.
The optional hosted HTTPS interface connects directly to the PC over the LAN.
Only static assets are hosted; do not publish settings, identities or connection
links. Follow [phone-relayed LED setup](../README.md#phone-relayed-led-strips).

## Run the checks

From the repository root, after source setup:

```powershell
.\.venv\Scripts\python.exe -m compileall -q -x '\.venv|__pycache__|build|dist' .
npm run check
node --check app.js
.\.venv\Scripts\python.exe -m unittest -v test_setup test_portable test_audio_engine test_audio_features test_transport test_controller test_device_routing test_mach_led test_signals test_beat_detector test_manager
$env:AUDIO_ROUTER_HOST = '127.0.0.1'
$env:AUDIO_ROUTER_SUBNET = '127.0.0.0/8'
npm test
```

Python checks use fake audio/controller devices. Node integration tests open
local sockets. `EADDRNOTAVAIL` means the configured bind address is absent from
the host; use the loopback profile above rather than changing test fixtures.

Desktop checks require an interactive Windows desktop:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_gui test_qt_manager test_startup
```

Optional physical checks are separate. Playback sends silence to a real WASAPI
speaker; the controller check sends gentle motor/LED pulses, stops motors and
restores lighting. Run them only with the intended hardware available:

```powershell
.\.venv\Scripts\python.exe check_audio_playback.py --speaker '<unique-speaker-name-fragment>' --seconds 8
.\.venv\Scripts\python.exe check_controller_rumble.py
```

## Manual acceptance

1. Drop a file onto a tile or click its file label. Select **Spk**, then Play.
   Use **(analysis only)** to avoid an additional audible copy. The gear opens
   track settings; closing that window must retain the track and playback.
2. In track settings choose **For:** effects, **At:** destinations and independent
   Volume/Bass/Beat inputs. Tuning must work with custom colors both off and on.
   Verify the three browser meters and return to idle after stopping.
3. Open a second browser; edit its tag and reconnect. Confirm identity persists
   and an offline numeric tag can be reclaimed. Check a device excluded by **At:**
   does not receive that track's effects.
4. On a supported physical phone, opt into vibration and keep the page visible.
   Test controllers separately for rumble and LEDs. Supported G5 Pro lighting
   includes USB PC mode and its 2.4 GHz dongle, not arbitrary XInput RGB devices.
5. For BJ_LED_M, use the hosted Android Chrome interface and keep MohuanLED
   disconnected. Verify the strip has its own **L** tag, the phone still renders,
   and routing/threshold changes affect only the selected destination.

The longest file sets the shared timeline. Negative signal offset anticipates
file effects; positive offset delays them. Realtime capture cannot anticipate
samples it has not received. Check output/dropout counts when audio is uneven.
Test color/vibration smoothing and the optional gain stabilizer separately from
**Master volume** and per-track **Volume**. Under **Controller options**, verify shared and separate controller
sets. **LED stips** controls the strip's response range independently.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing `.venv\Scripts\pythonw.exe` | Run Setup and fix its first prerequisite error. A copied virtual environment may need replacing. |
| Manager or server fails | Run `manager_launcher.py` in PowerShell; inspect the startup/footer status and `server-error.log` in the data folder. |
| Host works, another device does not | Same subnet, scoped firewall rule, and no Wi-Fi client isolation; use the manager's displayed URL. |
| Live page, idle effects | Playback, **For:**, **At:**, selected signal, thresholds and room color settings; try **Test pulse**. |
| Realtime is idle | Choose the active WASAPI output under **Spk** and ensure it is playing. |
| File will not decode | Try a known WAV; confirm pinned SoundFile installed through Setup. FFmpeg is not required. |
| Phone will not vibrate | Browser support, opt-in, page visibility, thresholds and routing; test on physical hardware. |
| Rumble works, LEDs do not | Supported model/USB or dongle mode, competing controller utilities, and per-controller routing; XInput alone provides no RGB protocol. |
