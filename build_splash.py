"""Build-time extension of PyInstaller's pre-extraction splash screen."""
from pathlib import Path
from PyInstaller.building.splash import Splash


class BootSplash(Splash):
    def __init__(self, root, binaries, datas):
        self.root = Path(root)
        self.file_count = max(1, len(binaries) + len(datas))
        super().__init__(str(self.root / 'build' / 'boot-background.png'), binaries, datas,
                         # PyInstaller inserts this value directly into Tcl.
                         text_pos=(226, 212), text_size=10, text_font='{Segoe UI}',
                         text_color='#bdb4cd', text_default='Preparing application...',
                         always_on_top=False, center='active')

    def generate_script(self):
        # Keep Tk's default root hidden until all artwork is ready to paint.
        script = 'wm withdraw .\n' + super().generate_script()
        animation = (self.root / 'build' / 'boot-animation.tcl').read_text(encoding='utf-8')
        script += animation.replace('BOOT_FILE_COUNT', str(self.file_count))
        script += '\nwm deiconify .\nupdate idletasks\n'
        Path(self.script_name).write_text(script, encoding='utf-8')
        return script
