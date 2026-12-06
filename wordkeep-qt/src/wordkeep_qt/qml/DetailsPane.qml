import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    required property var choosePosts
    required property var openSettings
    readonly property var work: api.state
    spacing: 0

    RowLayout {
        Layout.preferredHeight: Theme.toolbarHeight
        Layout.fillWidth: true
        spacing: 8
        ActionButton {
            objectName: "importPosts"
            icon.source: "../assets/folder-open.svg"
            text: "导入博文…"
            enabled: !panel.work.busy
            onClicked: panel.choosePosts()
        }
        Label {
            Layout.fillWidth: true
            text: panel.work.filename
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.pixelSize: Theme.metaSize
            color: Theme.muted
            HoverHandler {
                id: fileHover
            }
            ToolTip.visible: fileHover.hovered && text.length > 0
            ToolTip.text: panel.work.fileHint
        }
    }
    GridLayout {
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
            model: panel.work.years
            currentIndex: model.indexOf(panel.work.analysisYear)
            restingText: currentText ? currentText + " 年" : "按年筛选"
            onActivated: index => panel.api.setAnalysisYear(model[index])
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
                text: "博文   " + panel.api.postPage.count
            }
        }
        Item {
            Layout.fillWidth: true
        }
        ActionButton {
            objectName: "analyzePosts"
            enabled: panel.work.canAnalyze
            text: panel.work.job === "analyze" ? "正在分析…" : panel.work.analyzed ? "重新分析" : "分析词频"
            onClicked: panel.api.analyze()
        }
    }
    Divider {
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
        visible: panel.work.stale
        padding: 8
        color: Theme.noticeInk
        text: "词频待更新，请重新分析。"
        background: Rectangle {
            color: Theme.notice
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: 8
        implicitHeight: 38
        visible: panel.work.detailIndex === 1 && panel.work.selectionLabel !== ""
        color: Theme.selection
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 4
            Label {
                Layout.fillWidth: true
                text: panel.work.selectionLabel
                color: Theme.green
                elide: Text.ElideRight
            }
            ActionButton {
                text: "清除筛选"
                onClicked: panel.api.clearSelection()
            }
        }
    }

    StackLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: panel.work.detailIndex
        Item {
            TermList {
                anchors.fill: parent
                visible: panel.work.analyzed
                api: panel.api
                openSettings: panel.openSettings
            }
            EmptyState {
                visible: !panel.work.analyzed
                title: "尚未分析词频"
            }
        }
        Item {
            PostList {
                anchors.fill: parent
                api: panel.api
                visible: panel.work.filename !== ""
            }
            EmptyState {
                visible: panel.work.filename === ""
                title: "尚未导入博文"
                hint: "支持 JSONL、NDJSON"
            }
        }
    }
}
