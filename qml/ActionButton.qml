import QtQuick
import QtQuick.Controls

Button {
    id: root
    property color fill: "#2c2b40"
    property color hoverFill: "#3b3954"
    property color ink: "#efeff8"
    implicitHeight: 34
    implicitWidth: Math.max(64, label.implicitWidth + 24)
    hoverEnabled: true
    padding: 8
    background: Rectangle {
        radius: 6
        color: !root.enabled ? "#22222d" : root.down ? Qt.darker(root.hoverFill, 1.15) : root.hovered ? root.hoverFill : root.fill
        border.color: root.activeFocus ? "#b1a5ff" : "transparent"
    }
    contentItem: Text {
        id: label
        text: root.text
        color: root.enabled ? root.ink : "#696978"
        font: root.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
}
