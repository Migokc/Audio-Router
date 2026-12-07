import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ActionButton {
    id: root
    property var items: []
    property var selectedKeys: []
    property string allLabel: "All devices (including new devices)"
    signal selectionEdited(var keys)
    text: selectedKeys.indexOf("*") >= 0 ? allLabel : selectedKeys.length ? selectedKeys.map(key => { const item = items.find(d => d.id === key); return item ? item.tag : "Offline device" }).join(", ") : "None selected"
    onClicked: popup.open()
    function toggle(key, checked) {
        let next = selectedKeys.indexOf("*") >= 0 ? items.map(d => d.id) : selectedKeys.slice()
        next = next.filter(k => k !== key)
        if (checked) next.push(key)
        selectionEdited(next)
    }
    Popup {
        id: popup
        width: root.width
        height: Math.min(330, body.implicitHeight + 24, Overlay.overlay ? Overlay.overlay.height - 24 : 330)
        margins: 12
        y: root.height + 4
        padding: 12
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: "#252435"; radius: 8; border.color: "#55526d" }
        contentItem: ColumnLayout {
            id: body
            spacing: 4
            CheckBox {
                text: root.allLabel
                checked: root.selectedKeys.indexOf("*") >= 0
                onToggled: root.selectionEdited(checked ? ["*"] : [])
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: "#454255" }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 240)
                Layout.fillHeight: true
                clip: true
                model: root.items
                ScrollBar.vertical: ScrollBar {}
                delegate: CheckBox {
                    required property var modelData
                    width: ListView.view.width
                    text: modelData.tag + (modelData.kind === "controller" ? " · XInput " + (modelData.index + 1) : modelData.kind === "strip" ? " · LED strip" : "") + (modelData.connected ? "" : " (offline)")
                    checked: root.selectedKeys.indexOf("*") >= 0 || root.selectedKeys.indexOf(modelData.id) >= 0
                    onToggled: root.toggle(modelData.id, checked)
                }
            }
            Label { visible: root.items.length === 0; text: "No devices connected yet"; color: "#9996aa" }
        }
    }
}
