import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property string title
    property real value: 0
    property real minimum: 0
    property real maximum: 1
    property real step: 0.01
    property int decimals: 2
    property string unit: ""
    signal edited(real value)
    spacing: 2
    RowLayout {
        Layout.fillWidth: true
        Label { text: root.title; Layout.fillWidth: true; wrapMode: Text.Wrap }
        Label { text: Number(root.value).toFixed(root.decimals) + root.unit; color: "#b1a7ff"; font.family: "Consolas" }
    }
    Slider {
        objectName: root.objectName + "Slider"
        Layout.fillWidth: true
        from: root.minimum
        to: root.maximum
        stepSize: root.step
        value: root.value
        Accessible.name: root.title
        onMoved: root.edited(value)
    }
}
