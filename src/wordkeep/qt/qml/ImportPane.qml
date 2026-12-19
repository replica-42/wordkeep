import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: panel
    required property var api
    required property var chooseFiles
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
        // 空间足够时向下展开，保持按钮位置。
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
                icon.source: panel.welcome ? "../assets/folder-open.svg" : ""
                text: panel.welcome ? "打开文件…" : "＋ 追加"
                primary: panel.welcome
                controlHeight: panel.welcome ? 38 : Theme.controlHeight
                leftPadding: panel.welcome ? 16 : 10
                enabled: panel.work.canImport
                onClicked: panel.welcome ? panel.chooseFiles(false, false) : appendMenu.open()
                ActionMenu {
                    id: appendMenu
                    y: parent.height + 4
                    Action { objectName: "appendFile"; text: "选择文件…"; onTriggered: panel.chooseFiles(true, false) }
                    Action { text: "选择文件夹…"; onTriggered: panel.chooseFiles(true, true) }
                }
            }
            ActionButton {
                objectName: "sourceMenu"
                Layout.leftMargin: panel.welcome ? 1 - parent.spacing : 0
                controlHeight: panel.welcome ? 38 : Theme.controlHeight
                square: true
                primary: panel.welcome
                flat: !panel.welcome
                enabled: panel.work.canImport
                Accessible.name: panel.welcome ? "更多输入方式" : "替换全部或预览整理指令"
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                icon.source: "../assets/arrow-down.svg"
                onClicked: panel.welcome ? folderMenu.open() : openMenu.open()
                ActionMenu {
                    id: folderMenu
                    y: parent.height + 4
                    Action { objectName: "openFolder"; text: "打开文件夹…"; onTriggered: panel.chooseFiles(false, true) }
                }
                ActionMenu {
                    id: openMenu
                    y: parent.height + 4
                    width: 198
                    Action { objectName: "replaceFiles"; text: "替换全部…"; onTriggered: panel.chooseFiles(false, false) }
                    Action { text: "用文件夹替换全部…"; onTriggered: panel.chooseFiles(false, true) }
                    Action { objectName: "blogImportPrompt"; text: "预览 AI 整理指令…"; onTriggered: panel.previewPrompt() }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !panel.welcome && !(panel.work.hasDates && panel.work.hasUndated)
                Layout.minimumWidth: 0
                text: panel.work.filename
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
                objectName: "dateCoverage"
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                visible: panel.work.hasDates && panel.work.hasUndated
                text: "共 " + panel.work.totalPosts + " " + panel.work.unit + " · 有日期 " + panel.work.datedCount + " · 无日期 " + panel.work.undatedCount
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
            Label {
                visible: panel.work.singleRecordFile && !(panel.work.hasDates && panel.work.hasUndated)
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
