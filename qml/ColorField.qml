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
            objectName: "open-color-" + root.title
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
        objectName: "color-picker-" + root.title
        property color draft: "#000000"
        width: Math.min(320, Overlay.overlay ? Overlay.overlay.width - 24 : 320)
        height: Math.min(pickerContent.implicitHeight + 32, Overlay.overlay ? Overlay.overlay.height - 24 : 400)
        padding: 16
        modal: true
        anchors.centerIn: Overlay.overlay
        background: Rectangle { color: "#222130"; radius: 10; border.color: "#535069" }
        onOpened: setColor(root.value)
        function syncRgb() {
            red.value = Math.round(draft.r * 255)
            green.value = Math.round(draft.g * 255)
            blue.value = Math.round(draft.b * 255)
        }
        function setColor(value) {
            draft = value
            if (draft.hsvSaturation > 0) wheel.hue = draft.hsvHue
            wheel.saturation = draft.hsvSaturation
            brightness.value = draft.hsvValue
            syncRgb()
        }
        function fromHsv() {
            draft = Qt.hsva(wheel.hue, wheel.saturation, brightness.value, 1)
            syncRgb()
        }
        function fromRgb() {
            setColor(Qt.rgba(red.value / 255, green.value / 255, blue.value / 255, 1))
        }
        function chosen() {
            return "#" + [draft.r, draft.g, draft.b].map(v => Math.round(v * 255).toString(16).padStart(2,"0")).join("")
        }
        contentItem: ScrollView {
            objectName: "color-scroll-" + root.title
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
            id: pickerContent
            width: parent.width
            spacing: 8
            Label { text: root.title; font.bold: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColorWheel {
                    id: wheel
                    objectName: "color-wheel-" + root.title
                    Layout.preferredWidth: Math.min(220, pickerContent.width - 44)
                    Layout.preferredHeight: width
                    Layout.alignment: Qt.AlignHCenter
                    onPicked: (h, s) => {
                        hue = h; saturation = s
                        if (brightness.value === 0) brightness.value = 1
                        picker.fromHsv()
                    }
                }
                Slider {
                    id: brightness
                    objectName: "color-brightness-" + root.title
                    Accessible.name: "Brightness"
                    orientation: Qt.Vertical
                    Layout.preferredWidth: 28
                    Layout.preferredHeight: wheel.height
                    from: 0; to: 1
                    onMoved: picker.fromHsv()
                    background: Rectangle {
                        x: brightness.leftPadding + (brightness.availableWidth - width) / 2
                        y: brightness.topPadding
                        width: 12; height: brightness.availableHeight
                        radius: 4; border.color: "#77758e"
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.hsva(wheel.hue, wheel.saturation, 1, 1) }
                            GradientStop { position: 1; color: "#000000" }
                        }
                    }
                    handle: Rectangle {
                        x: brightness.leftPadding + (brightness.availableWidth - width) / 2
                        y: brightness.topPadding + brightness.visualPosition * (brightness.availableHeight - height)
                        width: 24; height: 9; radius: 3
                        color: "#333142"; border.color: "white"; border.width: 2
                    }
                }
            }
            Label { text: "Brightness: " + Math.round(brightness.value * 100) + "%"; color: "#a7a3bf"; Layout.alignment: Qt.AlignRight }
            Rectangle { Layout.fillWidth: true; implicitHeight: 56; color: picker.chosen(); radius: 5 }
            Label { text: "Red" }
            Slider { id: red; objectName: "color-red-" + root.title; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1; onMoved: picker.fromRgb() }
            Label { text: "Green" }
            Slider { id: green; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1; onMoved: picker.fromRgb() }
            Label { text: "Blue" }
            Slider { id: blue; Layout.fillWidth: true; from: 0; to: 255; stepSize: 1; onMoved: picker.fromRgb() }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { objectName: "cancel-color-" + root.title; text: "Cancel"; onClicked: picker.close() }
                ActionButton { objectName: "apply-color-" + root.title; text: "Apply"; fill: "#7161d9"; hoverFill: "#8372ef"; onClicked: { root.edited(picker.chosen()); picker.close() } }
            }
            }
        }
    }
}
