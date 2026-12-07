"""Resize supplied artwork and write a Windows ICO with multiple PNG sizes.

Usage: python prepare_artwork.py path/to/icon.png path/to/loading-wheel.png
Uses the existing Qt dependency; no additional image tools are required.
"""
from pathlib import Path
import argparse
import shutil
import struct
from PySide6.QtCore import Qt, QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage


def prepare(icon_path, wheel_path, destination=Path(__file__).parent / 'assets'):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    icon, wheel = QImage(str(icon_path)), QImage(str(wheel_path))
    if icon.isNull() or wheel.isNull():
        raise ValueError('Both supplied files must be readable images.')
    for source, name in ((icon_path, 'icon-source.png'), (wheel_path, 'loading-wheel.png')):
        if Path(source).resolve() != (destination / name).resolve():
            shutil.copyfile(source, destination / name)
    def square(size):
        scaled = icon.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        image = QImage(size, size, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        from PySide6.QtGui import QPainter
        painter = QPainter(image)
        painter.drawImage((size-scaled.width())//2, (size-scaled.height())//2, scaled)
        painter.end()
        return image
    if not square(512).save(str(destination / 'icon.png')):
        raise OSError('Could not save the resized icon.')
    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
    entries, images = [], []
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        if not square(size).save(buffer, 'PNG'):
            raise OSError('Could not encode the Windows icon.')
        encoded = bytes(data)
        entries.append(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(encoded), offset))
        images.append(encoded)
        offset += len(encoded)
    (destination / 'AudioRouter.ico').write_bytes(struct.pack('<HHH', 0, 1, len(sizes)) + b''.join(entries + images))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('icon')
    parser.add_argument('wheel')
    args = parser.parse_args()
    prepare(args.icon, args.wheel)
