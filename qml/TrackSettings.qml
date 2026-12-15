import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AppWindow {
    id: root
    required property var track
    property var requestFile
    objectName: "trackWindow-" + track.trackId
    title: track.name + " — Settings"
    width: Math.min(610, Screen.desktopAvailableWidth * 0.94)
    height: Math.min(760, Screen.desktopAvailableHeight * 0.90)
    visible: false
    onClosing: event => { if (sourceName.text !== root.track.name) root.track.setValue("name", sourceName.text); event.accepted = false; root.hide() }
    Connections { target: root.track; function onValidChanged() { if (!root.track.valid) root.hide() } }
    header: TabBar {
        id: tabs
        objectName: "trackSettingsTabs"
        TabButton { text: "Source" }
        TabButton { text: "Signals" }
        TabButton { text: "Routing" }
        TabButton { text: "Colors" }
    }
    footer: Label {
        text: manager.status
        padding: 12
        color: "#9793ab"
        elide: Text.ElideRight
        font.pixelSize: 11
    }
    StackLayout {
        anchors.fill: parent
        currentIndex: tabs.currentIndex
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 14
                Item { implicitHeight: 3 }
                Label { text: "TRACK SOURCE"; color: "#b4a9ff"; font.bold: true; Layout.leftMargin: 18 }
                TextField { id: sourceName; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; text: root.track.name; maximumLength: 64; selectByMouse: true; Accessible.name: "Track name"; onEditingFinished: root.track.setValue("name", text) }
                ActionButton { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; text: root.track.loading ? "Loading…" : root.track.fileName; enabled: !root.track.realtime; onClicked: root.requestFile(root.track.trackId) }
                Label { text: root.track.filePath; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.WrapAnywhere; color: "#8e8a9f"; font.pixelSize: 11 }
                Label { text: root.track.error; visible: text.length > 0; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#ff8f99" }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    Label { text: "Spk" }
                    ComboBox { Layout.fillWidth: true; enabled: !manager.audioPending; displayText: manager.audioPending ? "Finding audio outputs…" : currentText; model: manager.speakers; currentIndex: Math.max(0, manager.speakers.indexOf(root.track.speaker)); onActivated: root.track.setValue("speaker", currentText) }
                }
                CheckBox { text: "Realtime · capture Spk"; Layout.leftMargin: 12; checked: root.track.realtime; onToggled: root.track.setValue("realtime", checked) }
                Label { text: "Realtime uses the selected speaker instead of the file. File selection and the file offset are inactive while it is on."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; objectName: "sourceVolume"; title: "Volume"; value: root.track.gain; onEdited: value => root.track.setValue("gain", value) }
                Label { text: "Volume adjusts playback and analysis for files. In Realtime mode it only adjusts the captured signal."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f"; font.pixelSize: 11 }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    Label { text: "File offset (ms)" }
                    SpinBox { Layout.fillWidth: true; from: -600000; to: 600000; stepSize: 10; value: root.track.offset; editable: true; enabled: !root.track.realtime; onValueModified: root.track.setValue("offset_ms", value) }
                }
                Label { text: "Negative file offsets insert silence. This is separate from the room’s outgoing signal offset."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f"; font.pixelSize: 11 }
                RowLayout {
                    Layout.leftMargin: 18; Layout.rightMargin: 18
                    ActionButton { text: "Play"; enabled: !manager.audioPending; onClicked: root.track.transport("play") }
                    ActionButton { text: "Pause / resume"; onClicked: root.track.transport("pause") }
                    ActionButton { text: "Stop"; onClicked: root.track.transport("stop") }
                }
                Item { implicitHeight: 12 }
            }
        }
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                id: signalPage
                width: parent.width
                property string selected: ["volume", "bass", "beat"][tuningTabs.currentIndex]
                property var fields: root.track.tuning[selected]
                spacing: 13
                Item { implicitHeight: 4 }
                Label { text: "EACH EFFECT FOLLOWS"; Layout.leftMargin: 18; color: "#b4a9ff"; font.bold: true }
                Repeater {
                    model: [{key:"color", label:"Color"}, {key:"vibration", label:"Phone vibration"}, {key:"rumble", label:"Controller rumble"}]
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                        Label { text: modelData.label; Layout.fillWidth: true; wrapMode: Text.Wrap }
                        ComboBox { model: ["Volume", "Bass", "Beat"]; currentIndex: ["volume", "bass", "beat"].indexOf(root.track.inputs[modelData.key]); onActivated: root.track.setValue("signals." + modelData.key, currentText.toLowerCase()) }
                    }
                }
                Label { text: "Tune this track’s analysis below. These controls change effects without changing speaker loudness."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; color: "#8e8a9f"; wrapMode: Text.Wrap }
                TabBar {
                    id: tuningTabs
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    TabButton { text: "Volume" }
                    TabButton { text: "Bass" }
                    TabButton { text: "Beat" }
                }
                NumberSetting { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Signal gain"; minimum: 0.1; maximum: 5; step: 0.1; value: signalPage.fields.gain; onEdited: value => root.track.setValue("tuning." + signalPage.selected + ".gain", value) }
                RangeSetting {
                    visible: signalPage.selected === "bass"
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                    title: "Bass frequency band"
                    lowerBound: 20; upperBound: 2000; gap: 10; step: 10; displayScale: 1; unit: " Hz"
                    minimumValue: root.track.tuning.bass.low_hz; maximumValue: root.track.tuning.bass.high_hz
                    onMinimumEdited: value => root.track.setValue("tuning.bass.low_hz", value)
                    onMaximumEdited: value => root.track.setValue("tuning.bass.high_hz", value)
                }
                NumberSetting { visible: signalPage.selected !== "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Noise floor"; maximum: 0.2; step: 0.001; decimals: 3; value: signalPage.fields.floor || 0; onEdited: value => root.track.setValue("tuning." + signalPage.selected + ".floor", value) }
                NumberSetting { visible: signalPage.selected !== "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Attack"; maximum: 2000; step: 10; decimals: 0; unit: " ms"; value: signalPage.fields.attack_ms || 0; onEdited: value => root.track.setValue("tuning." + signalPage.selected + ".attack_ms", value) }
                NumberSetting { visible: signalPage.selected !== "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Release"; maximum: 2000; step: 10; decimals: 0; unit: " ms"; value: signalPage.fields.release_ms || 0; onEdited: value => root.track.setValue("tuning." + signalPage.selected + ".release_ms", value) }
                NumberSetting { visible: signalPage.selected === "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Detection threshold"; minimum: 0.001; maximum: 1; step: 0.001; decimals: 3; value: root.track.tuning.beat.threshold; onEdited: value => root.track.setValue("tuning.beat.threshold", value) }
                NumberSetting { visible: signalPage.selected === "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Minimum hit interval"; minimum: 40; maximum: 1000; step: 10; decimals: 0; unit: " ms"; value: root.track.tuning.beat.interval_ms; onEdited: value => root.track.setValue("tuning.beat.interval_ms", value) }
                NumberSetting { visible: signalPage.selected === "beat"; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "Pulse decay"; minimum: 20; maximum: 1000; step: 10; decimals: 0; unit: " ms"; value: root.track.tuning.beat.decay_ms; onEdited: value => root.track.setValue("tuning.beat.decay_ms", value) }
                Label { text: signalPage.selected === "beat" ? "Higher thresholds ignore weaker attacks. Beat detects percussive onsets; sharp attacks from other instruments can also trigger it." : "Attack controls how quickly the effect rises. Release controls how quickly it settles. A higher floor ignores quieter input."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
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
                Label { text: "FOR"; Layout.leftMargin: 18; color: "#b4a9ff"; font.bold: true }
                Flow {
                    Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 18
                    spacing: 5
                    Repeater {
                        model: [{key:"color",label:"Color"}, {key:"vibration",label:"Phone vibration"}, {key:"rumble",label:"Rumble"}]
                        CheckBox {
                            required property var modelData
                            text: modelData.label
                            checked: root.track.purposes.indexOf(modelData.key) >= 0
                            onToggled: {
                                let next = root.track.purposes.filter(v => v !== modelData.key)
                                if (checked) next.push(modelData.key)
                                root.track.setValue("purposes", next)
                            }
                        }
                    }
                }
                Label { text: "AT"; Layout.leftMargin: 18; color: "#b4a9ff"; font.bold: true }
                MultiSelect { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; items: manager.devices; selectedKeys: root.track.targets; onSelectionEdited: keys => root.track.setValue("targets", keys) }
                Label { text: "Choose which screens, C controllers, and L strips receive this track. All devices also includes devices that connect later."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                Item { implicitHeight: 12 }
            }
        }
        ScrollView {
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 16
                Item { implicitHeight: 4 }
                CheckBox { text: "Use different colors for this track"; Layout.leftMargin: 12; checked: root.track.colors.enabled; onToggled: root.track.setValue("colors.enabled", checked) }
                ColorField { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "0% color"; value: root.track.colors.low; enabled: root.track.colors.enabled; onEdited: value => root.track.setValue("colors.low", value) }
                ColorField { Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; title: "100% color"; value: root.track.colors.high; enabled: root.track.colors.enabled; onEdited: value => root.track.setValue("colors.high", value) }
                Label { text: "When disabled, this track uses the room’s main colors. Multiple color tracks blend according to their signals."; Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; wrapMode: Text.Wrap; color: "#8e8a9f" }
                Item { implicitHeight: 12 }
            }
        }
    }
}
