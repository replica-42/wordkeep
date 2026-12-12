import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    readonly property var articles: api.articles
    readonly property var preview: articles.preview
    spacing: 0
    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        Label {
            Layout.fillWidth: true
            text: pane.preview.title
            color: Theme.green
            font.family: pane.api.readingFamily
            font.pixelSize: Theme.titleSize
            font.bold: true
        }
        ActionButton {
            objectName: "toggleArticles"
            visible: pane.preview.available > 0
            readonly property bool allSelected: pane.preview.selected === pane.preview.available
            flat: true
            text: allSelected ? "取消全选" : "全选可用项"
            onClicked: pane.articles.choose(-1, !allSelected)
        }
    }
    Divider { Layout.fillWidth: true }
    Label {
        Layout.fillWidth: true
        visible: text.length > 0
        text: pane.preview.skipped ? "已跳过  " + pane.preview.skipped : ""
        wrapMode: Text.Wrap
        padding: 8
        color: Theme.muted
        font.pixelSize: Theme.metaSize
    }
    ListView {
        id: files
        objectName: "articleFiles"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        clip: true
        model: pane.articles.candidates
        onModelChanged: positionViewAtBeginning()
        ScrollBar.vertical: ScrollBar {}
        delegate: CheckDelegate {
            id: row
            required property int index
            required property var modelData
            objectName: "importRow" + index
            width: files.width - 10
            height: 62
            enabled: modelData.enabled
            checked: !!pane.preview.checks[index]
            hoverEnabled: true
            Accessible.name: modelData.title + "，" + modelData.location + "，" + modelData.note
            onClicked: pane.articles.choose(index, checked)
            indicator: null
            background: Rectangle {
                color: row.hovered || row.visualFocus ? Theme.hover : "transparent"
                Divider { anchors.bottom: parent.bottom; width: parent.width }
            }
            contentItem: RowLayout {
                spacing: 6
                CheckBox {
                    checked: row.checked
                    enabled: row.enabled
                    padding: 0
                    focusPolicy: Qt.NoFocus
                    onClicked: pane.articles.choose(row.index, checked)
                }
                ColumnLayout {
                    spacing: 2
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        elide: Text.ElideMiddle
                        text: row.modelData.title
                        textFormat: Text.PlainText
                        color: row.enabled ? Theme.ink : Theme.muted
                        font.pixelSize: Theme.bodySize
                    }
                    Label {
                        Layout.fillWidth: true
                        text: row.modelData.location
                        textFormat: Text.PlainText
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                        elide: Text.ElideMiddle
                    }
                }
                Label {
                    Layout.maximumWidth: row.width * 0.44
                    text: row.modelData.note
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.metaSize
                    color: row.modelData.warning ? Theme.warm : Theme.muted
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignRight
                }
            }
        }
    }
    Divider { Layout.fillWidth: true }
    Label {
        Layout.fillWidth: true
        Layout.topMargin: 8
        Layout.bottomMargin: 6
        color: Theme.muted
        wrapMode: Text.Wrap
        text: pane.preview.summary
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.bottomMargin: 10
        spacing: 8
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "cancelImport"
            text: "取消"
            onClicked: pane.articles.cancel()
        }
        ActionButton {
            objectName: "acceptImport"
            text: pane.preview.action
            enabled: pane.preview.selected > 0
            primary: true
            onClicked: pane.articles.accept()
        }
    }
}
