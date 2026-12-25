import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    required property var files
    required property var chooseFiles
    readonly property var work: api.state
    spacing: 0

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        Label {
            Layout.fillWidth: true
            Layout.leftMargin: 6
            text: "全部 " + pane.files.length + " 个文件 · " + pane.work.totalPosts + " 篇原文"
            font.pixelSize: Theme.metaSize
            color: Theme.muted
            wrapMode: Text.Wrap
        }
        ActionButton {
            objectName: "replaceMenu"
            text: "替换全部…"
            flat: true
            enabled: pane.work.canImport
            onClicked: replace.open()
            ActionMenu {
                id: replace
                x: parent.width - width
                y: parent.height + 4
                Action { objectName: "replaceFiles"; text: "选择文件…"; onTriggered: pane.chooseFiles(false, false) }
                Action { text: "选择文件夹…"; onTriggered: pane.chooseFiles(false, true) }
            }
        }
    }
    Divider { Layout.fillWidth: true }
    ListView {
        id: list
        objectName: "sourceFiles"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        clip: true
        model: pane.files
        ScrollBar.vertical: ScrollBar {}
        delegate: Item {
            id: row
            required property var modelData
            required property int index
            width: list.width - 10
            height: 66
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 6
                spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        text: row.modelData.name
                        font.pixelSize: Theme.bodySize
                        font.weight: Font.Medium
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        color: Theme.ink
                    }
                    Label {
                        Layout.fillWidth: true
                        text: row.modelData.directory
                        font.pixelSize: Theme.metaSize
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        color: Theme.muted
                        ToolTip.visible: pathHover.hovered
                        ToolTip.text: row.modelData.path
                        HoverHandler { id: pathHover }
                    }
                }
                Label {
                    text: row.modelData.count + " 篇"
                    color: Theme.muted
                }
                ActionButton {
                    objectName: "removeFile" + row.index
                    flat: true
                    danger: true
                    text: "移除"
                    enabled: pane.work.canRemoveFile
                    Accessible.name: "移除文件 " + row.modelData.name
                    onClicked: pane.api.imports.removeFile(row.modelData.path)
                }
            }
            Divider { anchors.bottom: parent.bottom; width: parent.width; color: Theme.faint }
        }
    }
}
