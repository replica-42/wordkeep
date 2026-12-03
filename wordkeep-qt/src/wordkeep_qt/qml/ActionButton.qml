import QtQuick
import QtQuick.Controls

Button {
    id: control

    property bool primary: false
    property bool danger: false
    property bool square: false
    property int controlHeight: Theme.controlHeight
    readonly property color foreground: !enabled ? Theme.muted : primary || down ? Theme.paper : danger ? Theme.error : Theme.green

    implicitHeight: controlHeight
    implicitWidth: square ? implicitHeight : Math.max(42, implicitContentWidth + 22)
    padding: 0
    leftPadding: square ? 0 : 10
    rightPadding: leftPadding
    font.pixelSize: Theme.textSize
    icon.width: 16
    icon.height: 16
    display: square ? AbstractButton.IconOnly : AbstractButton.TextBesideIcon
    hoverEnabled: true
    palette.buttonText: foreground
    icon.color: foreground

    background: Rectangle {
        radius: control.square ? 6 : height / 2
        color: !control.enabled ? (control.flat ? "transparent" : Theme.disabled) : control.primary ? (control.hovered ? Theme.darkGreen : Theme.green) : control.down ? Theme.green : control.hovered || control.visualFocus ? Theme.hover : control.flat ? "transparent" : Theme.paper
        border.color: control.visualFocus ? Theme.green : control.primary || control.flat ? "transparent" : control.danger ? "#bb8078" : Theme.border
        border.width: control.visualFocus ? 2 : 1
    }
}
