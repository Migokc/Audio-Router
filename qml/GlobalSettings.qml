import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AppWindow {
    id: root
    objectName: "globalSettingsWindow"
    title: "Audio Router — Room settings"
    width: Math.min(640, Screen.desktopAvailableWidth * 0.94)
    height: Math.min(780, Screen.desktopAvailableHeight * 0.90)
    visible: false
    function flushPendingEdits() { textSave.stop(); if (roomText.text !== manager.settings.text) manager.setValue("text", roomText.text) }
    onClosing: event => { flushPendingEdits(); event.accepted = false; root.hide() }
    header: TabBar {
        id: tabs
        objectName: "globalSettingsTabs"
        TabButton { text: "Website & signal" }
        TabButton { text: "Controller options" }
        TabButton { text: "LED stips" }
    }
    footer: Label { text: manager.status; padding: 12; font.pixelSize: 11; color: "#9793ab"; elide: Text.ElideRight }
    StackLayout {
        anchors.fill: parent
        currentIndex: tabs.currentIndex
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 15
                Item { implicitHeight: 4 }
                Label { text: "LOCAL ROOM"; Layout.leftMargin: 18; font.bold: true; color: "#b4a9ff" }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    ActionButton { text: "Open room"; onClicked: manager.openRoom() }
                    ActionButton { text: "Test pulse"; onClicked: manager.testPulse() }
                }
                Label { text: manager.roomUrl; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.WrapAnywhere; color: "#8e8a9f" }
                Label { text: "Website text"; Layout.leftMargin: 18 }
                ScrollView {
                    Layout.fillWidth: true; Layout.preferredHeight: 100; Layout.leftMargin: 18; Layout.rightMargin: 18
                    TextArea {
                        id: roomText
                        text: manager.settings.text
                        wrapMode: TextEdit.Wrap
                        selectByMouse: true
                        onTextChanged: if (activeFocus) textSave.restart()
                        onActiveFocusChanged: if (!activeFocus && text !== manager.settings.text) root.flushPendingEdits()
                        Timer { id: textSave; interval: 150; onTriggered: manager.setValue("text", roomText.text) }
                    }
                }
                ColorField { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "0% color"; value: manager.settings.background; onEdited: value => manager.setValue("background", value) }
                ColorField { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "100% color"; value: manager.settings.background_high; onEdited: value => manager.setValue("background_high", value) }
                CheckBox { text: "Enable color effects"; Layout.leftMargin: 12; checked: manager.settings.reactive.mode !== "off"; onToggled: manager.setValue("reactive.mode", checked ? "volume" : "off") }
                CheckBox { text: "Sync controller LEDs with these colors"; Layout.leftMargin: 12; checked: manager.settings.controller.led_enabled; onToggled: manager.setValue("controller.led_enabled", checked) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Effect sensitivity"; minimum: 0.2; maximum: 5; step: 0.1; value: manager.settings.reactive.sensitivity; onEdited: value => manager.setValue("reactive.sensitivity", value) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Color smoothing"; maximum: 1000; step: 10; decimals: 0; unit: " ms"; value: manager.settings.reactive.color_smoothing_ms; onEdited: value => manager.setValue("reactive.color_smoothing_ms", value) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Vibration smoothing"; maximum: 500; step: 10; decimals: 0; unit: " ms"; value: manager.settings.reactive.vibration_smoothing_ms; onEdited: value => manager.setValue("reactive.vibration_smoothing_ms", value) }
                CheckBox { text: "Gain stabilizer · effects only"; Layout.leftMargin: 12; checked: manager.settings.reactive.gain_stabilizer; onToggled: manager.setValue("reactive.gain_stabilizer", checked) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Phone pulse threshold"; minimum: 0.05; maximum: 1; step: 0.05; value: manager.settings.reactive.threshold; onEdited: value => manager.setValue("reactive.threshold", value) }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    Label { text: "Signal offset (ms)" }
                    SpinBox { Layout.fillWidth: true; from: -2000; to: 2000; stepSize: 10; editable: true; value: manager.settings.reactive.signal_offset_ms; onValueModified: manager.setValue("reactive.signal_offset_ms", value) }
                }
                Label { text: "Negative anticipates file audio; positive delays effects. The complete signal is offset before transmission. Live audio cannot anticipate future samples."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; color: "#8e8a9f"; wrapMode: Text.Wrap }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Master playback gain"; value: manager.settings.master_gain; onEdited: value => manager.setValue("master_gain", value) }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    Repeater {
                        model: ["volume", "bass", "beat"]
                        ColumnLayout {
                            required property string modelData
                            Layout.fillWidth: true
                            Label { text: modelData.toUpperCase(); font.pixelSize: 11; color: "#aaa5bf" }
                            ProgressBar { Layout.fillWidth: true; value: manager.meters[modelData]; from: 0; to: 1 }
                        }
                    }
                }
                Item { implicitHeight: 12 }
            }
        }
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 15
                Item { implicitHeight: 4 }
                Label { text: "CONTROLLER OPTIONS"; Layout.leftMargin: 18; color: "#b4a9ff"; font.bold: true }
                CheckBox { text: "Enable audio-driven rumble"; Layout.leftMargin: 12; checked: manager.settings.controller.rumble_enabled; onToggled: manager.setValue("controller.rumble_enabled", checked) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Shared rumble strength"; value: manager.settings.controller.gain; onEdited: value => manager.setValue("controller.gain", value) }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Shared rumble threshold"; value: manager.settings.controller.threshold; onEdited: value => manager.setValue("controller.threshold", value) }
                RangeSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Shared color input range"; minimumValue: manager.settings.reactive.color_min; maximumValue: manager.settings.reactive.color_max; onMinimumEdited: value => manager.setValue("reactive.color_min", value); onMaximumEdited: value => manager.setValue("reactive.color_max", value) }
                Label { text: "This shared color range applies to screens and controllers. LED strips have their own range."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                CheckBox { text: "Use separate controller setting sets"; Layout.leftMargin: 12; checked: manager.settings.controller.grouped; onToggled: manager.setValue("controller.grouped", checked) }
                Repeater {
                    model: manager.controllerGroups.length
                    Rectangle {
                        id: groupCard
                        required property int index
                        property var group: manager.controllerGroups[index] || {name:"", members:[], rumble_enabled:false, gain:0, threshold:0, color_min:0, color_max:1}
                        visible: manager.settings.controller.grouped
                        Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                        implicitHeight: groupLayout.implicitHeight + 28
                        color: "#20202c"; radius: 8; border.color: "#363446"
                        ColumnLayout {
                            id: groupLayout
                            anchors.fill: parent; anchors.margins: 14; spacing: 12
                            RowLayout {
                                Layout.fillWidth: true
                                TextField { text: groupCard.group.name; Layout.fillWidth: true; maximumLength: 32; onEditingFinished: manager.setGroup(groupCard.index, "name", text) }
                                ActionButton { text: "Remove"; onClicked: manager.setGroup(groupCard.index, "remove", null) }
                            }
                            MultiSelect { Layout.fillWidth: true; items: manager.controllers; selectedKeys: groupCard.group.members; allLabel: "All XInput controllers"; onSelectionEdited: keys => manager.setGroup(groupCard.index, "members", keys) }
                            CheckBox { text: "Rumble enabled"; checked: groupCard.group.rumble_enabled; onToggled: manager.setGroup(groupCard.index, "rumble_enabled", checked) }
                            NumberSetting { Layout.fillWidth: true; title: "Strength"; value: groupCard.group.gain; onEdited: value => manager.setGroup(groupCard.index, "gain", value) }
                            NumberSetting { Layout.fillWidth: true; title: "Threshold"; value: groupCard.group.threshold; onEdited: value => manager.setGroup(groupCard.index, "threshold", value) }
                            RangeSetting { Layout.fillWidth: true; title: "Color input range"; minimumValue: groupCard.group.color_min; maximumValue: groupCard.group.color_max; onMinimumEdited: value => manager.setGroup(groupCard.index, "color_min", value); onMaximumEdited: value => manager.setGroup(groupCard.index, "color_max", value) }
                        }
                    }
                }
                ActionButton { text: "+ Controller set"; visible: manager.settings.controller.grouped; enabled: manager.controllerGroups.length < 4; Layout.leftMargin: 18; onClicked: manager.setGroup(0, "add", null) }
                RowLayout {
                    Layout.leftMargin: 18; Layout.rightMargin: 18
                    ActionButton { text: "Reconnect controllers"; onClicked: manager.reconnectController() }
                    ActionButton { text: "Test pulse"; onClicked: manager.testPulse() }
                }
                Label { text: manager.controllerStatus; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                Item { implicitHeight: 12 }
            }
        }
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 18
                Item { implicitHeight: 4 }
                Label { text: "LED STRIP COLOR RANGE"; Layout.leftMargin: 18; font.bold: true; color: "#b4a9ff" }
                Label { text: "Min maps to the 0% color; Max maps to the 100% color. Strips use the main or track colors, with this independent input range."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                RangeSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; minimumValue: manager.settings.led_strip.color_min; maximumValue: manager.settings.led_strip.color_max; onMinimumEdited: value => manager.setValue("led_strip.color_min", value); onMaximumEdited: value => manager.setValue("led_strip.color_max", value) }
                Label { text: "On the phone, tap Connect LED strip below Enable vibration. Choose the L device in the track’s settings under Routing → At. The phone keeps its own visuals and vibration."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                ActionButton { text: "Open room"; Layout.leftMargin: 18; onClicked: manager.openRoom() }
                Item { implicitHeight: 12 }
            }
        }
    }
}
