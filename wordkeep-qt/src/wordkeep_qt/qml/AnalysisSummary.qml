import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Flickable {
    id: summary
    required property var api
    readonly property var work: api.state
    readonly property bool compact: height < 360
    readonly property bool shortView: height < 260
    readonly property int inset: Math.min(64, width * 0.08)
    clip: true
    contentWidth: width
    contentHeight: body.height + (compact ? 16 : 48)
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}

    ColumnLayout {
        id: body
        width: Math.max(0, Math.min(560, summary.width - 2 * summary.inset))
        x: (summary.width - width) / 2
        y: Math.max(summary.compact ? 8 : 24, (summary.height - height) / 2)
        spacing: 0
        Label {
            Layout.fillWidth: true
            text: summary.work.scopeLabel
            color: Theme.warm
            font.pixelSize: 13
            elide: Text.ElideRight
        }
        Label {
            objectName: "summaryHeadline"
            Layout.fillWidth: true
            Layout.topMargin: summary.compact ? 2 : 10
            Layout.bottomMargin: 8
            text: summary.work.scopeCount + " 篇博文，" + summary.work.numTerms + " 个词"
            color: Theme.darkGreen
            font.family: summary.api.readingFamily
            font.pixelSize: summary.compact ? 22 : Math.min(36, width / 13)
            font.weight: Font.DemiBold
            minimumPixelSize: 16
            fontSizeMode: Text.HorizontalFit
        }
        Label {
            Layout.fillWidth: true
            Layout.bottomMargin: 24
            visible: !summary.compact
            text: summary.work.headline
            textFormat: Text.PlainText
            font.family: summary.api.readingFamily
            font.pixelSize: 17
            color: Theme.ink
            elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.bottomMargin: 6
            spacing: 0
            Label {
                Layout.fillWidth: true
                text: "高频词"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
            Label {
                Layout.preferredWidth: 72
                text: "出现次数"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
                horizontalAlignment: Text.AlignRight
            }
            Label {
                Layout.preferredWidth: 74
                text: "覆盖篇数"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
                horizontalAlignment: Text.AlignRight
            }
        }
        Divider { Layout.fillWidth: true }
        Repeater {
            model: summary.work.topTerms
            delegate: AbstractButton {
                id: entry
                required property var modelData
                required property int index
                objectName: "summaryTerm" + index
                Layout.fillWidth: true
                implicitHeight: summary.shortView ? 24 : summary.compact ? 29 : 46
                padding: 0
                enabled: !summary.work.busy
                hoverEnabled: true
                Accessible.name: "查看「" + modelData.word + "」的 " + modelData.docs + " 篇原文"
                background: Rectangle {
                    color: entry.hovered || entry.visualFocus ? Theme.hover : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 0
                    Label {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 110
                        Layout.minimumWidth: 0
                        text: entry.modelData.word
                        textFormat: Text.PlainText
                        color: Theme.green
                        font.family: summary.api.readingFamily
                        font.pixelSize: summary.compact ? 16 : 19
                        font.bold: entry.index === 0
                        font.underline: entry.hovered || entry.visualFocus
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        Layout.preferredWidth: body.width * 0.30
                        visible: body.width > 365
                        height: 5
                        radius: 2
                        color: Theme.faint
                        Rectangle {
                            height: parent.height
                            radius: parent.radius
                            color: entry.index === 0 ? Theme.green : "#88a58d"
                            width: parent.width * entry.modelData.count / Math.max(1, summary.work.topTerms[0]?.count ?? 1)
                        }
                    }
                    Label {
                        Layout.preferredWidth: 72
                        horizontalAlignment: Text.AlignRight
                        text: entry.modelData.count
                    }
                    Label {
                        Layout.preferredWidth: 74
                        horizontalAlignment: Text.AlignRight
                        text: entry.modelData.docs
                        color: Theme.green
                    }
                }
                onClicked: summary.api.readTerm(modelData.word)
            }
        }
        Divider { Layout.fillWidth: true }
        Label {
            Layout.topMargin: summary.compact ? 8 : 16
            Layout.fillWidth: true
            visible: !summary.shortView
            text: "点选高频词，在左侧阅读相关原文。"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
    }
}
