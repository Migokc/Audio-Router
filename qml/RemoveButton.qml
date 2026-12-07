import QtQuick
import QtQuick.Controls

ActionButton {
    implicitWidth: 28
    implicitHeight: 28
    text: "X"
    fill: "#df4858"
    hoverFill: "#bb3342"
    ink: "#ffffff"
    font.bold: true
    Accessible.name: "Remove track"
    ToolTip.visible: hovered
    ToolTip.text: "Remove track"
}
