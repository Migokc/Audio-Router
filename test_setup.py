"""Run the README setup flow in a disposable Windows folder with no Python."""
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parent
POWERSHELL = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'


class SetupTests(unittest.TestCase):
    def test_launcher_without_a_virtual_environment_returns_a_setup_error(self):
        with TemporaryDirectory(prefix='Audio Router launcher ') as directory:
            project = Path(directory)
            (project / 'Open Editor.cmd').write_bytes((ROOT / 'Open Editor.cmd').read_bytes())
            result = subprocess.run([os.environ['COMSPEC'], '/d', '/c', 'call', 'Open Editor.cmd', '--check'],
                cwd=project, capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 1)
            self.assertFalse((project / 'website-state.json').exists())

    def test_missing_node_stops_before_creating_the_environment(self):
        with TemporaryDirectory(prefix='Audio Router prerequisite ') as directory:
            project = Path(directory)
            (project / 'Setup.ps1').write_bytes((ROOT / 'Setup.ps1').read_bytes())
            (project / 'py.cmd').write_text('@echo off\necho {"version":[3,12],"bits":64}\nexit /b 0\n')
            environment = dict(os.environ, PATH=str(project))
            result = subprocess.run([str(POWERSHELL), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(project / 'Setup.ps1'), '-NoLaunch'],
                cwd=project, env=environment, capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 1)
            self.assertFalse((project / '.venv').exists())

    def test_readme_setup_does_not_launch_when_python_is_missing(self):
        commands = re.search(r'```powershell\s*\n(.*?)\n```', (ROOT / 'README.md').read_text(), re.S)[1]
        with TemporaryDirectory(prefix='Audio Router install ') as directory:
            project = Path(directory)
            (project / 'py.cmd').write_text('@echo off\nexit /b 1\n')
            (project / 'Open Editor.cmd').write_text('@echo off\necho launched>unexpected-launch.txt\nexit /b 0\n')
            (project / 'website-state.example.json').write_text('{}')
            if (ROOT / 'Setup.ps1').exists():
                (project / 'Setup.ps1').write_bytes((ROOT / 'Setup.ps1').read_bytes())
            environment = dict(os.environ, PATH=str(project) + os.pathsep + str(POWERSHELL.parent))
            result = subprocess.run([str(POWERSHELL), '-NoProfile', '-NonInteractive', '-Command', commands],
                cwd=project, env=environment, capture_output=True, text=True, timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertNotEqual(result.returncode, 0, 'The README continued after virtual-environment creation failed')
            self.assertFalse((project / 'unexpected-launch.txt').exists(), 'Setup launched an editor that cannot exist yet')
            self.assertFalse((project / 'website-state.json').exists(), 'Failed setup must stop before copying settings')


if __name__ == '__main__':
    unittest.main()
