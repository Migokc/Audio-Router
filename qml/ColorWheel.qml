import QtQuick

Item {
    id: root
    property real hue: 0
    property real saturation: 0
    readonly property real radius: Math.max(1, Math.min(width, height) / 2 - 7)
    signal picked(real hue, real saturation)
    implicitWidth: 220
    implicitHeight: 220
    activeFocusOnTab: true
    Accessible.role: Accessible.Slider
    Accessible.name: "Hue and saturation"
    Accessible.description: "Left and right change hue; up and down change saturation."

    function selectAt(x, y) {
        let dx = x - width / 2, dy = y - height / 2
        let distance = Math.sqrt(dx * dx + dy * dy)
        let h = distance > 0.01 ? (Math.atan2(dy, dx) / (2 * Math.PI) + 1) % 1 : hue
        picked(h, Math.min(1, distance / radius))
    }
    Keys.onLeftPressed: picked((hue + 359 / 360) % 1, saturation)
    Keys.onRightPressed: picked((hue + 1 / 360) % 1, saturation)
    Keys.onUpPressed: picked(hue, Math.min(1, saturation + 0.02))
    Keys.onDownPressed: picked(hue, Math.max(0, saturation - 0.02))

    Canvas {
        id: disk
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            let ctx = getContext("2d")
            ctx.reset()
            let cx = width / 2, cy = height / 2, r = root.radius
            let spectrum = ctx.createConicalGradient(cx, cy, 0)
            for (let stop = 0; stop <= 6; ++stop)
                spectrum.addColorStop(stop / 6, Qt.hsva((1 - stop / 6) % 1, 1, 1, 1))
            ctx.beginPath()
            ctx.arc(cx, cy, r, 0, 2 * Math.PI)
            ctx.fillStyle = spectrum
            ctx.fill()
            let fade = ctx.createRadialGradient(cx, cy, 0, cx, cy, r)
            fade.addColorStop(0, "#ffffff")
            fade.addColorStop(1, "#00ffffff")
            ctx.beginPath()
            ctx.arc(cx, cy, r, 0, 2 * Math.PI)
            ctx.fillStyle = fade
            ctx.fill()
        }
    }
    Rectangle {
        x: root.width / 2 + root.radius * root.saturation * Math.cos(root.hue * 2 * Math.PI) - width / 2
        y: root.height / 2 + root.radius * root.saturation * Math.sin(root.hue * 2 * Math.PI) - height / 2
        width: 12; height: 12; radius: 6
        color: "transparent"
        border.color: "#20202a"; border.width: 2
        Rectangle { anchors.fill: parent; anchors.margins: 2; color: "transparent"; radius: 4; border.color: "white" }
    }
    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: "transparent"
        border.color: root.activeFocus ? "#a99dff" : "transparent"
    }
    MouseArea {
        anchors.fill: parent
        preventStealing: true
        cursorShape: Qt.CrossCursor
        onPressed: mouse => {
            let dx = mouse.x - width / 2, dy = mouse.y - height / 2
            if (dx * dx + dy * dy > root.radius * root.radius) {
                mouse.accepted = false
                return
            }
            root.forceActiveFocus()
            root.selectAt(mouse.x, mouse.y)
        }
        onPositionChanged: mouse => { if (pressed) root.selectAt(mouse.x, mouse.y) }
    }
}
