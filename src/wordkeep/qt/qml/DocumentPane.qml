import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    signal dateHelpRequested()
    readonly property var documents: api.documents
    readonly property var info: documents.state
    readonly property var page: documents.page
    readonly property var doc: documents.document
    readonly property bool busy: api.state.busy
    spacing: 0

    function focusSearch() {
        search.forceActiveFocus();
        search.selectAll();
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: pane.info.reading ? Theme.toolbarHeight : Theme.controlHeight + 16
        spacing: 4
        WordSearch {
            id: search
            objectName: "searchArticles"
            visible: !pane.info.reading
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            placeholderText: pane.info.showText ? "在本文中查找" : "搜索标题、正文、日期或来源"
            text: pane.page.query
            onSearchRequested: query => pane.documents.search(query)
            onAccepted: {
                if (pane.info.showText)
                    body.jump(1);
                else if (pane.page.rows.length)
                    pane.documents.read(pane.page.rows[0].key);
            }
        }
        ActionButton {
            visible: pane.info.reading
            objectName: "backFromReader"
            icon.source: "../assets/arrow-left.svg"
            text: pane.info.fileName ? (pane.info.backToList ? "返回原文列表" : "返回文件列表")
                : !pane.info.word ? "返回原文列表"
                : pane.info.backToList ? "返回命中列表"
                : pane.info.annual ? "返回年度回顾" : "返回词频"
            onClicked: pane.documents.back()
        }
        Label {
            visible: pane.info.reading
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            horizontalAlignment: Text.AlignRight
            objectName: "readingWord"
            text: pane.info.fileName && pane.doc.title === pane.info.fileName ? ""
                : pane.info.fileName || pane.info.word || pane.doc.word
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
            visible: pane.info.showText && (body.matches.length > 0
                || (!pane.info.reading && pane.page.query.trim().length > 0))
            Layout.leftMargin: 4
            objectName: "articlePosition"
            text: body.matches.length ? (body.index + 1) + " / " + body.matches.length : "未找到"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        Repeater {
            model: ["上一处", "下一处"]
            delegate: ActionButton {
                required property int index
                required property string modelData
                visible: pane.info.showText && body.matches.length > 1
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
    Divider { visible: pane.info.reading && !pane.info.showText; Layout.fillWidth: true }
    ColumnLayout {
        visible: !pane.info.showText
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        spacing: 0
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
                    Accessible.name: row.modelData.title + (row.modelData.location ? "，" + row.modelData.location : "")
                    background: Rectangle {
                        color: parent.hovered || parent.visualFocus ? Theme.hover : "transparent"
                        Divider { width: parent.width; anchors.bottom: parent.bottom; color: Theme.faint }
                    }
                    contentItem: ColumnLayout {
                        id: content
                        spacing: 3
                        GridLayout {
                            Layout.fillWidth: true
                            columns: row.modelData.excerpt && row.modelData.location ? 2 : 1
                            uniformCellWidths: true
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
                                visible: !!row.modelData.location
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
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
                            textFormat: row.modelData.marked ? Text.RichText : Text.PlainText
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
                    visible: !pane.info.word && !pane.info.fileName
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
            objectName: "articlePages"
            visible: pane.page.pages > 1 || !!pane.info.word || !!pane.info.fileName || !!pane.page.query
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
        Layout.maximumWidth: Theme.readingWidth + 2 * Theme.contentGap
        Layout.alignment: Qt.AlignHCenter
        Layout.fillHeight: true
        Layout.minimumHeight: 0
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 12
            Layout.leftMargin: Theme.contentGap
            Layout.rightMargin: Theme.contentGap
            Label {
                objectName: "articleTitle"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: pane.doc.title
                textFormat: Text.PlainText
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.titleSize
                font.bold: true
                color: Theme.green
                elide: Text.ElideMiddle
            }
            ActionButton {
                visible: !pane.info.word && !pane.info.fileName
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
            objectName: "articleSource"
            visible: !!pane.doc.location
            Layout.topMargin: Theme.relatedGap
            Layout.leftMargin: Theme.contentGap
            Layout.rightMargin: Theme.contentGap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: pane.doc.location
            textFormat: Text.PlainText
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            elide: Text.ElideMiddle
        }
        ScrollView {
            id: scroll
            Layout.topMargin: Theme.contentGap
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                id: body
                objectName: "articleText"
                readonly property var matches: pane.doc.positions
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
                    jump(1);
                }
                function display() {
                    // 搜索只改变颜色，选区与正文共用同一套纯文本位置。
                    text = pane.doc.plain;
                    pane.documents.styleArticle(textDocument, Theme.readingLineHeight,
                                                pane.doc.positions, pane.doc.word.length);
                    Qt.callLater(reset);
                }
                Component.onCompleted: display()
                Connections {
                    target: pane
                    function onDocChanged() { body.display(); }
                }
                readOnly: true
                selectByMouse: true
                persistentSelection: true
                selectionColor: Theme.darkGreen
                selectedTextColor: Theme.paper
                padding: 0
                leftPadding: Theme.contentGap
                rightPadding: Theme.contentGap
                color: Theme.ink
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.readingSize
                background: null
            }
        }
    }

    Divider { visible: dateHelp.visible; Layout.fillWidth: true; color: Theme.faint }
    RowLayout {
        id: dateHelp
        visible: pane.api.state.hasUndated && !pane.info.fileName
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.toolbarHeight
        ActionButton {
            objectName: "articleDateHelp"
            text: "如何按日期查看？"
            flat: true
            leftPadding: 6
            enabled: !pane.busy
            onClicked: pane.dateHelpRequested()
        }
    }
}
