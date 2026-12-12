import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    required property var choosePosts
    required property var openSettings
    readonly property var work: api.state
    readonly property bool welcome: !work.filename
    readonly property real inset: welcome ? Math.max(14, width * 0.09) : 0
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
            text: "找出高频词，重读原文，生成词云。"
            font.pixelSize: 15
            lineHeight: 1.5
            color: Theme.muted
        }
    }

    RowLayout {
        Layout.preferredHeight: Theme.toolbarHeight
        Layout.leftMargin: panel.inset
        Layout.fillWidth: true
        spacing: 8
        ActionButton {
            objectName: "importPosts"
            icon.source: "../assets/folder-open.svg"
            text: panel.welcome ? "导入博文" : "导入博文…"
            primary: panel.welcome
            controlHeight: panel.welcome ? 38 : Theme.controlHeight
            leftPadding: panel.welcome ? 16 : 10
            enabled: !panel.work.busy
            onClicked: panel.choosePosts()
        }
        Label {
            Layout.fillWidth: true
            text: panel.welcome ? "或将文件拖入窗口" : panel.work.filename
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
            visible: !panel.welcome
            text: "共 " + panel.work.totalPosts + " 篇"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
    }
    Label {
        visible: panel.welcome
        Layout.leftMargin: panel.inset
        Layout.topMargin: 10
        text: "支持 UTF-8 编码的 JSONL、NDJSON 文件"
        color: Theme.muted
        font.pixelSize: Theme.metaSize
    }
    Item {
        visible: panel.welcome
        Layout.fillHeight: true
        Layout.preferredHeight: 280
    }

    GridLayout {
        visible: !panel.welcome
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
        visible: !panel.welcome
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
            primary: !panel.work.analyzed || panel.work.stale
            text: panel.work.job === "analyze" ? "正在分析…" : primary ? "分析 " + panel.work.scopeCount + " 篇" : "重新分析"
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
        visible: panel.work.stale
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
                title: "选好时段后，点击「分析 " + panel.work.scopeCount + " 篇」"
            }
        }
        Item {
            PostList {
                anchors.fill: parent
                api: panel.api
            }
        }
    }
}
