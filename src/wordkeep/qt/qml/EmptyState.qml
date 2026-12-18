import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: state
    required property string title
    property string hint: ""
    anchors.top: parent.top
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.leftMargin: 4
    anchors.rightMargin: 4
    anchors.topMargin: 24
    spacing: 8
    Label {
        text: state.title
        font.bold: true
        font.pixelSize: Theme.sectionSize
        color: Theme.green
    }
    Label {
        Layout.fillWidth: true
        visible: text.length > 0
        wrapMode: Text.Wrap
        lineHeight: 1.4
        text: state.hint
        color: Theme.muted
        font.pixelSize: Theme.textSize
    }
}
