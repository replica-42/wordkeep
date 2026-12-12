import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    property bool reading: false
    readonly property var pageData: reading ? api.reader.page : api.postPage
    readonly property bool stacked: reading || width < 420
    spacing: 0

    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: panel.pageData.rows
        onModelChanged: positionViewAtBeginning()
        Accessible.name: panel.reading ? "含所选词的原文" : "博文列表"
        ScrollBar.vertical: ScrollBar {}
        Label {
            visible: list.count === 0
            x: 8
            y: 16
            text: panel.reading ? "没有可查看的原文。" : "所选日期内没有博文。"
            color: Theme.muted
        }
        delegate: Rectangle {
            id: row
            required property var modelData
            width: ListView.view.width - 8
            height: Math.ceil(post.y + post.contentHeight) + (panel.stacked ? 8 : 6)
            color: hover.hovered ? Theme.hover : "transparent"
            HoverHandler { id: hover }
            Label {
                id: stamp
                x: 8
                y: panel.stacked ? 9 : 11
                text: panel.stacked ? row.modelData.timestamp.replace("T", " ").slice(0, 16) : row.modelData.day
                font.pixelSize: Theme.metaSize
                color: Theme.muted
                HoverHandler { id: stampHover }
                ToolTip.visible: stampHover.hovered
                ToolTip.delay: 350
                ToolTip.text: row.modelData.timestamp
            }
            TextEdit {
                id: post
                x: panel.stacked ? 8 : 100
                y: panel.stacked ? stamp.y + stamp.height + 3 : 8
                width: Math.max(0, row.width - x - 8)
                readOnly: true
                selectByMouse: true
                text: '<p style="white-space:pre-wrap; margin:0; line-height:' + (panel.reading ? 140 : 132) + '%">' + row.modelData.marked + '</p>'
                color: Theme.ink
                selectionColor: Theme.green
                selectedTextColor: Theme.paper
                font.pixelSize: panel.reading ? Theme.readingSize : Theme.bodySize
                font.family: panel.api.readingFamily
                textFormat: TextEdit.RichText
                wrapMode: TextEdit.Wrap
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: point => menu.popup(row, point.position.x, point.position.y)
            }
            ActionMenu {
                id: menu
                width: 122
                Action {
                    text: "复制正文"
                    icon.source: "../assets/copy.svg"
                    onTriggered: panel.api.copy(row.modelData.text)
                }
            }
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Theme.faint
            }
        }
    }
    PageFooter {
        Layout.fillWidth: true
        pageData: panel.pageData
        onTurn: step => panel.reading ? panel.api.turnReader(step) : panel.api.turnPage(false, step)
    }
}
