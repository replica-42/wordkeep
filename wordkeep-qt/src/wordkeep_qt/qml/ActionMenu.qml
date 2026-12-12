import QtQuick
import QtQuick.Controls

Menu {
    popupType: Popup.Item
    width: 154
    margins: 8
    padding: 5
    spacing: 2

    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.margins: -2
            anchors.topMargin: 1
            anchors.bottomMargin: -5
            radius: 11
            color: Theme.menuShadow
        }
        Rectangle {
            anchors.fill: parent
            radius: 9
            color: Theme.paper
            border.color: Theme.line
        }
    }

    delegate: MenuItem {
        id: entry
        objectName: action ? action.objectName : ""
        implicitHeight: 34
        padding: 0
        leftPadding: 10
        rightPadding: 10
        hoverEnabled: true
        readonly property bool active: enabled && (highlighted || hovered || visualFocus)

        background: Rectangle {
            radius: 5
            color: entry.down ? Theme.selection : entry.active ? Theme.hover : "transparent"
        }
        contentItem: Row {
            spacing: 9
            opacity: entry.enabled ? 1 : 0.45
            Image {
                anchors.verticalCenter: parent.verticalCenter
                source: entry.icon.source
                sourceSize: Qt.size(16, 16)
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                text: entry.text
                color: entry.active ? Theme.darkGreen : Theme.ink
                font.pixelSize: Theme.textSize
            }
        }
    }
}
