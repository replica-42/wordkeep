import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: footer
    required property var pageData
    signal turn(int step)

    implicitHeight: 36
    spacing: 4
    Label {
        Layout.fillWidth: true
        Layout.leftMargin: 8
        text: footer.pageData.label
        font.pixelSize: Theme.metaSize
        color: Theme.muted
    }
    ActionButton {
        objectName: footer.objectName ? footer.objectName + "Previous" : ""
        visible: footer.pageData.pages > 1
        enabled: footer.pageData.page > 0
        text: "上一页"
        onClicked: footer.turn(-1)
    }
    Label {
        visible: footer.pageData.pages > 1
        text: (footer.pageData.page + 1) + " / " + footer.pageData.pages
        font.pixelSize: Theme.metaSize
        color: Theme.muted
    }
    ActionButton {
        objectName: footer.objectName ? footer.objectName + "Next" : ""
        visible: footer.pageData.pages > 1
        enabled: footer.pageData.page + 1 < footer.pageData.pages
        text: "下一页"
        onClicked: footer.turn(1)
    }
}
