"""Measure an exact EXE's startup using disposable settings and no effects.

Requires the build tools. --baseline allows an older EXE without early feedback.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from PyInstaller.archive.readers import CArchiveReader


def inspect_package(path):
    archive = CArchiveReader(str(path))
    return {'early_loading_screen': any(entry[-1] == 'l' for entry in archive.toc.values()),
            'extracted_files': sum(entry[-1] in ('b', 'x') for entry in archive.toc.values()),
            'unpacked_bytes': sum(entry[2] for entry in archive.toc.values()),
            'exe_bytes': path.stat().st_size}


def measure(path, native=False, hold=0, start_delay=0):
    build = (Path(__file__).parent / 'build').resolve()
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='startup-check-', dir=build, ignore_cleanup_errors=True) as folder:
        root = Path(folder).resolve()
        assert root.is_relative_to(build)
        temporary = root / 'temp'
        temporary.mkdir()
        env = {**os.environ, 'APPDATA': str(root / 'roaming'), 'LOCALAPPDATA': str(root / 'cache'),
               'TEMP': str(temporary), 'TMP': str(temporary), 'QT_QPA_PLATFORM': 'offscreen',
               'QT_QPA_FONTDIR': str(Path(os.environ['SystemRoot']) / 'Fonts')}
        ready = root / 'roaming' / 'AudioRouter' / '.editor.pid'
        if native: env.pop('QT_QPA_PLATFORM', None)
        if start_delay: time.sleep(start_delay)
        started = time.perf_counter()
        process = subprocess.Popen([str(path)], env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            while not ready.exists():
                if process.poll() is not None: raise RuntimeError(f'EXE exited before opening: {process.returncode}')
                if time.perf_counter() - started > 45: raise TimeoutError('Manager did not initialize within 45 seconds')
                time.sleep(0.02)
            elapsed = round(time.perf_counter() - started, 3)
            if hold:
                print(f'Manager ready in {elapsed}s; holding test window for inspection.', flush=True)
                time.sleep(hold)
            return elapsed
        finally:
            server_pid = root / 'roaming' / 'AudioRouter' / '.server.pid'
            if server_pid.exists():
                pid = int(server_pid.read_text())
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            if process.poll() is None:
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW, check=True)
            process.wait(timeout=5)
            # Allow native DLL handles to close before removing our test folder.
            time.sleep(0.25)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--baseline', action='store_true')
    parser.add_argument('--native', action='store_true', help='Use native Windows rendering for visual inspection')
    parser.add_argument('--hold', type=int, choices=range(0, 61), default=0, help='Keep the isolated manager open for this many seconds')
    parser.add_argument('--start-delay', type=int, choices=range(0, 21), default=0)
    args = parser.parse_args()
    path = args.exe.resolve(strict=True)
    report = inspect_package(path)
    report['manager_ready_seconds'] = measure(path, args.native, args.hold, args.start_delay)
    print(json.dumps(report, indent=2))
    if not args.baseline and not report['early_loading_screen']:
        raise SystemExit('FAIL: no loading screen can appear during EXE extraction')
