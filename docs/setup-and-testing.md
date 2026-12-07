# Setup and testing

Start with the [Windows quickstart](../README.md#quickstart-on-windows). Python 3.12 with Tcl/Tk and Node.js 24 are the versions documented for the Windows setup. Use `py -3.12 -m tkinter` to check that Tk opens a sample window, and `node --version` to check the CLI. The pinned Python requirements target Windows. The example JSON initializes editor and room settings.

## Configure the local network

Run `ipconfig` in PowerShell and find the IPv4 address and subnet mask of the adapter that will host the room. Use that interface's network address and prefix length for the allowlist. For example, with a host at `192.0.2.10` and mask `255.255.255.0`, the network input is `192.0.2.0` and prefix length `24`. These addresses are for documentation. Use your own values locally.

| File | Edit in your working copy |
| --- | --- |
| [`server.mjs`](../server.mjs) | Set `host` to the host IPv4 address and update both arguments to `allowed.addSubnet` that identify the network and prefix. Update the startup log's subnet label to match. |
| [`editor.py`](../editor.py) | Set `SITE_URL` to `http://<host-ip>:8000/`, including the final slash. |
| [`enable-lan.ps1`](../enable-lan.ps1) | Match `localip` and `remoteip` to your interface and subnet. Check the `program` path against `(Get-Command node).Source`. Review the scope before using it. |

If Windows Firewall blocks other devices, run the updated script once from an administrator PowerShell, or use an equivalent inbound rule for that Node executable and TCP port, scoped to the trusted interface and subnet. Open the room from the host first, then from another device. Both should show **LIVE · LOCAL**. The browser displays **WAITING FOR AUDIO** until it receives a signal.

The server is for a trusted LAN. Clients in the allowlisted subnet can view room state and device tags. The room uses plain HTTP. Avoid forwarding port 8000 to the internet or running a public reverse proxy in front of it. Keep the local edits out of contributions.

## Run the checks

From the repository root on Windows:

```powershell
npm run check
node --check app.js
.\.venv\Scripts\python.exe -m compileall -q -x '\.venv|__pycache__' .
.\.venv\Scripts\python.exe -m unittest -v test_audio_engine test_audio_features test_transport test_controller test_device_routing test_mach_led
npm test
```

The Python suites use fake outputs, capture and controller devices where applicable. Node tests cover validation, client identity, routing, reconnection and stale levels. Two integration cases bind sockets to the `host` in `server.mjs`. When testing on your own subnet, also update the address fixtures in the first test of `server.test.mjs` so that they still describe the allowlist. An `EADDRNOTAVAIL` result indicates the bind IP is absent from the host.

Run the GUI checks from an interactive desktop with Tkinter and TkDND available:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_gui
```

On Windows, optionally verify the real playback mixer on a uniquely matched WASAPI device. This check sends silence and reports underflows and alignment.

```powershell
.\.venv\Scripts\python.exe check_audio_playback.py --speaker "<unique-speaker-name-fragment>" --seconds 8
```

For manual QA, run **Test pulse** with two browser clients open. Try a file track targeted to just one client, then reload that client and check that its tag persists. For Android vibration, repeat with a physical phone after opting in. For controller tests, use wired USB PC mode for the supported LEDs and verify the effect stops when playback stops or the device is disconnected.

## Timing and controller controls

The shared transport timeline follows the longest file. **Signal offset** shifts effects relative to playback. A negative offset reads ahead in files, while a positive offset delays the effect. Live capture can only analyze samples it has received. Check the timeline's output and dropout counts if playback is uneven.

Under **Controller options**, use shared settings or assign slots to as many as four sets. Each set can adjust rumble and the range that maps signal strength to LED color.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Editor closes or server never starts | Confirm `website-state.json` exists and `node` is on PATH. Launch `.\.venv\Scripts\python.exe editor.py` from PowerShell to see errors. Check `server-error.log` for a bind error or a busy port. |
| Works on host only | Check both devices are on the same allowed IPv4 subnet, the firewall permits Node, and the Wi-Fi does not isolate clients. Update the bind address if DHCP changed it. |
| Browser is live, but effects are idle | Confirm the track is playing, its **For:** effects and **At:** destinations match this device, and global color mode is enabled. Try **Test pulse** first. |
| File decoding fails | Try a WAV file and verify FFmpeg is on PATH for MP3. Other playable formats are determined by SoundFile. |
| **Realtime** fails | Select the matching Windows WASAPI output in **Spk 1**. Check that it is playing sound and that PyAudioWPatch was installed from the Windows lock. |
| Phone does not vibrate | Use a supported device/browser, enable vibration, keep the room visible and confirm bass/volume passes the threshold. On iOS Safari use the visual effects. |
| Rumble works but LEDs do not | Check the controller model and USB PC mode. Close competing controller utilities before reconnecting. XInput covers rumble and does not establish LED support. |
