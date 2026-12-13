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
    spacing: 0

    ImportPane {
        visible: !panel.reading
        Layout.fillWidth: true
        Layout.fillHeight: panel.welcome
        Layout.minimumHeight: panel.welcome ? 0 : Theme.toolbarHeight
        Layout.preferredHeight: Theme.toolbarHeight
        api: panel.api
        chooseFiles: panel.chooseFiles
        onPasteText: panel.editArticle(false)
        onPreviewPrompt: panel.previewPrompt()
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
                text: panel.work.single ? "原文" : panel.work.articles ? "文章   " + panel.work.scopeCount : "记录   " + panel.api.postPage.count
            }
        }
        Item {
            Layout.fillWidth: true
        }
        ActionButton {
            objectName: "analyzePosts"
            enabled: panel.work.canAnalyze
            primary: !panel.work.analyzed || panel.work.stale
            text: panel.work.job === "analyze" ? "正在分析…" : !primary ? "重新分析" : panel.work.single ? "分析全文" : "分析 " + panel.work.scopeCount + (panel.work.articles ? " 篇" : " 条")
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
                onPreviewPrompt: panel.previewPrompt()
            }
        }
    }
}
