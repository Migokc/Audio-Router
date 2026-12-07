# Build with build_portable.ps1; runtime downloads stay in ignored build/.
from pathlib import Path
import subprocess
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH)
sys.path.insert(0, str(root))
from build_splash import BootSplash
for preparation in ('prepare_runtime.py', 'prepare_boot_splash.py'):
    subprocess.run([sys.executable, str(root / preparation)], cwd=root, check=True)
datas = [(str(root / name), '.') for name in (
    'server.mjs', 'device_registry.mjs', 'index.html', 'style.css', 'app.js',
    'reactive.mjs', 'strip_relay.mjs', 'room_client.mjs', 'hosted_access.mjs', 'website-state.example.json')]
datas += [(str(root / 'build/runtime' / name), 'runtime') for name in ('node-runtime.zip', 'node-runtime.sha256')]
datas += [(str(root / 'build/licenses'), 'licenses')]
datas += [(str(root / 'qml'), 'qml')]
datas += [(str(root / 'assets'), 'assets')]
binaries = collect_dynamic_libs('pyaudiowpatch')
for package in ('numpy', 'scipy', 'cffi', 'sounddevice', 'soundfile', 'hidapi', 'PyAudioWPatch', 'PySide6-Essentials', 'PySide6-Addons', 'shiboken6'):
    datas += copy_metadata(package)

a = Analysis([str(root / 'portable.py')], pathex=[str(root)], binaries=binaries,
    datas=datas, hiddenimports=['hid', 'pyaudiowpatch', 'sounddevice', 'pyi_splash'], hookspath=[str(root / 'build_hooks')],
    excludes=['matplotlib', 'IPython', 'pytest', 'tkinter', 'tkinterdnd2', 'editor', 'audio_player', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineQuick', 'PySide6.QtWebEngineWidgets', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets'], noarchive=False)
# This UI uses the software renderer and Basic style. Keep the matching
# runtime; discard unused native styles, PDF and the OpenGL fallback image.
unused = ('opengl32sw.dll', 'qpdf.dll', 'qt6pdf.dll')
styles = ('fusion', 'imagine', 'material', 'universal', 'fluentwinui3', 'windows')
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in unused
              and not any(Path(entry[0]).name.lower().startswith('qt6quickcontrols2' + style) for style in styles)]
splash = BootSplash(root, a.binaries, a.datas)
subprocess.run([sys.executable, str(root / 'check_boot_splash.py')], cwd=root, check=True)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, splash, a.binaries, a.datas, splash.binaries, [],
    name='AudioRouter-Portable-Windows-x64', debug=False,
    icon=str(root / 'assets' / 'AudioRouter.ico'),
    strip=False, upx=False, console=False, disable_windowed_traceback=False)
