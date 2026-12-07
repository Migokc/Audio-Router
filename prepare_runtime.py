"""Compress the verified Node runtime for one-time expansion in its cache."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


def prepare(root=Path(__file__).parent):
    directory = root / 'build' / 'runtime'
    source = directory / 'node.exe'
    digest = sha256(source.read_bytes()).hexdigest()
    archive, checksum = directory / 'node-runtime.zip', directory / 'node-runtime.sha256'
    if archive.exists() and checksum.exists() and checksum.read_text().strip() == digest:
        with ZipFile(archive) as zipped:
            if zipped.testzip() is None: return
    info = ZipInfo('node.exe', date_time=(2020, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED, compresslevel=9) as zipped:
        zipped.writestr(info, source.read_bytes(), compresslevel=9)
    checksum.write_text(digest + '\n', encoding='ascii')


if __name__ == '__main__': prepare()
