import QtQuick
import QtQuick.Controls

TextField {
    id: control
    implicitHeight: Theme.controlHeight
    padding: 0
    leftPadding: 8
    rightPadding: 8
    color: Theme.ink
    placeholderTextColor: Theme.muted
    selectionColor: Theme.selection
    selectedTextColor: Theme.ink
    font.pixelSize: Theme.textSize
    verticalAlignment: TextInput.AlignVCenter

    background: Rectangle {
        radius: Theme.controlRadius
        color: control.enabled ? Theme.paper : Theme.disabled
        border.color: control.activeFocus ? Theme.green : control.enabled ? Theme.fieldBorder : Theme.line
        border.width: control.activeFocus ? 2 : 1
    }
}
