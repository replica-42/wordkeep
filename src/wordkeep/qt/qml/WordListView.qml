import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var words
    required property string title
    readonly property string query: search.text.trim().toLowerCase()
    spacing: 0

    onTitleChanged: search.clear()

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 8
        Layout.bottomMargin: 8
        spacing: 12
        WordSearch {
            id: search
            objectName: "wordListSearch"
            Layout.fillWidth: true
            enabled: pane.words.length > 0
        }
        Label {
            Layout.rightMargin: 8
            text: pane.query ? "找到 " + list.count + " 个词" : "共 " + list.count + " 个词"
            font.pixelSize: Theme.metaSize
            color: Theme.muted
        }
    }
    Divider { Layout.fillWidth: true }
    ListView {
        id: list
        objectName: "wordList"
        Accessible.name: pane.title
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: pane.query ? pane.words.filter(word => word.toLowerCase().includes(pane.query)) : pane.words
        onModelChanged: positionViewAtBeginning()
        ScrollBar.vertical: ScrollBar {}
        Label {
            anchors.centerIn: parent
            visible: list.count === 0
            text: pane.query ? "没有匹配的词语。" : "词表为空"
            color: Theme.muted
        }
        delegate: Label {
            id: row
            required property string modelData
            required property int index
            objectName: "wordListRow" + index
            width: list.width - 8
            height: 31
            leftPadding: 8
            rightPadding: 8
            text: modelData
            textFormat: Text.PlainText
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            color: Theme.ink
            font.pixelSize: Theme.textSize
            ToolTip.visible: truncated && hover.hovered
            ToolTip.text: modelData
            HoverHandler { id: hover }
            background: Rectangle {
                color: hover.hovered ? Theme.hover : "transparent"
                Divider {
                    width: parent.width
                    anchors.bottom: parent.bottom
                    color: Theme.faint
                }
            }
        }
    }
}
