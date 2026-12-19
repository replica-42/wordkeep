import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property string readingFamily
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(480, parent.width - 48)
    padding: 20
    modal: true
    focus: true
    onOpened: closeButton.forceActiveFocus()
    Overlay.modal: Rectangle { color: Theme.modalScrim }
    background: Rectangle {
        color: Theme.surface
        border.color: Theme.line
        radius: 8
    }
    contentItem: ColumnLayout {
        spacing: 12
        Label {
            text: "如何按日期查看？"
            color: Theme.green
            font.family: dialog.readingFamily
            font.pixelSize: Theme.titleSize
            font.bold: true
        }
        Label {
            objectName: "articleDateExplanation"
            Layout.fillWidth: true
            text: "给文件名加上日期，例如「2026-04-03 游记.txt」。Markdown 文章也可以在文档头填写 date。\n\n聊天记录或日记可以整理成 JSONL 文件，每条记录单独填写日期。没有日期的内容仍会保留在「无日期」中。\n\n要更新已导入的文章，请先从工作台移除原来的文章，再导入带日期的文件。"
            wrapMode: Text.Wrap
            lineHeight: 1.25
            font.pixelSize: Theme.bodySize
            color: Theme.ink
        }
        ActionButton {
            id: closeButton
            objectName: "closeDateHelp"
            Layout.alignment: Qt.AlignRight
            text: "关闭"
            Keys.onEscapePressed: dialog.close()
            onClicked: dialog.close()
        }
    }
}
