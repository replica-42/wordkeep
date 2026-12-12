import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

PaneSplit {
    id: panel
    required property var openSettings
    readonly property var work: api.state
    readonly property var pageData: api.termPage
    readonly property var detail: api.termDetail
    layoutName: "terms"
    orientation: Qt.Vertical
    secondSize: 230

    ColumnLayout {
        SplitView.minimumHeight: 145
        SplitView.fillHeight: true
        spacing: 0

        InputField {
            id: search
            Layout.fillWidth: true
            Layout.leftMargin: 4
            Layout.rightMargin: 4
            Layout.topMargin: 8
            Layout.bottomMargin: 6
            leftPadding: 30
            rightPadding: text.length ? 34 : 8
            placeholderText: "搜索词语"
            Accessible.name: placeholderText
            text: panel.pageData.query
            onTextEdited: {
                panel.api.searchTerms(text);
                list.positionViewAtBeginning();
            }
            Image {
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                source: "../assets/search.svg"
                width: 16
                height: 16
            }
            ActionButton {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: search.text.length > 0
                flat: true
                square: true
                icon.source: "../assets/close.svg"
                Accessible.name: "清除搜索"
                onClicked: {
                    panel.api.searchTerms("");
                    list.positionViewAtBeginning();
                    search.forceActiveFocus();
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 34
            spacing: 0
            Repeater {
                model: ["词语", "出现次数", "博文数"]
                delegate: ActionButton {
                    id: sortButton
                    required property int index
                    required property string modelData
                    Layout.fillWidth: index === 0
                    Layout.preferredWidth: index === 1 ? 104 : 76
                    Layout.rightMargin: index === 2 ? 8 : 0
                    flat: true
                    text: modelData
                    icon.source: panel.pageData.column === index ? (panel.pageData.ascending ? "../assets/arrow-up.svg" : "../assets/arrow-down.svg") : ""
                    Accessible.name: text + (panel.pageData.column === index ? (panel.pageData.ascending ? "，升序" : "，降序") : "")
                    contentItem: Row {
                        layoutDirection: sortButton.index === 0 ? Qt.LeftToRight : Qt.RightToLeft
                        spacing: 3
                        Image {
                            visible: source.toString().length > 0
                            source: sortButton.icon.source
                            width: 14
                            height: 14
                        }
                        Label {
                            text: sortButton.text
                            font.pixelSize: Theme.metaSize
                            color: Theme.muted
                        }
                    }
                    onClicked: {
                        panel.api.sortTerms(index);
                        list.positionViewAtBeginning();
                    }
                }
            }
        }
        Divider {
            Layout.fillWidth: true
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: panel.pageData.rows
            clip: true
            Accessible.name: "词频列表"
            ScrollBar.vertical: ScrollBar {}
            Label {
                x: 8
                y: 16
                width: Math.max(0, list.width - 16)
                wrapMode: Text.WordWrap
                visible: list.count === 0
                text: panel.work.hasTerms ? "没有匹配的词语。" : "未分析出词语，可扩大日期范围或检查词表。"
                font.pixelSize: Theme.metaSize
                color: Theme.muted
            }
            delegate: ItemDelegate {
                id: row
                required property int index
                required property var modelData
                width: ListView.view.width - 8
                height: 33
                padding: 0
                activeFocusOnTab: index === 0 || highlighted
                text: modelData.word
                highlighted: panel.detail.word === modelData.word
                Accessible.name: text + "，" + modelData.count + " 次，" + modelData.docs + " 篇"
                background: Rectangle {
                    color: row.highlighted ? Theme.selection : row.hovered || row.visualFocus ? Theme.hover : "transparent"
                    Rectangle {
                        color: Theme.faint
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                    }
                }
                contentItem: RowLayout {
                    spacing: 0
                    Label {
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        text: row.modelData.word
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    Label {
                        Layout.preferredWidth: 104
                        horizontalAlignment: Text.AlignRight
                        rightPadding: 8
                        text: row.modelData.count
                    }
                    AbstractButton {
                        id: docs
                        Layout.preferredWidth: 76
                        Layout.fillHeight: true
                        enabled: !panel.work.stale && !panel.work.busy
                        hoverEnabled: true
                        Accessible.name: "查看「" + row.modelData.word + "」的 " + row.modelData.docs + " 篇原文"
                        ToolTip.visible: hovered
                        ToolTip.text: Accessible.name
                        contentItem: Label {
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            rightPadding: 8
                            text: row.modelData.docs
                            color: docs.enabled ? Theme.green : Theme.muted
                            font.underline: docs.hovered || docs.visualFocus
                        }
                        onClicked: panel.api.readTerm(row.modelData.word)
                    }
                }
                onClicked: panel.api.selectTerm(text)
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
                        const target = index + (event.key === Qt.Key_Down ? 1 : -1);
                        if (target >= 0 && target < list.count) {
                            list.positionViewAtIndex(target, ListView.Contain);
                            panel.api.selectTerm(panel.pageData.rows[target].word);
                            const next = list.itemAtIndex(target);
                            if (next)
                                next.forceActiveFocus();
                        }
                        event.accepted = true;
                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        panel.api.selectTerm(text);
                        event.accepted = true;
                    }
                }
            }
        }
        PageFooter {
            Layout.fillWidth: true
            pageData: panel.pageData
            onTurn: step => {
                panel.api.turnPage(true, step);
                list.positionViewAtBeginning();
            }
        }
    }

    Item {
        SplitView.minimumHeight: 130
        SplitView.preferredHeight: 230

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 4
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            visible: panel.detail.word.length > 0
            spacing: 4
            Item {
                id: heading
                Layout.fillWidth: true
                implicitHeight: 34
                Label {
                    id: title
                    width: Math.min(implicitWidth, Math.max(0, heading.width - subtitle.implicitWidth - 12))
                    anchors.verticalCenter: parent.verticalCenter
                    font.family: panel.api.readingFamily
                    text: panel.detail.word
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.pixelSize: Theme.titleSize
                    font.bold: true
                    color: Theme.green
                }
                ActionButton {
                    id: subtitle
                    objectName: "readTerm"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: "查看 " + panel.detail.docs + " 篇原文"
                    enabled: !panel.work.stale && !panel.work.busy
                    onClicked: panel.api.readTerm(panel.detail.word)
                }
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                TextArea {
                    text: panel.detail.examples
                    textFormat: TextEdit.RichText
                    wrapMode: TextEdit.Wrap
                    readOnly: true
                    selectByMouse: true
                    padding: 0
                    color: Theme.ink
                    font.family: panel.api.readingFamily
                    font.pixelSize: 15
                    background: Item {}
                }
            }
            RowLayout {
                spacing: 8
                ActionButton {
                    text: panel.detail.stopwords ? "已在停用词" : "加入停用词…"
                    enabled: !panel.work.busy && !panel.work.stale && !panel.detail.stopwords
                    onClicked: panel.openSettings(2, panel.detail.word)
                }
                ActionButton {
                    text: panel.detail.dictionary ? "已在个人词典" : "加入个人词典…"
                    enabled: !panel.work.busy && !panel.work.stale && !panel.detail.dictionary
                    onClicked: panel.openSettings(1, panel.detail.word)
                }
                Item {
                    Layout.fillWidth: true
                }
            }
        }
    }
}
