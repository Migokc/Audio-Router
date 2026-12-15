import QtQuick

NumberSetting {
    objectName: "masterVolume"
    title: "Master volume"
    value: manager.settings.master_gain
    onEdited: value => manager.setValue("master_gain", value)
}
