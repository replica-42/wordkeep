import QtQuick
import QtQuick.Controls

Item {
    id: cloud
    required property var api
    readonly property var report: api.annual
    readonly property var arrangement: report.layout
    readonly property real scaleFactor: width / arrangement.width
    readonly property real cloudHeight: arrangement.height * scaleFactor
    implicitHeight: cloudHeight

    Repeater {
        id: wordItems
        model: cloud.arrangement.words
        delegate: AbstractButton {
            id: word
            required property var modelData
            objectName: "reviewKeyword-" + modelData.word
            x: modelData.x * cloud.scaleFactor - width / 2
            y: modelData.y * cloud.scaleFactor - height / 2
            width: ink.implicitWidth + 4
            height: ink.implicitHeight + 2
            hoverEnabled: true
            activeFocusOnTab: true
            Accessible.name: modelData.word + " · " + modelData.docs + " 条记录"
            ToolTip.text: Accessible.name
            ToolTip.visible: hovered
            background: Item {}
            contentItem: Label {
                id: ink
                text: word.modelData.word
                textFormat: Text.PlainText
                font.family: cloud.api.readingFamily
                font.pixelSize: Math.max(1, Math.round(word.modelData.size * cloud.scaleFactor))
                font.underline: word.hovered || word.visualFocus || cloud.report.word === text
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: font.underline ? Theme.darkGreen : word.modelData.warm ? Theme.warm : Theme.green
            }
            onClicked: cloud.api.selectKeyword(modelData.word)
            Keys.onReturnPressed: clicked()
        }
    }
}
