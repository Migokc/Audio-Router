import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property string title: "Color"
    property string value: "#000000"
    signal edited(string value)
    Label { text: root.title; color: "#a7a3bf" }
    RowLayout {
        Layout.fillWidth: true
        Button {
            implicitWidth: 46; implicitHeight: 34
            Accessible.name: "Pick " + root.title
            background: Rectangle { color: root.value; radius: 5; border.color: "#77758e" }
            onClicked: picker.open()
        }
        TextField {
            Layout.fillWidth: true
            text: root.value
            maximumLength: 7
            selectByMouse: true
            font.family: "Consolas"
            onEditingFinished: { if (/^#[0-9a-fA-F]{6}$/.test(text)) root.edited(text); else text = root.value }
        }
        ActionButton { text: "Pick"; onClicked: picker.open() }
    }
    Popup {
        id: picker
        width: Math.min(320, Overlay.overlay ? Overlay.overlay.width - 24 : 320)
        height: Math.min(pickerContent.implicitHeight + 32, Overlay.overlay ? Overlay.overlay.height - 24 : 400)
        padding: 16
        modal: true
        anchors.centerIn: Overlay.overlay
        background: Rectangle { color: "#222130"; radius: 10; border.color: "#535069" }
        onOpened: {
            red.value = parseInt(root.value.slice(1,3),16)
            green.value = parseInt(root.value.slice(3,5),16)
            blue.value = parseInt(root.value.slice(5,7),16)
        }
        function chosen() {
            return "#" + [red.value, green.value, blue.value].map(v => Math.round(v).toString(16).padStart(2,"0")).join("")
        }
        contentItem: ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
            id: pickerContent
            width: parent.width
            spacing: 8
            Label { text: root.title; font.bold: true }
            Rectangle { Layout.fillWidth: true; implicitHeight: 56; color: picker.chosen(); radius: 5 }
            Label { text: "Red" }
            Slider { id: red; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1 }
            Label { text: "Green" }
            Slider { id: green; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1 }
            Label { text: "Blue" }
            Slider { id: blue; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1 }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { text: "Cancel"; onClicked: picker.close() }
                ActionButton { text: "Apply"; fill: "#7161d9"; hoverFill: "#8372ef"; onClicked: { root.edited(picker.chosen()); picker.close() } }
            }
            }
        }
    }
}
