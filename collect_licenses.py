"""Build-time collection of the exact bundled packages' redistribution notices."""
from importlib import metadata
from pathlib import Path
import shutil
import sys


def main():
    destination = Path('build/licenses')
    destination.mkdir(parents=True, exist_ok=True)
    packages = ('numpy', 'scipy', 'cffi', 'pycparser', 'sounddevice', 'soundfile', 'hidapi', 'PyAudioWPatch', 'PySide6-Essentials', 'PySide6-Addons', 'shiboken6', 'pydub', 'typing_extensions', 'pyinstaller')
    summary = ['Audio Router bundled third-party components', '',
        'These notices cover redistributed components; they do not relicense Audio Router.',
        'Python: https://www.python.org/ - PSF license; see Python-LICENSE.txt.',
        'Node.js: https://nodejs.org/ - MIT and bundled third-party licenses; see Node-LICENSE.txt.',
        'PySide6/Qt: https://www.qt.io/qt-for-python/ - see the bundled Qt and Shiboken license notices.',
        'Corresponding Qt/PySide sources at the versions listed below:',
        'https://code.qt.io/cgit/pyside/pyside-setup.git/ and https://code.qt.io/cgit/qt/qtbase.git/',
        'https://code.qt.io/cgit/qt/qtdeclarative.git/ and https://code.qt.io/cgit/qt/qtshadertools.git/',
        'SoundFile includes libsndfile (LGPL) and its codec libraries. Corresponding sources:',
        'https://github.com/libsndfile/libsndfile and https://pypi.org/project/soundfile/.',
        'The application source and build recipe allow rebuilding with modified library versions.', '']
    for name in packages:
        distribution = metadata.distribution(name)
        summary.append(f'{name} {distribution.version}: https://pypi.org/project/{name}/')
        for file in distribution.files or []:
            if any(part.lower().startswith(('license', 'copying', 'copyright')) for part in file.parts):
                source = Path(distribution.locate_file(file))
                if source.is_file():
                    target = destination / name / str(file).replace('../', '').replace('..\\', '')
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    shutil.copyfile(Path(sys.base_prefix) / 'LICENSE.txt', destination / 'Python-LICENSE.txt')
    for name in ('tcl8.6', 'tk8.6'):
        license_file = Path(sys.base_prefix) / 'tcl' / name / 'license.terms'
        if license_file.exists():
            shutil.copyfile(license_file, destination / f'{name}-license.terms')
    (destination / 'THIRD-PARTY-NOTICES.txt').write_text('\n'.join(summary), encoding='utf-8')


if __name__ == '__main__':
    main()
