"""Resources, portable storage, and local-network discovery."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from zipfile import ZipFile
from functools import lru_cache

RESOURCE_DIR = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, 'frozen', False))


def storage_directory(frozen, environment=None):
    environment = os.environ if environment is None else environment
    if not frozen:
        return RESOURCE_DIR
    roaming = Path(environment.get('APPDATA', str(Path.home() / 'AppData/Roaming')))
    # Keep one registry, settings file and server identity when upgrading in place.
    legacy = roaming / 'AudioRouter'
    current = roaming / 'Nexalis'
    if (legacy / 'website-state.json').is_file() and not (current / 'website-state.json').is_file():
        return legacy
    return current


DATA_DIR = storage_directory(FROZEN)


def initialize_data(directory=DATA_DIR):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / 'website-state.json'
    if not state.exists():
        # Exclusive creation preserves a concurrent first launch's settings.
        try:
            with state.open('x', encoding='utf-8') as output:
                output.write((RESOURCE_DIR / 'website-state.example.json').read_text(encoding='utf-8'))
        except FileExistsError:
            pass
    if FROZEN and (RESOURCE_DIR / 'licenses').is_dir():
        shutil.copytree(RESOURCE_DIR / 'licenses', directory / 'licenses', dirs_exist_ok=True)
    return state


def instance_id(directory):
    return hashlib.sha256(Path(directory).resolve().as_posix().lower().encode()).hexdigest()[:24]


def node_executable(directory=DATA_DIR):
    if not FROZEN:
        node = shutil.which('node')
        if not node:
            raise OSError('Node.js is missing. Run Setup.ps1, or download the portable EXE.')
        return Path(node)
    archive = RESOURCE_DIR / 'runtime' / 'node-runtime.zip'
    bundled = RESOURCE_DIR / 'runtime' / 'node.exe'
    if archive.exists():
        digest = (RESOURCE_DIR / 'runtime' / 'node-runtime.sha256').read_text(encoding='ascii').strip()
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise OSError('The bundled runtime checksum is invalid.')
        expected = bytes.fromhex(digest)
    else:
        expected = hashlib.sha256(bundled.read_bytes()).digest()
    cache_root = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / DATA_DIR.name if Path(directory) == DATA_DIR else Path(directory)
    cached = cache_root / 'runtime' / expected.hex()[:16] / 'node.exe'
    cached.parent.mkdir(parents=True, exist_ok=True)
    if not cached.exists() or hashlib.sha256(cached.read_bytes()).digest() != expected:
        temporary = cached.with_name(f'node.{os.getpid()}.tmp')
        try:
            if archive.exists():
                with ZipFile(archive) as zipped:
                    entry = zipped.getinfo('node.exe')
                    if entry.file_size > 256 * 1024 * 1024:
                        raise OSError('The bundled runtime is too large.')
                    with zipped.open(entry) as source, temporary.open('wb') as output:
                        shutil.copyfileobj(source, output)
            else:
                shutil.copyfile(bundled, temporary)
            if hashlib.sha256(temporary.read_bytes()).digest() != expected:
                raise OSError('The bundled runtime failed its integrity check.')
            os.replace(temporary, cached)
        finally:
            temporary.unlink(missing_ok=True)
    return cached


def choose_network(records, preferred=None):
    private = [ipaddress.ip_network(network) for network in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]
    choices = []
    for record in records:
        try:
            address = ipaddress.ip_address(record['IPAddress'])
            prefix = int(record['PrefixLength'])
            network = ipaddress.ip_network(f'{address}/{prefix}', strict=False)
            if address.version == 4 and any(network.subnet_of(block) for block in private):
                choices.append((str(address), str(network)))
        except (ValueError, KeyError, TypeError):
            continue
    for choice in choices:
        if choice[0] == preferred:
            return choice
    if choices:
        return choices[0]
    raise OSError('No private LAN IPv4 address was found. Connect to your local network and reopen the app.')


@lru_cache(maxsize=1)
def detect_network():
    preferred = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # A UDP connect selects the local route; it sends no packet.
            probe.connect(('192.0.2.1', 9))
            preferred = probe.getsockname()[0]
    except OSError:
        pass
    powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command',
        'Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | Select-Object IPAddress,PrefixLength | ConvertTo-Json -Compress'],
        capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError('Could not read the LAN address. Reconnect to the network and reopen the app.')
    records = json.loads(result.stdout)
    return choose_network(records if isinstance(records, list) else [records], preferred)


def server_environment(directory, host, subnet, port):
    return {**os.environ, 'AUDIO_ROUTER_DATA_DIR': str(Path(directory).resolve()),
        'AUDIO_ROUTER_HOST': host, 'AUDIO_ROUTER_SUBNET': subnet, 'AUDIO_ROUTER_PORT': str(port)}
