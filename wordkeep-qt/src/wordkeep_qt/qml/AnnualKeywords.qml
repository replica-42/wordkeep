import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: cloud
    required property var api
    readonly property var report: api.annual
    readonly property var arrangement: report.layout
    readonly property real scaleFactor: width / arrangement.width
    readonly property real cloudHeight: arrangement.height * scaleFactor
    property string lastWord: ""
    signal reveal(Item panel)

    implicitHeight: Math.max(cloudHeight, excerpt.visible ? excerpt.y + excerpt.height : 0)

    function closeExcerpt() {
        api.selectKeyword("");
        for (let i = 0; i < wordItems.count; ++i) {
            const word = wordItems.itemAt(i);
            if (word && word.modelData.word === lastWord) {
                word.forceActiveFocus();
                break;
            }
        }
    }

    Repeater {
        id: wordItems
        model: cloud.arrangement.words
        delegate: AbstractButton {
            id: word
            required property var modelData
            x: modelData.x * cloud.scaleFactor - width / 2
            y: modelData.y * cloud.scaleFactor - height / 2
            width: ink.implicitWidth + 4
            height: ink.implicitHeight + 2
            hoverEnabled: true
            activeFocusOnTab: true
            Accessible.name: modelData.word + " · " + modelData.docs + " 篇"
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
            onClicked: {
                if (cloud.report.word === modelData.word) {
                    cloud.closeExcerpt();
                } else {
                    cloud.lastWord = modelData.word;
                    cloud.api.selectKeyword(modelData.word);
                    closeButton.forceActiveFocus();
                    cloud.reveal(excerpt);
                }
            }
            Keys.onReturnPressed: clicked()
        }
    }

    Rectangle {
        id: excerpt
        objectName: "keywordExcerpt"
        width: Math.min(340, parent.width)
        height: body.implicitHeight + 24
        anchors.right: parent.right
        y: cloud.width * 0.125
        radius: 4
        color: Theme.paper
        border.color: Theme.line
        visible: cloud.report.word !== ""
        z: 1
        ColumnLayout {
            id: body
            x: 16
            y: 12
            width: parent.width - 32
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: cloud.report.word
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.green
                    font.pixelSize: Theme.sectionSize
                    font.bold: true
                }
                ActionButton {
                    id: closeButton
                    square: true
                    icon.source: "../assets/close.svg"
                    Accessible.name: "关闭原文例句"
                    onClicked: cloud.closeExcerpt()
                }
            }
            Label {
                text: cloud.report.docs + " 篇"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
            Repeater {
                model: cloud.report.examples
                delegate: ColumnLayout {
                    id: quote
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 4
                    Divider {
                        Layout.fillWidth: true
                    }
                    Label {
                        visible: quote.modelData.day !== ""
                        text: quote.modelData.day
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    TextEdit {
                        Layout.fillWidth: true
                        text: quote.modelData.text
                        textFormat: TextEdit.PlainText
                        font.pixelSize: Theme.textSize
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        selectByMouse: true
                        color: Theme.ink
                        selectionColor: Theme.selection
                    }
                    ActionButton {
                        visible: quote.modelData.key !== ""
                        text: "打开博文"
                        onClicked: cloud.api.selectPeriod("post", quote.modelData.key)
                    }
                }
            }
        }
    }
}
