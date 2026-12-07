# Audio Router

English · [Español](README.es.md)

Audio Router turns music into live colors and optional haptics across devices on a local network. Use the Windows editor to play audio files or analyze a speaker's live output. Open the room in a browser to follow the effects while the sound plays on the host's speakers.

## Try it

- Put a screen next to the speakers and let color follow volume or bass.
- Route one track to a display and another to phone vibration, using device tags to tell screens apart.
- Rehearse a cue with **Play All**, then adjust the effect timing with **Signal offset**.
- Experiment with rumble on a Windows XInput controller or LED sync on a compatible Machenike G5 Pro.

## Browser demo

![Recording of a connected room changing color and showing volume and bass levels as a track plays.](docs/assets/live-room.gif)

Recorded with Playwright on loopback. The desktop editor analyzed a generated WAV in **(analysis only)** mode and sent live effects to the browser.

## Quickstart on Windows

You'll need 64-bit Python 3.12 with Tkinter, Node.js 24, and a trusted local IPv4 network. Install FFmpeg on PATH if you want to play MP3 files. The Node server uses built-in modules and needs no npm install.

```powershell
git clone https://github.com/Migokc/Audio-Router.git
cd Audio-Router
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
if (-not (Test-Path website-state.json)) { Copy-Item website-state.example.json website-state.json }
```

1. [Configure the server, editor and firewall for your IPv4 address](docs/setup-and-testing.md#configure-the-local-network). The checked-out defaults are tied to the original setup.
2. Run `.\'Open Editor.cmd'` in PowerShell. The editor starts the web server when needed.
3. From a device on the same network, open `http://<host-ip>:8000/`. Save a label in **Device tag** if you want to select this browser individually.
4. Click **Test pulse** in the editor for a three-second preview without sound. Then load a WAV file, choose **Spk 1** for sound, select effects under **For:**, select destinations under **At:** and click **Play All**. On a compatible phone, tap **Enable vibration** and keep the page visible.

Use **Realtime** to analyze the selected Windows WASAPI output. Select **(analysis only)** for a file track when you want its effects without playing another audible copy. Tracks can use custom palettes. Tracks aimed at the same display blend by signal strength.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <img src="docs/assets/architecture.svg" width="560" alt="The desktop editor sends routed levels to Node through a local JSON file and to a separate controller process. Node streams updates to browsers via SSE.">
</picture>

1. [`audio_player.py`](audio_player.py) loads files or reads speaker loopback. [`audio_engine.py`](audio_engine.py) mixes file tracks on each output, and [`audio_features.py`](audio_features.py) measures the signal.
2. `AudioRoom.tick_audio` in [`editor.py`](editor.py) routes effects by destination and atomically publishes `.audio-state.json`. It also sends updates to the controller worker when enabled.
3. [`server.mjs`](server.mjs) validates local state and sends levels, colors and settings through Server-Sent Events. [`app.js`](app.js) renders the room and requests vibration on supported devices. Audio playback stays on the host.

## Compatibility on this branch

| Platform or device | What the code supports |
| --- | --- |
| Windows x64 host | Setup target for the Node server, Tkinter editor, file playback and WASAPI loopback. |
| Linux and macOS host | Node and the file-audio stack are candidates for validation. The full desktop setup, live capture and hardware effects are not supported targets on this branch. |
| Windows, Linux and macOS browsers | Browser visuals use HTML, CSS and SSE. This review exercised Chromium on macOS with loopback. |
| Android browser | Visuals in a modern browser with SSE. Vibration is conditional on browser and hardware support and user opt-in. Physical-device checks remain pending. |
| iPhone and iPad browsers | Visuals are the target. Safari on iOS does not expose the app's vibration API. Physical-device checks remain pending. |
| Windows XInput controller | Rumble through XInput. LED sync is specific to Machenike G5 Pro USB PC-mode vendor interfaces (`2345:E00B`). |

See [setup, tests and troubleshooting](docs/setup-and-testing.md) and the [contribution guide](CONTRIBUTING.md).

## Credits

Created and maintained by [Migokc](https://github.com/Migokc). Architecture diagram prepared with [legibify](https://github.com/G10hdz/legibify).

The repository currently has no license file.
