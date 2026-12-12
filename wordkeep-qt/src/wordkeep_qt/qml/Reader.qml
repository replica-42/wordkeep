import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: reader
    required property var api
    readonly property var dataSource: api.reader
    spacing: 0

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        ActionButton {
            objectName: "backFromReader"
            icon.source: "../assets/arrow-left.svg"
            text: reader.dataSource.annual ? "返回年度回顾" : reader.api.state.detailIndex === 0 ? "返回词频" : "返回博文"
            onClicked: reader.api.closeReader()
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: reader.dataSource.annual ? reader.api.state.reviewYear + " 年" : reader.api.state.scopeLabel
            elide: Text.ElideRight
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 6
        Layout.bottomMargin: 10
        Layout.leftMargin: 8
        Label {
            objectName: "readingWord"
            Layout.fillWidth: true
            text: reader.dataSource.word
            textFormat: Text.PlainText
            color: Theme.green
            font.family: reader.api.readingFamily
            font.pixelSize: Theme.readingTitleSize
            font.bold: true
            elide: Text.ElideRight
        }
        Label {
            text: reader.dataSource.countText
            color: Theme.muted
        }
    }
    Divider { Layout.fillWidth: true }
    PostList {
        Layout.fillWidth: true
        Layout.fillHeight: true
        api: reader.api
        reading: true
    }
}
