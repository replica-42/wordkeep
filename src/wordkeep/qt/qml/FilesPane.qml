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
    Item {
        id: browser
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        // 阅读时工具栏让出空间，文件页会临时变高。仅在文件数量改变时修正所选页码。
        readonly property int rowHeight: 40
        readonly property int total: pane.files.length
        readonly property int pageSize: Math.max(1, Math.floor((height - footer.implicitHeight) / rowHeight))
        function lastPage(count) { return Math.max(0, Math.floor((count - 1) / pageSize)); }
        readonly property int pages: lastPage(total) + 1
        property int selectedPage: 0
        readonly property int page: Math.min(selectedPage, pages - 1)
        readonly property int start: page * pageSize
        onTotalChanged: selectedPage = Math.min(selectedPage, lastPage(total))

        ListView {
            id: list
            objectName: "sourceFiles"
            anchors.fill: parent
            anchors.bottomMargin: footer.visible ? footer.height : 0
            clip: true
            interactive: false
            model: pane.files.slice(browser.start, browser.start + browser.pageSize)
            delegate: RowLayout {
                id: row
                required property var modelData
                required property int index
                width: list.width
                height: browser.rowHeight
                spacing: 0
                AbstractButton {
                    id: read
                    objectName: "openFile" + row.index
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.fillHeight: true
                    leftPadding: 6
                    rightPadding: 10
                    hoverEnabled: true
                    Accessible.name: "查看原文 " + row.modelData.name
                    Accessible.description: row.modelData.path
                    ToolTip.visible: hovered || visualFocus
                    ToolTip.delay: 500
                    ToolTip.text: row.modelData.path
                    onClicked: pane.api.documents.readFile(row.modelData.path)
                    background: Rectangle {
                        color: read.hovered || read.visualFocus ? Theme.hover : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 12
                        Label {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: row.modelData.name
                            font.pixelSize: Theme.textSize
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                            color: Theme.ink
                        }
                        Label {
                            text: row.modelData.count + " 篇"
                            color: Theme.muted
                            font.pixelSize: Theme.metaSize
                        }
                        Label {
                            text: pane.width < 416 ? "查看" : "查看原文"
                            color: Theme.green
                            font.pixelSize: Theme.textSize
                        }
                    }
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
        }
        PageFooter {
            id: footer
            objectName: "filePages"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            visible: browser.pages > 1
            pageData: ({
                page: browser.page,
                pages: browser.pages,
                label: "第 " + (browser.start + 1) + (list.count > 1 ? "–" + (browser.start + list.count) : "") + " 项"
            })
            onTurn: step => browser.selectedPage = browser.page + step
        }
    }
}
