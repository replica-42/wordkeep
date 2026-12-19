import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    signal previewPrompt()
    readonly property var documents: api.documents
    readonly property var info: documents.state
    readonly property var page: documents.page
    readonly property var doc: documents.document
    readonly property bool busy: api.state.busy
    spacing: 0

    RowLayout {
        visible: pane.info.reading
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        ActionButton {
            objectName: "backFromReader"
            icon.source: "../assets/arrow-left.svg"
            text: !pane.info.word ? "返回原文列表"
                : pane.info.showText && !pane.api.state.single ? "返回命中列表"
                : pane.info.annual ? "返回年度回顾" : "返回词频"
            onClicked: pane.documents.back()
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            objectName: "readingWord"
            text: pane.info.word
            textFormat: Text.PlainText
            color: Theme.green
            font.family: pane.api.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
            elide: Text.ElideRight
        }
        Label {
            visible: !!pane.info.word && !pane.info.showText
            Layout.maximumWidth: pane.width * 0.4
            text: pane.info.countText
            elide: Text.ElideRight
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        Label {
            visible: pane.info.showText && !!pane.info.word && body.matches.length > 0
            objectName: "articlePosition"
            text: (body.index + 1) + " / " + body.matches.length
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        Repeater {
            model: ["上一处", "下一处"]
            delegate: ActionButton {
                required property int index
                required property string modelData
                visible: pane.info.showText && !!pane.info.word && body.matches.length > 1
                objectName: index ? "nextMatch" : "previousMatch"
                enabled: body.matches.length > 1
                square: true
                flat: true
                Accessible.name: modelData
                ToolTip.visible: hovered
                ToolTip.text: modelData
                icon.source: index ? "../assets/arrow-down.svg" : "../assets/arrow-up.svg"
                onClicked: body.jump(index ? 1 : -1)
            }
        }
    }
    Divider { visible: pane.info.reading; Layout.fillWidth: true }
    ColumnLayout {
        visible: !pane.info.showText
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        spacing: 0
        InputField {
            visible: !pane.info.word
            Layout.topMargin: 8
            Layout.bottomMargin: 8
            Layout.fillWidth: true
            objectName: "searchArticles"
            placeholderText: "搜索标题、日期或路径"
            text: pane.page.query
            onTextEdited: pane.documents.search(text)
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            model: pane.page.rows
            onModelChanged: positionViewAtBeginning()
            Accessible.name: pane.info.word ? "含所选词的原文" : "原文列表"
            ScrollBar.vertical: ScrollBar {}
            Label {
                anchors.centerIn: parent
                visible: list.count === 0
                text: pane.page.query ? "没有匹配的原文" : "当前范围没有原文"
                color: Theme.muted
            }
            delegate: RowLayout {
                id: row
                required property int index
                required property var modelData
                width: list.width - 10
                height: Math.max(56, content.implicitHeight + 16)
                spacing: 4
                AbstractButton {
                    objectName: "openArticle" + row.index
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    hoverEnabled: true
                    padding: 7
                    Accessible.name: row.modelData.title + "，" + row.modelData.location
                    background: Rectangle {
                        color: parent.hovered || parent.visualFocus ? Theme.hover : "transparent"
                        Divider { width: parent.width; anchors.bottom: parent.bottom }
                    }
                    contentItem: ColumnLayout {
                        id: content
                        spacing: 3
                        GridLayout {
                            Layout.fillWidth: true
                            columns: row.modelData.excerpt ? 2 : 1
                            rowSpacing: 3
                            columnSpacing: 10
                            Label {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                text: row.modelData.title
                                textFormat: Text.PlainText
                                color: row.modelData.excerpt ? Theme.green : Theme.ink
                                elide: Text.ElideMiddle
                                font.pixelSize: row.modelData.excerpt ? Theme.metaSize : Theme.bodySize
                                font.weight: Font.Medium
                            }
                            Label {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.maximumWidth: parent.columns === 2 ? parent.width * 0.5 : parent.width
                                horizontalAlignment: parent.columns === 2 ? Text.AlignRight : Text.AlignLeft
                                text: row.modelData.location
                                textFormat: Text.PlainText
                                color: Theme.muted
                                elide: Text.ElideMiddle
                                font.pixelSize: Theme.metaSize
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!row.modelData.excerpt
                            text: row.modelData.excerpt
                            textFormat: pane.info.word ? Text.RichText : Text.PlainText
                            maximumLineCount: 2
                            wrapMode: Text.Wrap
                            font.family: pane.api.readingFamily
                            font.pixelSize: Theme.bodySize
                            color: Theme.ink
                            elide: Text.ElideRight
                        }
                    }
                    onClicked: pane.documents.read(row.modelData.key)
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: point => copyMenu.popup(parent, point.position.x, point.position.y)
                    }
                    ActionMenu {
                        id: copyMenu
                        Action {
                            text: "复制正文"
                            icon.source: "../assets/copy.svg"
                            onTriggered: pane.api.copy(pane.documents.text(row.modelData.key))
                        }
                    }
                }
                ActionButton {
                    visible: !pane.info.word
                    objectName: "removeArticle" + row.index
                    square: true
                    flat: true
                    enabled: pane.api.state.canRemoveDocument
                    icon.source: "../assets/minus-circle.svg"
                    Accessible.name: "移除 " + row.modelData.title
                    ToolTip.visible: hovered
                    ToolTip.text: "从工作区移除"
                    onClicked: pane.documents.remove(row.modelData.key)
                }
            }
        }
        PageFooter {
            visible: pane.page.pages > 1 || !!pane.info.word || !!pane.page.query
            pageData: pane.page
            Layout.fillWidth: true
            onTurn: step => {
                pane.documents.turn(step);
                list.positionViewAtBeginning();
            }
        }
    }

    ColumnLayout {
        visible: pane.info.showText
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        spacing: 5
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 12
            Layout.leftMargin: 6
            Label {
                Layout.fillWidth: true
                text: pane.doc.title
                textFormat: Text.PlainText
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.titleSize
                font.bold: true
                color: Theme.green
                elide: Text.ElideMiddle
            }
            ActionButton {
                visible: !pane.info.word
                objectName: "removeCurrentArticle"
                square: true
                flat: true
                enabled: pane.api.state.canRemoveDocument
                icon.source: "../assets/minus-circle.svg"
                Accessible.name: "移除原文"
                ToolTip.visible: hovered
                ToolTip.text: "移除原文"
                onClicked: pane.documents.remove(pane.doc.key)
            }
        }
        Label {
            Layout.leftMargin: 6
            Layout.fillWidth: true
            text: pane.doc.location
            textFormat: Text.PlainText
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            elide: Text.ElideMiddle
        }
        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                id: body
                objectName: "articleText"
                property var matches: []
                property int index: -1
                function jump(step) {
                    if (!matches.length)
                        return;
                    index = (index + step + matches.length) % matches.length;
                    const start = matches[index];
                    select(start, start + pane.doc.word.length);
                    const y = positionToRectangle(start).y;
                    (scroll.contentItem as Flickable).contentY = Math.max(0, Math.min(height - scroll.height, y - scroll.height * 0.3));
                }
                function reset() {
                    deselect();
                    index = -1;
                    (scroll.contentItem as Flickable).contentY = 0;
                    const positions = [];
                    if (pane.doc.word) {
                        const value = getText(0, length);
                        let start = 0;
                        while ((start = value.indexOf(pane.doc.word, start)) !== -1) {
                            positions.push(start);
                            start += pane.doc.word.length;
                        }
                    }
                    matches = positions;
                    jump(1);
                }
                Connections {
                    target: pane.documents
                    function onDocumentChanged() { Qt.callLater(body.reset); }
                }
                readOnly: true
                selectByMouse: true
                persistentSelection: true
                selectionColor: Theme.darkGreen
                selectedTextColor: Theme.paper
                padding: 6
                rightPadding: 16
                color: Theme.ink
                text: pane.doc.word ? '<p style="white-space:pre-wrap; margin:0; line-height:140%">' + pane.doc.text + '</p>' : pane.doc.plain
                textFormat: pane.doc.word ? TextEdit.RichText : TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.readingSize
                background: null
            }
        }
    }

    Divider { visible: pane.api.state.hasUndated; Layout.fillWidth: true }
    RowLayout {
        visible: pane.api.state.hasUndated
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        ActionButton {
            objectName: "articleDateHelp"
            text: "如何按日期查看？"
            flat: true
            leftPadding: 6
            enabled: !pane.busy
            onClicked: pane.previewPrompt()
        }
    }
}
