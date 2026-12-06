# Audio Router

A Windows audio player and LAN website for synchronized colors, phone vibration,
and controller effects. A Python desktop editor controls the room; Node.js serves
the website and sends live updates to connected devices.

## Setup

Requires Windows, Python 3.12 with Tkinter, and Node.js 24. Install FFmpeg and put
it on PATH to play MP3 files. Other supported audio formats use SoundFile.

Run these commands in PowerShell from the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item website-state.example.json website-state.json
.\'Open Editor.cmd'
```

Copy the example only on first setup. The editor saves subsequent changes to
`website-state.json`, which is excluded from Git. The editor starts the Node.js
server automatically. Node.js requires no npm dependencies.

## Local network

This checkout binds to `192.168.0.243:8000` and allows only `192.168.0.0/24`.
For another host or subnet, update `server.mjs`, `editor.py`, and
`enable-lan.ps1` together. The network integration tests also use this address.

Run `enable-lan.ps1` from an administrator PowerShell once to allow the scoped
Windows Firewall rule. On devices connected to that network, open
`http://192.168.0.243:8000/`.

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

Rumble uses Windows XInput. LED sync supports Machenike G5 Pro USB PC-mode vendor
interfaces (`2345:E00B`); it does not provide generic RGB support for all XInput
controllers. The active LED transport uses per-device lighting commands only.
Vendor DLLs, firmware, audio files, and device identities are not included.

Phone vibration requires browser support and opting in on each device. Browser
support varies; keep the page visible for live effects.

## Checks

The project uses Python's standard unittest runner and Node's built-in test
runner. Python tests below use fake audio/controller devices. Node integration
tests open local sockets and require the configured LAN address on the host.

```powershell
.\.venv\Scripts\python.exe -m compileall -q -x '\.venv|__pycache__' .
node --check server.mjs
node --check app.js
.\.venv\Scripts\python.exe -m unittest -v test_audio_engine test_audio_features test_transport test_controller test_device_routing test_mach_led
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
