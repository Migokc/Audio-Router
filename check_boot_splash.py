"""Execute the exact generated bootloader drawing script and verify its wheel.

Run after building: python check_boot_splash.py
"""
from pathlib import Path
import time
import tkinter as tk


def check(root=Path(__file__).parent):
    script = root / 'build/AudioRouter/BootSplash-00_script.tcl'
    image = root / 'build/boot-background.png'
    window = tk.Tk()
    window.withdraw()
    try:
        window.tk.call('set', '_image_data', image.read_bytes())
        # Execute the script rather than only checking the splash IPC socket.
        window.tk.eval(script.read_text(encoding='utf-8'))
        window.deiconify()
        window.update()
        canvas = '.root.canvas'
        assert int(window.tk.call('image', 'width', 'splash_image')) == 560
        assert int(window.tk.call('image', 'height', 'splash_image')) == 260
        assert window.tk.call('splash_image', 'get', 1, 1) != window.tk.call('splash_image', 'get', 118, 130), 'Icon artwork is blank'
        assert window.tk.call(canvas, 'find', 'withtag', 'wheel')
        assert int(window.tk.call('winfo', 'ismapped', canvas)) == 1
        first = int(window.tk.call('set', 'boot_index'))
        deadline = time.monotonic() + 0.5
        while int(window.tk.call('set', 'boot_index')) == first and time.monotonic() < deadline:
            window.update()
            time.sleep(0.01)
        assert int(window.tk.call('set', 'boot_index')) != first, 'The loading wheel did not animate'
        print('Boot splash drew its artwork and animated successfully.')
    finally:
        if window.tk.call('info', 'exists', 'server_socket'):
            window.tk.call('close', window.tk.call('set', 'server_socket'))
        window.destroy()


if __name__ == '__main__':
    check()
