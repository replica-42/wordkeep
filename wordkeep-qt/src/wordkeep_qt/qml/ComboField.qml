import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    implicitHeight: Theme.controlHeight
    font.pixelSize: Theme.textSize
    palette.text: Theme.ink
    palette.buttonText: Theme.ink
    palette.base: Theme.paper
    palette.highlight: Theme.selection
    palette.highlightedText: Theme.ink
    background: Rectangle {
        radius: 4
        color: control.enabled ? Theme.paper : Theme.disabled
        border.color: control.activeFocus ? Theme.green : Theme.border
        border.width: control.visualFocus ? 2 : 1
    }
}
