import QtQuick
import QtQuick.Window

Window {
    id: root
    objectName: "loadingWindow"
    width: 560; height: 260
    visible: true
    title: "Audio Router — Loading"
    readonly property bool artworkReady: logo.status === Image.Ready && wheel.status === Image.Ready
    flags: Qt.SplashScreen | Qt.FramelessWindowHint
    color: "#16161f"
    x: Screen.virtualX + (Screen.width - width) / 2
    y: Screen.virtualY + (Screen.height - height) / 2
    onClosing: event => { if (startup.busy) event.accepted = false }
    Rectangle {
        anchors.fill: parent
        color: "#16161f"
        border.color: "#514561"
        border.width: 1
        Image {
            id: logo
            objectName: "loadingIcon"
            x: 24; y: 36; width: 188; height: 188
            source: "../assets/icon.png"
            fillMode: Image.PreserveAspectFit
        }
        Text {
            x: 226; y: 42; width: 310
            text: "AUDIO ROUTER"
            font.family: "Segoe UI"; font.pixelSize: 22; font.bold: true
            color: "#ddc0ff"
            horizontalAlignment: Text.AlignHCenter
        }
        Image {
            id: wheel
            objectName: "loadingWheel"
            x: 349; y: 94; width: 64; height: 64
            source: "../assets/loading-wheel.png"
            fillMode: Image.PreserveAspectFit
            smooth: false
            RotationAnimation on rotation {
                from: 0; to: 360; duration: 1100
                loops: Animation.Infinite
                running: root.visible && startup.busy
            }
        }
        Text {
            objectName: "loadingStatus"
            x: 226; y: 178; width: 310; height: 56
            text: startup.status
            color: "#bdb4cd"
            font.family: "Segoe UI"; font.pixelSize: 13
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }
}
