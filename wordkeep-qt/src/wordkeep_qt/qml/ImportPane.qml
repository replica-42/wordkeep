import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: panel
    required property var api
    required property var chooseFiles
    signal pasteText()
    signal previewPrompt()
    readonly property var work: api.state
    readonly property bool welcome: !work.filename
    readonly property bool compact: height < 700
    readonly property real inset: welcome ? Math.max(14, Math.min(width * 0.09, (width - 264) / 2)) : 0

    clip: true
    topPadding: welcome ? 8 : 0
    bottomPadding: topPadding
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    ColumnLayout {
        width: panel.availableWidth
        // Expand downwards without moving the disclosure button when space allows.
        readonly property real room: Math.max(0, panel.availableHeight - height)
        y: Math.round(Math.min(room, (room + help.expansionHeight) / 2))
        spacing: 0
        ColumnLayout {
            visible: panel.welcome
            Layout.fillWidth: true
            Layout.leftMargin: panel.inset
            Layout.rightMargin: panel.inset
            Layout.bottomMargin: panel.compact ? 10 : 24
            spacing: panel.compact ? 6 : 12
            RowLayout {
                spacing: 10
                Image {
                    source: "../assets/wordkeep.png"
                    sourceSize: Qt.size(88, 88)
                    Layout.preferredWidth: 44
                    Layout.preferredHeight: 44
                }
                Label {
                    text: "拾言"
                    color: Theme.green
                    font.family: panel.api.readingFamily
                    font.pixelSize: 22
                    font.bold: true
                    font.letterSpacing: 2
                }
                Label {
                    text: "WORDKEEP"
                    font.letterSpacing: 2
                    font.pixelSize: 11
                    color: Theme.muted
                }
            }
            Label {
                Layout.topMargin: panel.compact ? 6 : 16
                Layout.fillWidth: true
                text: "你最常写下哪些词？"
                font.family: panel.api.readingFamily
                font.pixelSize: Math.max(22, Math.min(40, width / 9))
                font.weight: Font.DemiBold
                color: Theme.darkGreen
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: "用一段文字或多篇文章做词云。"
                font.pixelSize: 15
                lineHeight: 1.3
                color: Theme.muted
            }
        }

        RowLayout {
            Layout.preferredHeight: Theme.toolbarHeight
            Layout.minimumHeight: Theme.toolbarHeight
            Layout.leftMargin: panel.inset
            Layout.fillWidth: true
            spacing: 8
            ActionButton {
                objectName: "importPosts"
                icon.source: panel.work.articles ? "" : "../assets/folder-open.svg"
                text: panel.work.articles ? "＋ 追加文章" : "打开文件…"
                primary: panel.welcome
                controlHeight: panel.welcome ? 38 : Theme.controlHeight
                leftPadding: panel.welcome ? 16 : 10
                enabled: panel.work.canImport
                onClicked: panel.work.articles ? appendMenu.open() : panel.chooseFiles(false, false)
                ActionMenu {
                    id: appendMenu
                    y: parent.height + 4
                    Action { objectName: "appendFile"; text: "选择文件…"; onTriggered: panel.chooseFiles(true, false) }
                    Action { text: "选择文件夹…"; onTriggered: panel.chooseFiles(true, true) }
                    Action { objectName: "appendPaste"; text: "粘贴文字…"; onTriggered: panel.pasteText() }
                }
            }
            ActionButton {
                objectName: "sourceMenu"
                Layout.leftMargin: panel.welcome ? 1 - parent.spacing : 0
                controlHeight: panel.welcome ? 38 : Theme.controlHeight
                square: !panel.work.articles
                primary: panel.welcome
                flat: !panel.welcome
                text: panel.work.articles ? "替换全部…" : ""
                enabled: panel.work.canImport
                Accessible.name: panel.work.articles ? "替换全部" : "更多输入方式"
                icon.source: panel.work.articles ? "" : "../assets/arrow-down.svg"
                onClicked: {
                    if (panel.work.articles)
                        replaceMenu.open();
                    else if (panel.welcome)
                        folderMenu.open();
                    else
                        openMenu.open();
                }
                ActionMenu {
                    id: folderMenu
                    y: parent.height + 4
                    Action { objectName: "openFolder"; text: "打开文件夹…"; onTriggered: panel.chooseFiles(false, true) }
                }
                ActionMenu {
                    id: openMenu
                    y: parent.height + 4
                    width: 180
                    Action { text: "打开文件夹…"; onTriggered: panel.chooseFiles(false, true) }
                    Action { text: "粘贴文字…"; onTriggered: panel.pasteText() }
                    Action { objectName: "blogImportPrompt"; text: "预览 AI 整理指令…"; onTriggered: panel.previewPrompt() }
                }
                ActionMenu {
                    id: replaceMenu
                    y: parent.height + 4
                    width: 198
                    Action { text: "替换全部…"; onTriggered: panel.chooseFiles(false, false) }
                    Action { text: "用文件夹替换全部…"; onTriggered: panel.chooseFiles(false, true) }
                }
            }
            ActionButton {
                objectName: "pasteArticle"
                visible: panel.welcome
                flat: true
                enabled: panel.work.canImport
                text: "粘贴文字…"
                onClicked: panel.pasteText()
            }
            Label {
                Layout.fillWidth: true
                visible: !panel.welcome
                Layout.minimumWidth: 0
                text: panel.work.articles ? "" : panel.work.filename
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: Theme.metaSize
                color: Theme.muted
                HoverHandler {
                    id: fileHover
                }
                ToolTip.visible: fileHover.hovered && !panel.welcome
                ToolTip.text: panel.work.fileHint
            }
            Label {
                visible: !panel.welcome && !panel.work.articles
                text: "共 " + panel.work.totalPosts + " 条"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
        }
        ImportHelp {
            id: help
            visible: panel.welcome
            Layout.fillWidth: true
            Layout.leftMargin: panel.inset
            Layout.rightMargin: panel.inset
            Layout.topMargin: 8
            compact: panel.compact
            readingFamily: panel.api.readingFamily
            enabled: panel.work.canImport
            onPreviewPrompt: panel.previewPrompt()
        }
    }
}
