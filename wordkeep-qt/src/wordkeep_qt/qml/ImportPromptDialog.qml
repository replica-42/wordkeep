import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var api
    property var prompt: ({})

    function showPrompt() {
        prompt = api.importPrompt();
        if (prompt.text)
            open();
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(680, parent.width - 48)
    height: Math.min(600, parent.height - 48)
    padding: 20
    modal: true
    focus: true
    onOpened: {
        body.cursorPosition = 0;
        body.deselect();
        paper.contentItem.contentY = 0;
        body.forceActiveFocus();
    }
    onClosed: copied.stop()
    Overlay.modal: Rectangle { color: Theme.modalScrim }
    background: Rectangle {
        color: Theme.surface
        border.color: Theme.line
        radius: 8
    }
    Timer {
        id: copied
        interval: 3000
    }
    contentItem: ColumnLayout {
        spacing: 12
        Label {
            text: "预览整理指令"
            color: Theme.green
            font.family: dialog.api.readingFamily
            font.pixelSize: Theme.readingTitleSize
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            text: "把指令发给常用的 AI 助手，再告诉它你想用哪些文字做词云。"
            wrapMode: Text.Wrap
            font.pixelSize: Theme.bodySize
            color: Theme.muted
        }
        ScrollView {
            id: paper
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AlwaysOn
            TextArea {
                id: body
                objectName: "importPromptBody"
                Accessible.name: "整理指令正文"
                text: dialog.prompt.preview ?? ""
                textFormat: TextEdit.RichText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                padding: 16
                rightPadding: 24
                font.pixelSize: Theme.bodySize
                color: Theme.ink
                background: Rectangle { color: Theme.paper; border.color: Theme.line }
            }
        }
        Divider { Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label {
                objectName: "promptCopyFeedback"
                Layout.fillWidth: true
                text: copied.running ? "已复制，请粘贴到 AI 助手。" : ""
                color: Theme.green
            }
            ActionButton {
                objectName: "closeImportPrompt"
                text: "关闭"
                onClicked: dialog.close()
            }
            ActionButton {
                objectName: "copyImportPrompt"
                text: "复制指令"
                primary: true
                icon.source: "../assets/copy.svg"
                onClicked: {
                    dialog.api.copy(dialog.prompt.text);
                    copied.restart();
                }
            }
        }
    }
}
