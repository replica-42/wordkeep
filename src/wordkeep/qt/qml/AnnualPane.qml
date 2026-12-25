import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: pane
    required property var api
    readonly property var work: api.state
    readonly property var report: api.annual
    readonly property int inset: Math.min(56, Math.max(16, Math.round(width * 0.07)))

    EmptyState {
        visible: !pane.report.hasPosts
        title: pane.report.year + " 年度回顾"
        hint: pane.work.filename ? "导入的文件里没有这一年的记录。" : ""
    }

    Flickable {
        id: scroller
        objectName: "annualScroll"
        anchors.fill: parent
        visible: pane.report.hasPosts
        clip: true
        contentWidth: width
        contentHeight: article.height + 64
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        ColumnLayout {
            id: article
            x: (scroller.width - width) / 2
            y: 32
            width: Math.min(780, Math.max(0, scroller.width - 2 * pane.inset))
            // 按扣除页边距后的行宽排版，拖动分栏与调整窗口走同一套规则。
            readonly property real scaleRatio: Math.max(0, Math.min(1, (width - 420) / (680 - 420)))
            spacing: 0
            Label {
                objectName: "annualTitle"
                text: pane.report.year + " 年度回顾"
                color: Theme.green
                font.family: pane.api.readingFamily
                font.pixelSize: Math.round(32 + 8 * article.scaleRatio)
                font.weight: Font.DemiBold
                Layout.bottomMargin: Math.round(10 + 2 * article.scaleRatio)
            }
            Label {
                objectName: "annualExcluded"
                Layout.fillWidth: true
                Layout.bottomMargin: 12
                visible: pane.work.hasUndated
                text: "年度回顾只统计带日期的原文，已略过 " + pane.work.undatedCount + " 篇无日期原文。"
                color: Theme.muted
                font.pixelSize: Theme.bodySize
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                Layout.bottomMargin: 32
                objectName: "annualStory"
                text: pane.report.story
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                color: Theme.ink
                font.family: pane.api.readingFamily
                font.pixelSize: Math.round(18 + 4 * article.scaleRatio)
                lineHeightMode: Text.FixedHeight
                lineHeight: Math.round(font.pixelSize * 1.55)
            }

            Divider {
                Layout.fillWidth: true
                color: Theme.faint
            }
            Label {
                Layout.topMargin: Theme.groupGap
                Layout.bottomMargin: 8
                text: "记录节奏"
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.annualSectionSize
                font.bold: true
                color: Theme.green
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 8
                Label {
                    Layout.fillWidth: true
                    objectName: "reviewPeriodHint"
                    text: clock.hasPeak ? "点选月份、日期或时段查看记录，再点一次回到全年。"
                                        : "点选月份或日期查看记录，再点一次回到全年。"
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.metaSize
                    color: Theme.muted
                }
                Label { text: "少"; color: Theme.muted; font.pixelSize: Theme.metaSize }
                Repeater {
                    model: pane.api.calendarData.colors
                    Rectangle {
                        required property string modelData
                        implicitWidth: 10
                        implicitHeight: 10
                        radius: 2
                        color: modelData
                    }
                }
                Label { text: "多"; color: Theme.muted; font.pixelSize: Theme.metaSize }
            }
            YearCalendar {
                Layout.fillWidth: true
                api: pane.api
            }
            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 22
                Layout.topMargin: 8
                visible: pane.work.selectionCalendar
                text: pane.work.selectionLabel
                color: Theme.green
            }
            PostingClock {
                id: clock
                api: pane.api
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 24
                Layout.preferredWidth: Math.min(325, article.width)
            }
            Divider {
                Layout.fillWidth: true
                Layout.topMargin: Theme.groupGap
                color: Theme.faint
            }
            Label {
                Layout.topMargin: Theme.groupGap
                Layout.bottomMargin: 8
                text: "年度关键词"
                color: Theme.green
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.annualSectionSize
                font.bold: true
            }
            Label {
                visible: pane.report.layout.words.length > 0
                Layout.fillWidth: true
                text: pane.report.word ? "正在阅读含「" + pane.report.word + "」的 " + pane.report.docs + " 条记录" : "点选关键词，在左侧阅读相关原文。"
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
            AnnualKeywords {
                id: keywords
                api: pane.api
                visible: pane.report.layout.words.length > 0
                Layout.preferredWidth: Math.min(article.width, 490)
                Layout.alignment: Qt.AlignHCenter
            }
            Label {
                visible: pane.work.job === "annual" || (pane.report.attempted && pane.report.layout.words.length === 0)
                text: pane.work.job === "annual" ? "正在整理关键词…" : "没有可展示的关键词。"
                color: Theme.muted
            }
            ActionButton {
                visible: !pane.report.attempted && pane.work.job !== "annual"
                enabled: !pane.work.busy
                text: "分析关键词"
                onClicked: pane.api.analyzeYear()
            }
        }
    }
}
