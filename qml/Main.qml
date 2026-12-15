import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

AppWindow {
    id: root
    objectName: "managerWindow"
    visible: true
    title: "Nexalis"
    width: Math.min(1180, Screen.desktopAvailableWidth * 0.94)
    height: Math.min(800, Screen.desktopAvailableHeight * 0.92)
    minimumWidth: 480
    minimumHeight: 360
    property var trackWindows: ({})
    property var globalWindow: null
    function chooseFile(trackId) { audioDialog.trackId = trackId; audioDialog.open() }
    function openTrackSettings(track) {
        let window = trackWindows[track.trackId]
        if (!window) {
            window = trackWindowComponent.createObject(root, {track: track, requestFile: root.chooseFile})
            trackWindows[track.trackId] = window
        }
        window.show(); window.raise(); window.requestActivate()
        return window
    }
    function removeTrack(track) {
        const window = trackWindows[track.trackId]
        if (window) { delete trackWindows[track.trackId]; window.destroy() }
        manager.removeTrack(track.trackId)
    }
    function openGlobalSettings() {
        if (!globalWindow) globalWindow = globalWindowComponent.createObject(root)
        globalWindow.show(); globalWindow.raise(); globalWindow.requestActivate()
    }
    Component { id: trackWindowComponent; TrackSettings {} }
    Component { id: globalWindowComponent; GlobalSettings {} }
    FileDialog {
        id: audioDialog
        objectName: "audioFileDialog"
        property string trackId
        title: "Choose audio"
        nameFilters: ["Audio files (*.wav *.mp3 *.flac *.ogg *.opus *.aiff *.aif *.m4a *.aac *.wma)", "All files (*)"]
        onAccepted: manager.loadFile(trackId, selectedFile.toString())
    }
    header: ToolBar {
        implicitHeight: 68
        background: Rectangle { color: "#191923"; border.color: "#2d2b3c" }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; spacing: 10
            Image { source: "../assets/icon.png"; sourceSize.width: 36; sourceSize.height: 36; visible: root.width >= 580 }
            Label { text: "NEXALIS"; font.pixelSize: root.width < 620 ? 14 : 18; font.bold: true; color: "#c1b8ff" }
            Label { text: manager.tracks.length + " tracks"; visible: root.width > 640; color: "#8b879f" }
            Item { Layout.fillWidth: true }
            MasterVolume { Layout.preferredWidth: Math.min(260, root.width * 0.36); Layout.minimumWidth: 144; Layout.rightMargin: root.width >= 640 ? 12 : 0 }
            ActionButton { text: "+ Track"; fill: "#7161d9"; hoverFill: "#8372ef"; onClicked: manager.addTrack() }
            ActionButton { text: "Settings"; onClicked: root.openGlobalSettings() }
        }
    }
    GridView {
        id: grid
        objectName: "trackGrid"
        anchors.fill: parent
        anchors.margins: 16
        clip: true
        model: manager.tracks
        cellWidth: width / Math.max(1, Math.floor(width / 292))
        cellHeight: Math.max(370, cellWidth)
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        delegate: TrackTile {
            required property var modelData
            track: modelData
            width: grid.cellWidth - 14
            height: grid.cellHeight - 14
            onSettingsRequested: track => root.openTrackSettings(track)
            onRemoveRequested: track => root.removeTrack(track)
            onBrowseRequested: trackId => root.chooseFile(trackId)
        }
        Label {
            anchors.centerIn: parent
            visible: manager.tracks.length === 0
            text: "Add a track to start routing audio."
            color: "#a7a3bf"
        }
    }
    footer: ToolBar {
        implicitHeight: footerLayout.implicitHeight + 22
        background: Rectangle { color: "#191923"; border.color: "#2d2b3c" }
        ColumnLayout {
            id: footerLayout
            anchors.fill: parent; anchors.margins: 11; spacing: 3
            RowLayout {
                Layout.fillWidth: true
                ActionButton { text: "Play all"; enabled: !manager.audioPending; onClicked: manager.transport("play") }
                ActionButton { text: "Pause all"; onClicked: manager.transport("pause") }
                ActionButton { text: "Stop all"; onClicked: manager.transport("stop") }
                Item { Layout.fillWidth: true }
                Label { text: manager.timelineLabel; font.family: "Consolas"; color: "#b1a7ff" }
            }
            Slider {
                id: timeline
                objectName: "sharedTimeline"
                property real pendingSeek: 0
                Layout.fillWidth: true
                from: 0; to: Math.max(1, manager.duration)
                enabled: manager.duration > 0
                Accessible.name: "All file tracks timeline"
                onPressedChanged: { if (pressed) pendingSeek = value; else manager.seek(pendingSeek) }
                onMoved: { pendingSeek = value; if (!pressed) manager.seek(value) }
                Binding { target: timeline; property: "value"; value: manager.position; when: !timeline.pressed; restoreMode: Binding.RestoreNone }
            }
            RowLayout {
                Layout.fillWidth: true
                Label { text: manager.status; Layout.fillWidth: true; elide: Text.ElideRight; font.pixelSize: 11; color: "#9793ab" }
                Label { text: manager.audioHealth; visible: root.width > 650; font.pixelSize: 11; color: "#736f87" }
            }
        }
    }
    onClosing: { if (globalWindow) globalWindow.flushPendingEdits(); manager.quit() }
}
