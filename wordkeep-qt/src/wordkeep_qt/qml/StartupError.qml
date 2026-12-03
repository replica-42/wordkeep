import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    required property string message
    width: 480
    height: 220
    title: "无法打开 Wordkeep"
    visible: true
    color: Theme.surface
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        Label {
            Layout.fillWidth: true
            Layout.fillHeight: true
            textFormat: Text.PlainText
            text: window.message
            color: Theme.error
            wrapMode: Text.Wrap
        }
        ActionButton {
            Layout.alignment: Qt.AlignRight
            text: "关闭"
            onClicked: window.close()
        }
    }
}
