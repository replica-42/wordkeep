import QtQuick
import QtQuick.Controls

TabButton {
    id: tab
    implicitWidth: implicitContentWidth + 12
    width: implicitWidth
    implicitHeight: 43
    padding: 6
    font.pixelSize: Theme.textSize
    font.bold: checked
    palette.buttonText: checked ? Theme.green : Theme.ink
    background: Rectangle {
        color: tab.hovered || tab.visualFocus ? Theme.hover : "transparent"
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 2
            color: tab.checked ? Theme.green : "transparent"
        }
    }
}
