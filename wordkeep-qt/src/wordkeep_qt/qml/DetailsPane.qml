import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    required property var chooseFiles
    signal editArticle(bool update)
    signal previewPrompt()
    readonly property var articles: api.articles.state
    readonly property bool reading: articles.reading
    readonly property var work: api.state
    readonly property bool welcome: !work.filename
    // Keep room for the welcome text when the user narrows the left pane.
    readonly property real inset: welcome ? Math.max(14, Math.min(width * 0.09, (width - 264) / 2)) : 0
    spacing: 0

    Item {
        visible: panel.welcome
        Layout.fillHeight: true
        Layout.preferredHeight: 180
    }
    ColumnLayout {
        visible: panel.welcome
        Layout.fillWidth: true
        Layout.leftMargin: panel.inset
        Layout.rightMargin: panel.inset
        Layout.bottomMargin: 26
        spacing: 12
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
            Layout.topMargin: 18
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
            text: "打开博文或文章，点选词语重读原文。"
            font.pixelSize: 15
            lineHeight: 1.5
            color: Theme.muted
        }
    }

    RowLayout {
        visible: !panel.reading
        Layout.preferredHeight: Theme.toolbarHeight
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
            enabled: !panel.work.busy
            onClicked: panel.work.articles ? appendMenu.open() : panel.chooseFiles(false, false)
            ActionMenu {
                id: appendMenu
                y: parent.height + 4
                Action { objectName: "appendFile"; text: "选择文件…"; onTriggered: panel.chooseFiles(true, false) }
                Action { text: "选择文件夹…"; onTriggered: panel.chooseFiles(true, true) }
                Action { objectName: "appendPaste"; text: "粘贴文章…"; onTriggered: panel.editArticle(false) }
            }
        }
        ActionButton {
            objectName: "sourceMenu"
            square: !panel.work.articles
            flat: true
            text: panel.work.articles ? "替换全部…" : ""
            enabled: !panel.work.busy
            Accessible.name: panel.work.articles ? "替换全部" : "更多输入方式"
            icon.source: panel.work.articles ? "" : "../assets/arrow-down.svg"
            onClicked: panel.work.articles ? replaceMenu.open() : openMenu.open()
            ActionMenu {
                id: openMenu
                y: parent.height + 4
                Action { text: "打开文件夹…"; onTriggered: panel.chooseFiles(false, true) }
                Action { text: "粘贴文章…"; onTriggered: panel.editArticle(false) }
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
            enabled: !panel.work.busy
            text: "粘贴文章…"
            onClicked: panel.editArticle(false)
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
            text: "共 " + panel.work.totalPosts + " 篇"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
    }
    Label {
        visible: panel.welcome
        Layout.leftMargin: panel.inset
        Layout.topMargin: 10
        Layout.fillWidth: true
        Layout.rightMargin: panel.inset
        wrapMode: Text.Wrap
        text: "也可拖入文件、文件夹或 ZIP\n博文  JSONL、NDJSON\n文章  TXT、MD、DOC、DOCX"
        lineHeight: 1.45
        color: Theme.muted
        font.pixelSize: Theme.metaSize
    }
    ColumnLayout {
        visible: panel.welcome
        Layout.fillWidth: true
        Layout.leftMargin: panel.inset
        Layout.rightMargin: panel.inset
        Layout.topMargin: panel.height < 650 ? 18 : 26
        spacing: 10
        Divider {
            Layout.fillWidth: true
            Layout.bottomMargin: 10
        }
        Label {
            Layout.fillWidth: true
            text: "想用聊天记录或日记做词云？"
            color: Theme.green
            font.family: panel.api.readingFamily
            font.pixelSize: Math.min(Theme.titleSize, Math.floor(width / 13))
            font.bold: true
            wrapMode: Text.Wrap
        }
        Label {
            Layout.fillWidth: true
            text: "让 AI 助手把原文整理成可导入的文件。"
            color: Theme.muted
            font.pixelSize: Theme.bodySize
            wrapMode: Text.Wrap
            lineHeight: 1.35
        }
        ActionButton {
            objectName: "previewImportPrompt"
            text: "预览整理指令…"
            controlHeight: 36
            leftPadding: 14
            enabled: !panel.work.busy
            onClicked: panel.previewPrompt()
        }
    }
    Item {
        visible: panel.welcome
        Layout.fillHeight: true
        Layout.preferredHeight: 140
    }

    GridLayout {
        visible: !panel.welcome && !panel.work.articles
        Layout.fillWidth: true
        Layout.bottomMargin: 4
        columns: width >= 365 ? 4 : 3
        columnSpacing: 4
        rowSpacing: 4
        enabled: !panel.work.busy && panel.work.filename !== ""
        ComboField {
            objectName: "analysisYear"
            Layout.columnSpan: parent.columns === 3 ? 3 : 1
            Layout.preferredWidth: 104
            Accessible.name: "分析年份"
            model: panel.work.years.concat(["全部年份"])
            currentIndex: panel.work.analysisYear ? model.indexOf(panel.work.analysisYear) : panel.work.fullFile ? count - 1 : -1
            restingText: currentIndex < 0 ? "按年筛选" : currentIndex === count - 1 ? currentText : currentText + " 年"
            onActivated: index => {
                if (index === count - 1)
                    panel.api.showAllYears();
                else
                    panel.api.setAnalysisYear(model[index]);
            }
        }
        DateField {
            objectName: "dateStart"
            Layout.fillWidth: true
            fieldName: "开始日期"
            dateText: panel.work.start
            onEdited: value => panel.api.setDates(value, panel.work.end)
        }
        Label {
            text: "至"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        DateField {
            objectName: "dateEnd"
            Layout.fillWidth: true
            fieldName: "结束日期"
            dateText: panel.work.end
            onEdited: value => panel.api.setDates(panel.work.start, value)
        }
    }
    RowLayout {
        visible: !panel.welcome && !panel.reading
        Layout.fillWidth: true
        Layout.preferredHeight: 43
        Tabs {
            id: details
            currentIndex: panel.work.detailIndex
            onCurrentIndexChanged: {
                if (currentIndex !== panel.work.detailIndex && currentIndex >= 0)
                    panel.api.setDetailTab(currentIndex);
            }
            TabLabel {
                text: "词频   " + panel.work.numTerms
            }
            TabLabel {
                objectName: "sourcesTab"
                text: panel.work.single ? "原文" : panel.work.articles ? "文章   " + panel.work.scopeCount : "博文   " + panel.api.postPage.count
            }
        }
        Item {
            Layout.fillWidth: true
        }
        ActionButton {
            objectName: "analyzePosts"
            enabled: panel.work.canAnalyze
            primary: !panel.work.analyzed || panel.work.stale
            text: panel.work.job === "analyze" ? "正在分析…" : !primary ? "重新分析" : panel.work.single ? "分析全文" : "分析 " + panel.work.scopeCount + " 篇"
            onClicked: panel.api.analyze()
        }
    }
    Divider {
        visible: !panel.welcome
        Layout.fillWidth: true
    }
    Label {
        Layout.fillWidth: true
        visible: panel.work.invalid
        padding: 8
        wrapMode: Text.WordWrap
        color: Theme.error
        text: "请选择有效的起止日期，开始日期不能晚于结束日期。"
    }
    Label {
        Layout.fillWidth: true
        visible: !panel.reading && (panel.work.stale || !!panel.articles.reason)
        padding: 8
        color: Theme.noticeInk
        text: panel.articles.reason ? panel.articles.reason + (panel.work.single ? "，请分析全文。" : "，请分析全部 " + panel.work.scopeCount + " 篇。") : panel.work.staleReason + "，请重新分析。"
        wrapMode: Text.Wrap
        background: Rectangle {
            color: Theme.notice
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: 8
        implicitHeight: 38
        visible: panel.work.selectionLabel !== ""
        color: Theme.selection
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 4
            Label {
                Layout.fillWidth: true
                objectName: "activeFilter"
                text: panel.work.selectionLabel
                color: Theme.green
                elide: Text.ElideRight
            }
            ActionButton {
                objectName: "clearFilter"
                enabled: !panel.work.busy
                text: "回到全年"
                onClicked: panel.api.clearSelection()
            }
        }
    }

    StackLayout {
        visible: !panel.welcome
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: panel.reading ? 1 : panel.work.detailIndex
        Item {
            TermList {
                id: terms
                anchors.fill: parent
                visible: panel.work.hasTerms
                api: panel.api
            }
            EmptyState {
                objectName: "emptyTerms"
                visible: !panel.work.hasTerms && !panel.work.stale
                title: panel.work.analyzed ? "这次没有找到合适的词" : "尚未分析词频"
                hint: terms.pageData.emptyHint
                ActionButton {
                    objectName: "emptyTermsSettings"
                    visible: panel.work.analyzed
                    enabled: !panel.work.busy
                    text: "去设置"
                    flat: true
                    leftPadding: 4
                    onClicked: panel.api.openSettings(0)
                }
            }
        }
        Item {
            PostList {
                visible: !panel.work.articles
                anchors.fill: parent
                api: panel.api
            }
            ArticlePane {
                visible: panel.work.articles
                anchors.fill: parent
                api: panel.api
                onEditArticle: panel.editArticle(true)
            }
        }
    }
}
