import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    required property var chooseFiles
    signal dateHelpRequested()
    readonly property bool reading: api.documents.state.reading
    readonly property var work: api.state
    readonly property bool welcome: !work.filename
    readonly property var files: api.imports.files
    readonly property bool showCounts: width >= 416
    spacing: 0

    function findDocuments() {
        api.closeReader();
        api.setDetailTab(1);
        documents.focusSearch();
    }

    ImportPane {
        visible: !panel.reading
        Layout.fillWidth: true
        Layout.fillHeight: panel.welcome
        Layout.minimumHeight: panel.welcome ? 0 : Theme.toolbarHeight
        Layout.preferredHeight: Theme.toolbarHeight
        api: panel.api
        chooseFiles: panel.chooseFiles
    }

    GridLayout {
        visible: !panel.reading && panel.work.hasDates
        Layout.fillWidth: true
        Layout.bottomMargin: 4
        columns: width >= 365 ? 4 : 3
        columnSpacing: 4
        rowSpacing: 4
        enabled: (!panel.work.busy || panel.work.job === "aggregate") && panel.work.filename !== ""
        ComboField {
            objectName: "analysisYear"
            Layout.columnSpan: parent.columns === 3 ? 3 : 1
            Layout.preferredWidth: 104
            Accessible.name: "分析范围"
            model: ["全部内容"].concat(panel.work.hasUndated ? ["无日期"] : [], panel.work.years)
            currentIndex: panel.work.fullFile ? 0 : panel.work.undated ? 1 : model.indexOf(panel.work.analysisYear)
            restingText: currentIndex < 0 ? "按年筛选" : panel.work.years.includes(currentText) ? currentText + " 年" : currentText
            onActivated: index => {
                if (index === 0)
                    panel.api.showAllYears();
                else if (model[index] === "无日期")
                    panel.api.showUndated();
                else
                    panel.api.setAnalysisYear(model[index]);
            }
        }
        DateField {
            objectName: "dateStart"
            Layout.fillWidth: true
            fieldName: "开始日期"
            hasDraft: panel.work.invalid
            dateText: panel.work.start
            initialDate: panel.work.firstDate
            onEditing: value => panel.api.draftDates(value, panel.work.end)
            onEdited: value => panel.api.setDates(value, panel.work.end || panel.work.lastDate)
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
            hasDraft: panel.work.invalid
            dateText: panel.work.end
            initialDate: panel.work.lastDate
            onEditing: value => panel.api.draftDates(panel.work.start, value)
            onEdited: value => panel.api.setDates(panel.work.start || panel.work.firstDate, value)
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
                text: panel.showCounts ? "词频   " + panel.work.numTerms : "词频"
            }
            TabLabel {
                objectName: "sourcesTab"
                text: panel.showCounts ? "原文   " + panel.work.scopeCount : "原文"
            }
            TabLabel {
                objectName: "filesTab"
                text: panel.showCounts ? "文件   " + panel.files.length : "文件"
            }
        }
        Item {
            Layout.fillWidth: true
        }
        ActionButton {
            objectName: "analyzePosts"
            enabled: panel.work.canAnalyze
            primary: !panel.work.analyzed
            text: panel.work.job === "analyze" ? "正在分析…"
                : panel.work.analyzed ? "已分析"
                : panel.work.aggregating ? "汇总中…"
                : panel.work.partial ? "补充分析 " + panel.work.missingCount + " 篇"
                : panel.work.single ? "分析全文"
                : "分析 " + panel.work.scopeCount + " 篇"
            onClicked: panel.api.analyze()
        }
    }
    Divider {
        visible: !panel.welcome
        Layout.fillWidth: true
    }
    Label {
        Layout.fillWidth: true
        visible: !panel.reading && panel.work.invalid
        padding: 8
        wrapMode: Text.WordWrap
        color: Theme.error
        text: "请选择有效的起止日期，开始日期不能晚于结束日期。"
    }
    Label {
        Layout.fillWidth: true
        visible: !panel.reading && panel.work.stale
        padding: 8
        color: Theme.noticeInk
        text: panel.work.staleReason + "，请重新分析。"
        wrapMode: Text.Wrap
        background: Rectangle {
            color: Theme.notice
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: 8
        implicitHeight: 38
        visible: !panel.reading && panel.work.selectionLabel !== ""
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
                visible: !panel.work.hasTerms
                title: panel.work.aggregating ? "正在汇总词频…"
                    : panel.work.stale ? "等待重新分析"
                    : panel.work.analyzed ? "这次没有找到合适的词"
                    : "尚未分析词频"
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
        DocumentPane {
            id: documents
            api: panel.api
            onDateHelpRequested: panel.dateHelpRequested()
        }
        FilesPane {
            files: panel.files
            api: panel.api
            chooseFiles: panel.chooseFiles
        }
    }
}
