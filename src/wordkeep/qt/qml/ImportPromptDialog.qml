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
        (paper.contentItem as Flickable).contentY = 0;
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
            text: "预览 AI 整理指令"
            color: Theme.green
            font.family: dialog.api.readingFamily
            font.pixelSize: Theme.readingTitleSize
            font.bold: true
        }
        Label {
            objectName: "articleDateExplanation"
            visible: dialog.api.state.hasUndated
            Layout.fillWidth: true
            text: "一篇文章可以在文件名开头写上日期，如「2026-04-03 游记.txt」。多条消息或日记可整理成一个 JSONL 文件，有日期的按日期查看，其余保留在「无日期」中。"
            wrapMode: Text.Wrap
            font.pixelSize: Theme.bodySize
            color: Theme.ink
        }
        Label {
            Layout.fillWidth: true
            text: "把指令发给常用的 AI 助手，附上原文，告诉它你想用哪些内容。拿到文件后，拖进拾言工作台即可。"
            wrapMode: Text.Wrap
            font.pixelSize: Theme.bodySize
            color: Theme.muted
        }
        Label {
            Layout.fillWidth: true
            text: "比如「只用我发的消息，保留日期，我想按月看。」"
            padding: 10
            wrapMode: Text.Wrap
            font.pixelSize: Theme.bodySize
            color: Theme.green
            background: Rectangle { color: Theme.hover; radius: Theme.controlRadius }
        }
        ScrollView {
            id: paper
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AlwaysOn
            TextArea {
                id: body
                Keys.onEscapePressed: dialog.close()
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
