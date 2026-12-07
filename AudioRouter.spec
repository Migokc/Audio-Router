# Build with build_portable.ps1; runtime downloads stay in ignored build/.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH)
datas = [(str(root / name), '.') for name in (
    'server.mjs', 'device_registry.mjs', 'index.html', 'style.css', 'app.js',
    'reactive.mjs', 'strip_relay.mjs', 'room_client.mjs', 'hosted_access.mjs', 'website-state.example.json')]
datas += [(str(root / 'build/runtime/node.exe'), 'runtime'), (str(root / 'build/licenses'), 'licenses')]
datas += collect_data_files('tkinterdnd2')
binaries = collect_dynamic_libs('pyaudiowpatch')
for package in ('numpy', 'scipy', 'cffi', 'sounddevice', 'soundfile', 'hidapi', 'PyAudioWPatch', 'tkinterdnd2'):
    datas += copy_metadata(package)

a = Analysis([str(root / 'portable.py')], pathex=[str(root)], binaries=binaries,
    datas=datas, hiddenimports=['hid', 'pyaudiowpatch', 'tkinterdnd2'],
    excludes=['matplotlib', 'IPython', 'pytest'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
    name='AudioRouter-Portable-Windows-x64', debug=False,
    strip=False, upx=False, console=False, disable_windowed_traceback=False)
