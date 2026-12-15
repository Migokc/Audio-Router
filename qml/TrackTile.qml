import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    required property var track
    signal settingsRequested(var track)
    signal removeRequested(var track)
    signal browseRequested(string trackId)
    color: "#1b1b27"
    radius: 12
    border.color: drop.containsDrag && !track.realtime ? "#a092ff" : "#323140"
    border.width: drop.containsDrag && !track.realtime ? 2 : 1
    objectName: "tile-" + track.trackId
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { text: root.track.name; font.pixelSize: 17; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true }
            ActionButton {
                objectName: "settings-" + root.track.trackId
                text: "⚙"; implicitWidth: 28; implicitHeight: 28
                font.pixelSize: 17
                Accessible.name: "Track settings"
                ToolTip.visible: hovered; ToolTip.text: "Track settings"
                onClicked: root.settingsRequested(root.track)
            }
            RemoveButton {
                objectName: "remove-" + root.track.trackId
                onClicked: root.removeRequested(root.track)
            }
        }
        Button {
            objectName: "browse-" + root.track.trackId
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            enabled: !root.track.realtime
            Accessible.name: "Choose audio file"
            contentItem: Label {
                text: root.track.realtime ? "Live speaker capture" : root.track.loading ? "Loading audio…" : root.track.fileName
                color: root.track.realtime ? "#7cd9bd" : "#a9a4bf"
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 2
                elide: Text.ElideMiddle
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle { radius: 6; color: parent.hovered ? "#282738" : "#20202d" }
            onClicked: root.browseRequested(root.track.trackId)
        }
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Spk"; color: "#a7a3bf" }
            ComboBox {
                objectName: "speaker-" + root.track.trackId
                enabled: !manager.audioPending
                displayText: manager.audioPending ? "Finding audio outputs…" : currentText
                Layout.fillWidth: true; Layout.minimumWidth: 0
                model: manager.speakers
                currentIndex: Math.max(0, manager.speakers.indexOf(root.track.speaker))
                onActivated: root.track.setValue("speaker", currentText)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ActionButton { objectName: "play-" + root.track.trackId; text: "Play"; Layout.fillWidth: true; fill: "#326b55"; hoverFill: "#3c8065"; enabled: !root.track.loading && !manager.audioPending; onClicked: root.track.transport("play") }
            ActionButton { text: root.track.state === "paused" ? "Resume" : "Pause"; Layout.fillWidth: true; onClicked: root.track.transport("pause") }
            ActionButton { text: "Stop"; Layout.fillWidth: true; onClicked: root.track.transport("stop") }
        }
        CheckBox { text: "Realtime"; checked: root.track.realtime; onToggled: root.track.setValue("realtime", checked) }
        NumberSetting { objectName: "trackVolume-" + root.track.trackId; title: "Volume"; Layout.fillWidth: true; value: root.track.gain; maximum: 1; decimals: 2; onEdited: value => root.track.setValue("gain", value) }
        Item { Layout.fillHeight: true }
        Label {
            text: root.track.error || (root.track.state.toUpperCase() + "  ·  " + root.track.timeLabel)
            Layout.fillWidth: true
            color: root.track.error ? "#ff8f99" : root.track.state === "playing" ? "#75d9b0" : "#858298"
            font.pixelSize: 11
            elide: Text.ElideRight
            ToolTip.visible: errorHover.hovered && root.track.error.length > 0
            ToolTip.text: root.track.error
            HoverHandler { id: errorHover }
        }
    }
    DropArea {
        id: drop
        anchors.fill: parent
        enabled: !root.track.realtime
        onEntered: drag => { drag.accepted = drag.hasUrls && !root.track.realtime }
        onDropped: event => {
            if (event.hasUrls && event.urls.length && !root.track.realtime) {
                manager.loadFile(root.track.trackId, event.urls[0].toString())
                event.acceptProposedAction()
            }
        }
    }
}
