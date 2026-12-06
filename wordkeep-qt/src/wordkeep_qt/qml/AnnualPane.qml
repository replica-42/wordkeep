import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: pane
    required property var api
    required property int windowWidth
    required property var openShare
    readonly property var work: api.state
    readonly property var report: api.annual
    readonly property int inset: Math.min(56, Math.max(16, Math.round(windowWidth * 0.04)))

    function closeExcerpt() {
        keywords.closeExcerpt();
    }

    EmptyState {
        visible: !pane.report.hasPosts
        title: pane.report.year + " 年度回顾"
        hint: pane.work.filename ? "导入的文件里没有这一年的博文。" : ""
    }

    Flickable {
        id: scroller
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
            spacing: 0
            Label {
                text: pane.report.year + " 年度回顾"
                color: Theme.green
                font.family: pane.api.readingFamily
                font.pixelSize: Math.min(46, Math.max(30, Math.round(pane.windowWidth * 0.04)))
                font.weight: Font.DemiBold
                Layout.bottomMargin: 16
            }
            Text {
                Layout.fillWidth: true
                Layout.bottomMargin: 32
                text: pane.report.story
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                color: Theme.ink
                font.family: pane.api.readingFamily
                font.pixelSize: Math.min(25, Math.max(18, Math.round(pane.windowWidth * 0.0215)))
                lineHeight: 1.7
            }

            Divider {
                Layout.fillWidth: true
            }
            Label {
                Layout.topMargin: 24
                Layout.bottomMargin: 14
                text: "发博节奏"
                font.family: pane.api.readingFamily
                font.pixelSize: 23
                font.bold: true
                color: Theme.green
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
                api: pane.api
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 24
                Layout.preferredWidth: Math.min(325, article.width)
            }
            Divider {
                Layout.fillWidth: true
                Layout.topMargin: 24
            }
            Label {
                Layout.topMargin: 24
                Layout.bottomMargin: 10
                text: "年度关键词"
                color: Theme.green
                font.family: pane.api.readingFamily
                font.pixelSize: 23
                font.bold: true
            }
            AnnualKeywords {
                id: keywords
                api: pane.api
                visible: pane.report.layout.words.length > 0
                Layout.preferredWidth: Math.min(article.width, 490)
                Layout.alignment: Qt.AlignHCenter
                onReveal: panel => {
                    Qt.callLater(() => {
                        const edge = panel.mapToItem(scroller.contentItem, 0, panel.height).y;
                        if (edge > scroller.contentY + scroller.height)
                            scroller.contentY = Math.min(scroller.contentHeight - scroller.height, edge - scroller.height + 8);
                    });
                }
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
            ActionButton {
                objectName: "openShareCard"
                Layout.alignment: Qt.AlignRight
                Layout.topMargin: 24
                enabled: !pane.work.busy
                text: "分享卡…"
                onClicked: pane.openShare()
            }
        }
    }
}
