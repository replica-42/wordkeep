import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var api
    readonly property var pageData: api.postPage
    spacing: 0

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 34
        spacing: 0
        Label {
            Layout.preferredWidth: 98
            leftPadding: 8
            text: "日期"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            leftPadding: 8
            text: "正文"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            font.bold: true
        }
    }
    Divider {
        Layout.fillWidth: true
    }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: panel.pageData.rows
        Accessible.name: "博文列表"
        ScrollBar.vertical: ScrollBar {}
        Label {
            visible: list.count === 0
            x: 8
            y: 16
            text: "所选日期内没有博文。"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        delegate: Item {
            id: row
            required property var modelData
            width: ListView.view.width - 8
            height: Math.max(39, post.contentHeight + 18)
            Label {
                id: stamp
                x: 8
                y: 8
                width: 90
                text: row.modelData.day
                font.pixelSize: Theme.metaSize
                color: Theme.muted
                HoverHandler {
                    id: stampHover
                }
                ToolTip.visible: stampHover.hovered
                ToolTip.delay: 350
                ToolTip.text: row.modelData.timestamp
            }
            TextEdit {
                id: post
                x: 106
                y: 8
                width: Math.max(0, row.width - x - 8)
                readOnly: true
                selectByMouse: true
                text: row.modelData.text
                color: Theme.ink
                selectionColor: Theme.selection
                selectedTextColor: Theme.ink
                font.pixelSize: Theme.textSize
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: menu.popup()
            }
            Menu {
                id: menu
                MenuItem {
                    text: "复制正文"
                    onTriggered: panel.api.copy(row.modelData.text)
                }
            }
            Divider {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
            }
        }
    }
    PageFooter {
        Layout.fillWidth: true
        pageData: panel.pageData
        onTurn: step => {
            panel.api.turnPage(false, step);
            list.positionViewAtBeginning();
        }
    }
}
