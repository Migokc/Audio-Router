import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property string title: "Color response"
    property real minimumValue: 0
    property real maximumValue: 1
    property real lowerBound: 0
    property real upperBound: 1
    property real gap: 0.01
    property real step: 0.01
    property real displayScale: 100
    property string unit: "%"
    signal minimumEdited(real value)
    signal maximumEdited(real value)
    Label { text: root.title; font.bold: true }
    RowLayout {
        Layout.fillWidth: true
        Label { text: "Min " + Math.round(root.minimumValue * root.displayScale) + root.unit; color: "#a7a3bf" }
        Item { Layout.fillWidth: true }
        Label { text: "Max " + Math.round(root.maximumValue * root.displayScale) + root.unit; color: "#a7a3bf" }
    }
    RangeSlider {
        id: slider
        Layout.fillWidth: true
        from: root.lowerBound
        to: root.upperBound
        stepSize: root.step
        first.value: root.minimumValue
        second.value: root.maximumValue
        first.onMoved: root.minimumEdited(Math.min(first.value, root.maximumValue - root.gap))
        second.onMoved: root.maximumEdited(Math.max(second.value, root.minimumValue + root.gap))
    }
}
