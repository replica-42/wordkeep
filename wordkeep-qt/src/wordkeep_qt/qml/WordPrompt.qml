import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var prompt
    required property string readingFamily
    signal choice(string action)
    parent: Overlay.overlay
    anchors.centerIn: parent
    z: 100
    width: 440
    padding: 20
    modal: true
    focus: true
    visible: !!prompt.title
    closePolicy: Popup.NoAutoClose
    background: Rectangle {
        color: Theme.surface
        radius: 8
        border.color: Theme.line
    }
    Shortcut {
        sequence: "Escape"
        enabled: dialog.visible
        onActivated: dialog.choice("cancel")
    }
    contentItem: ColumnLayout {
        spacing: 12
        Label {
            Layout.fillWidth: true
            text: dialog.prompt.title ?? ""
            font.family: dialog.readingFamily
            font.pixelSize: Theme.titleSize
            font.bold: true
            color: Theme.green
            wrapMode: Text.Wrap
        }
        Label {
            Layout.fillWidth: true
            text: dialog.prompt.message ?? ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 10
            elide: Text.ElideRight
            color: Theme.ink
            lineHeight: 1.35
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.prompt.error
            text: dialog.prompt.error ?? ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.error
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 8
            ActionButton {
                objectName: dialog.objectName + "Cancel"
                text: dialog.prompt.cancel ?? "取消"
                onClicked: dialog.choice("cancel")
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: dialog.objectName + "Other"
                visible: !!dialog.prompt.other
                text: dialog.prompt.other ?? ""
                onClicked: dialog.choice(dialog.prompt.action)
            }
            ActionButton {
                objectName: dialog.objectName + "Save"
                text: dialog.prompt.accept ?? "保存"
                primary: true
                onClicked: dialog.choice("save")
            }
        }
    }
}
