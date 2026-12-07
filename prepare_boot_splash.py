"""Prepare the pre-Python loading artwork and supplied wheel animation."""
import base64
import os
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QPA_FONTDIR', str(Path(os.environ['SystemRoot']) / 'Fonts'))
from PySide6.QtCore import Qt, QRect, QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QFont, QColor


def prepare(root=Path(__file__).parent):
    app = QGuiApplication.instance() or QGuiApplication([])
    output = root / 'build'
    output.mkdir(exist_ok=True)
    background = QImage(560, 260, QImage.Format_ARGB32)
    background.fill(QColor('#16161f'))
    painter = QPainter(background)
    painter.setPen(QColor('#514561')); painter.drawRect(0, 0, 559, 259)
    icon = QImage(str(root / 'assets' / 'icon.png')).scaled(188, 188, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter.drawImage(24, 36, icon)
    font = QFont('Segoe UI'); font.setPixelSize(22); font.setBold(True)
    painter.setFont(font); painter.setPen(QColor('#ddc0ff'))
    painter.drawText(QRect(226, 42, 310, 30), Qt.AlignCenter, 'AUDIO ROUTER')
    painter.end()
    if not background.save(str(output / 'boot-background.png')):
        raise OSError('Could not prepare loading artwork')
    wheel = QImage(str(root / 'assets' / 'loading-wheel.png')).scaled(64, 64, Qt.KeepAspectRatio, Qt.FastTransformation)
    frames = []
    for angle in range(0, 360, 30):
        image = QImage(64, 64, QImage.Format_ARGB32); image.fill(Qt.transparent)
        painter = QPainter(image); painter.translate(32, 32); painter.rotate(angle)
        painter.drawImage(-32, -32, wheel); painter.end()
        data = QByteArray(); buffer = QBuffer(data); buffer.open(QIODevice.WriteOnly)
        image.save(buffer, 'PNG')
        frames.append('[image create photo -data {' + base64.b64encode(bytes(data)).decode('ascii') + '}]')
    script = '''
wm title . "Audio Router - Loading"
.root.canvas itemconfigure vartext -anchor center -width 310
.root.canvas coords vartext 381 206
set boot_frames [list FRAMES]
set boot_index 0
.root.canvas create image 349 94 -anchor nw -image [lindex $boot_frames 0] -tag wheel
proc boot_animate {} {
    global boot_frames boot_index
    set boot_index [expr {($boot_index + 1) % [llength $boot_frames]}]
    .root.canvas itemconfigure wheel -image [lindex $boot_frames $boot_index]
    after 75 boot_animate
}
after 75 boot_animate
set boot_extracted 0
proc canvas_text_update {canvas tag _var - -} {
    upvar $_var var
    global boot_extracted
    if {[string match "AR:*" $var]} {
        set message [string range $var 3 end]
    } else {
        incr boot_extracted
        set percent [expr {min(99, int(100.0 * $boot_extracted / BOOT_FILE_COUNT))}]
        set message "Preparing application... $percent%"
    }
    $canvas itemconfigure $tag -text $message
}
'''.replace('FRAMES', ' '.join(frames))
    (output / 'boot-animation.tcl').write_text(script, encoding='utf-8')


if __name__ == '__main__': prepare()
