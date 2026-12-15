"""Normal startup plus a noninteractive test of the exact packaged artifact."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import urllib.request

from app_runtime import DATA_DIR, RESOURCE_DIR, initialize_data, node_executable, server_environment, detect_network


def smoke_test(report_path):
    from early_feedback import feedback
    early_loading = feedback.is_alive()
    import numpy as np
    import soundfile as sf
    import sounddevice as sd
    import hid
    import pyaudiowpatch
    from audio_core import Player
    from controller_support import ControllerBridge, DEFAULT_CONTROLLER
    from unittest.mock import patch
    result = {'frozen': bool(getattr(sys, 'frozen', False)), 'python': sys.version.split()[0]}
    result['early_loading_window'] = early_loading
    if result['frozen'] and not early_loading:
        raise RuntimeError('The pre-extraction loading window did not start')
    result['settings_in_roaming'] = DATA_DIR.parent == Path(os.environ.get('APPDATA', '')) and DATA_DIR.name in ('Nexalis', 'AudioRouter') if result['frozen'] else None
    process = bridge = app = qt_bridge = engine = boot = None
    with TemporaryDirectory(prefix='Nexalis smoke ') as directory:
        root = Path(directory)
        state = initialize_data(root)
        try:
            host, subnet = detect_network()
            result['lan_discovery'] = bool(host and subnet)
            node = node_executable(root)
            version = subprocess.run([str(node), '--version'], capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            result['bundled_node'] = version.stdout.strip()
            process = subprocess.Popen([str(node), str(RESOURCE_DIR / 'server.mjs')], cwd=root,
                env=server_environment(root, '127.0.0.1', '127.0.0.1/32', 0), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            deadline = time.monotonic() + 15
            while not (root / '.server-ready.json').exists():
                if process.poll() is not None:
                    raise RuntimeError(process.stderr.read().decode(errors='replace'))
                if time.monotonic() > deadline:
                    raise RuntimeError('Bundled website did not start')
                threading.Event().wait(0.05)
            ready = json.loads((root / '.server-ready.json').read_text())
            url = f'http://127.0.0.1:{ready["port"]}/'
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=3) as response:
                assert b'device-tag' in response.read()
            with opener.open(url + 'state', timeout=3) as response:
                assert json.load(response)['text'] == 'Hello World!'
            result['website'] = True
            for asset in ('strip_relay.mjs', 'room_client.mjs'):
                with opener.open(url + asset, timeout=3) as response:
                    assert response.status == 200
            with opener.open(url + 'health', timeout=3) as response:
                health = json.load(response)
                assert health['stripRelay'] == 2 and health['signalControls'] == 1
            result['hosted_relay_assets'] = True
            mp3 = root / 'decoder.mp3'
            sf.write(mp3, np.sin(np.arange(4800) * 0.05).astype('float32') * 0.1, 48000, format='MP3')
            player = Player(lambda _: None)
            player.load(str(mp3))
            assert len(player._audio) > 4000
            result['mp3_without_ffmpeg'] = True
            from audio_engine import resample_poly
            from audio_features import measure_features
            converted = resample_poly(np.ones((441, 2), dtype='float32'), 160, 147, axis=0)
            assert len(converted) == 480
            assert measure_features(converted, 48000)[0] > 0
            result['resampling_and_analysis'] = True
            os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
            os.environ.setdefault('QT_QPA_FONTDIR', str(Path(os.environ['SystemRoot']) / 'Fonts'))
            from types import SimpleNamespace
            from PySide6.QtCore import QCoreApplication, QEvent
            from manager_core import Manager
            from startup import create_shell, Bootstrap
            dummy_bridge = SimpleNamespace(process=None, led_connected=False, led_indices=[], status='Smoke check', close=lambda: None)
            dummy_catalog = SimpleNamespace(devices=[], known=[], refresh=lambda *_: False)
            app = create_shell()
            def build_core(report):
                return Manager(root / 'qt-manager', audio_devices=[], bridge=dummy_bridge, catalog=dummy_catalog,
                    network=('127.0.0.1', '127.0.0.1/32'), run_server=False, run_hardware=False, progress=report)
            boot = Bootstrap(build_core)
            assert boot.screen.window.property('artworkReady')
            boot.begin()
            deadline = time.monotonic() + 15
            while boot.bridge is None and not boot.failure:
                app.processEvents()
                if time.monotonic() > deadline: raise RuntimeError('Startup screen did not open the manager')
                threading.Event().wait(0.005)
            if boot.failure: raise RuntimeError(boot.failure)
            core, engine, qt_bridge = boot.core, boot.manager_engine, boot.bridge
            assert not app.windowIcon().isNull()
            result['app_icon'] = True
            result['animated_loading_window'] = True
            window = engine.rootObjects()[0]
            window.setWidth(800); window.setHeight(600); app.processEvents()
            assert window.width() == 800 and window.minimumWidth() <= 480
            track = core.tracks[0]
            qt_bridge._tracks[track.id].setValue('signals.color', 'beat')
            qt_bridge.setValue('reactive.color_smoothing_ms', 0)
            qt_bridge.setValue('reactive.gain_stabilizer', True)
            engine.globalObject().setProperty('testUi', engine.newQObject(window))
            engine.globalObject().setProperty('testTrack', engine.newQObject(qt_bridge._tracks[track.id]))
            settings = engine.evaluate('testUi.openTrackSettings(testTrack)')
            assert not settings.isError(), settings.toString()
            settings_window = settings.toQObject()
            settings_window.close(); app.processEvents()
            assert not settings_window.isVisible() and core.find(track.id) is track
            saved = json.loads(core.state_path.read_text(encoding='utf-8'))
            assert saved['track_signals'][0]['color'] == 'beat'
            assert saved['reactive']['gain_stabilizer'] and saved['reactive']['color_smoothing_ms'] == 0
            result['track_signal_controls'] = True
            result['qt_quick_manager'] = True
            result['independent_track_settings'] = True
            result['small_window_layout'] = True
            boot.screen.finish()
            qt_bridge.shutdown(); qt_bridge = None
            window.setVisible(False)
            engine.deleteLater(); QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            engine = None
            boot.deleteLater(); QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            boot = None
            bridge = ControllerBridge(root / 'lighting.json')
            config = {**DEFAULT_CONTROLLER, 'rumble_enabled': True, 'led_enabled': True}
            bridge.start(config)
            deadline = time.monotonic() + 15
            while 'XInput connected:' not in bridge.status or 'LED interfaces connected' not in bridge.status:
                # Empty device assignment performs discovery, never motor writes.
                bridge.update({'playing': False}, config, '#000000', '#ffffff', 0, device_metrics={})
                if bridge.process.exitcode is not None:
                    raise RuntimeError(f'Controller worker failed: {bridge.status}')
                if time.monotonic() > deadline:
                    raise RuntimeError(f'Controller worker startup timeout: {bridge.status}')
                threading.Event().wait(0.05)
            result['frozen_controller_worker'] = True
            result['separate_led_worker'] = True
            result['native_audio_and_hid_imports'] = True
            result['ok'] = True
        except Exception as error:
            result['ok'] = False
            result['error'] = repr(error)
        finally:
            if qt_bridge:
                qt_bridge.shutdown()
            if boot:
                boot.screen.finish()
                boot.deleteLater()
            if engine:
                engine.deleteLater()
            if bridge:
                bridge.close()
            if process:
                process.terminate()
                process.wait(timeout=5)
                process.stderr.close()
    Path(report_path).write_text(json.dumps(result, indent=2), encoding='utf-8')
    return 0 if result.get('ok') else 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--smoke-test':
        try:
            code = smoke_test(sys.argv[2])
        except Exception as error:
            Path(sys.argv[2]).write_text(json.dumps({'ok': False, 'error': repr(error)}), encoding='utf-8')
            code = 1
        raise SystemExit(code)
    try:
        from startup import run_manager
        raise SystemExit(run_manager())
    except Exception:
        from early_feedback import feedback
        feedback.close()
        import traceback
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        error_file = DATA_DIR / 'startup-error.log'
        error_file.write_text(traceback.format_exc(), encoding='utf-8')
        if os.name == 'nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f'See the error details in:\n{error_file}', 'Nexalis could not start', 0x10)
        raise SystemExit(1)
