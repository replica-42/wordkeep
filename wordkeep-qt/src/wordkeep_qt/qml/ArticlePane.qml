import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    signal editArticle()
    signal previewPrompt()
    readonly property var articles: api.articles
    readonly property var info: articles.state
    readonly property var page: articles.page
    readonly property var doc: articles.document
    readonly property bool busy: api.state.busy
    spacing: 0

    RowLayout {
        visible: pane.info.reading
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        ActionButton {
            objectName: "articleBack"
            icon.source: "../assets/arrow-left.svg"
            text: !pane.info.word ? "返回文章" : pane.info.showText && !pane.info.single ? "返回命中列表" : "返回词频"
            onClicked: pane.articles.back()
        }
        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: pane.info.word
            textFormat: Text.PlainText
            color: Theme.green
            font.family: pane.api.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
            elide: Text.ElideRight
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
            placeholderText: "搜索标题或路径"
            text: pane.page.query
            onTextEdited: pane.articles.search(text)
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            model: pane.page.rows
            ScrollBar.vertical: ScrollBar {}
            Label {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "没有匹配的文章"
                color: Theme.muted
            }
            delegate: RowLayout {
                id: row
                required property int index
                required property var modelData
                width: list.width - 10
                height: pane.info.word ? 87 : 62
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
                        spacing: 2
                        Label {
                            Layout.fillWidth: true
                            text: row.modelData.title
                            textFormat: Text.PlainText
                            color: Theme.ink
                            elide: Text.ElideMiddle
                            font.pixelSize: Theme.bodySize
                            font.weight: Font.Medium
                        }
                        Label {
                            Layout.fillWidth: true
                            text: row.modelData.location
                            textFormat: Text.PlainText
                            color: Theme.muted
                            elide: Text.ElideMiddle
                            font.pixelSize: Theme.metaSize
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!pane.info.word
                            text: row.modelData.excerpt
                            textFormat: Text.StyledText
                            font.family: pane.api.readingFamily
                            font.pixelSize: Theme.bodySize
                            color: Theme.ink
                            elide: Text.ElideRight
                        }
                    }
                    onClicked: pane.articles.read(row.modelData.key)
                }
                ActionButton {
                    visible: !pane.info.word
                    objectName: "removeArticle" + row.index
                    square: true
                    flat: true
                    enabled: !pane.busy
                    icon.source: "../assets/minus-circle.svg"
                    Accessible.name: "移除 " + row.modelData.title
                    ToolTip.visible: hovered
                    ToolTip.text: "从文章列表移除"
                    onClicked: pane.articles.remove(row.modelData.key)
                }
            }
        }
        PageFooter {
            visible: pane.page.pages > 1 || !!pane.info.word || !!pane.page.query
            pageData: pane.page
            Layout.fillWidth: true
            onTurn: step => {
                pane.articles.turn(step);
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
                visible: pane.doc.editable && !pane.info.word
                objectName: "editArticle"
                text: "编辑正文…"
                flat: true
                enabled: !pane.busy
                onClicked: pane.editArticle()
            }
            ActionButton {
                visible: !pane.info.word
                objectName: "removeCurrentArticle"
                square: true
                flat: true
                enabled: !pane.busy
                icon.source: "../assets/minus-circle.svg"
                Accessible.name: "移除文章"
                ToolTip.visible: hovered
                ToolTip.text: "移除文章"
                onClicked: pane.articles.remove(pane.doc.key)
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
                    target: pane.articles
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

    Divider { Layout.fillWidth: true }
    RowLayout {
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
        Label {
            Layout.fillWidth: true
            text: pane.info.canUndo ? "已从列表移除" : ""
            elide: Text.ElideRight
            color: Theme.muted
        }
        ActionButton {
            visible: pane.info.canUndo
            objectName: "undoRemove"
            text: "撤销"
            flat: true
            enabled: !pane.busy
            onClicked: pane.articles.undo()
        }
    }
}
