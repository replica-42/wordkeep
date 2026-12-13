import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

PaneSplit {
    id: panel
    readonly property var edits: api.edits
    readonly property var draft: edits.state
    readonly property bool editable: !work.busy && !work.stale
    readonly property bool picking: multiple.checked
    readonly property var work: api.state
    readonly property string unit: work.articles ? "篇" : "条"
    readonly property var pageData: api.termPage
    readonly property var detail: api.termDetail
    function actionFor(item, target) {
        const name = target === "dictionary" ? "个人词典" : "停用词";
        if (item[target])
            return { label: "移出" + name, target: "normal" };
        const move = item.dictionary || item.stopwords;
        return { label: (move ? "移至" : "加入") + name, target: target };
    }

    layoutName: "terms"
    orientation: Qt.Vertical
    secondSize: 230

    Connections {
        target: panel.api
        function onTermPageChanged() {
            Qt.callLater(() => {
                const index = panel.pageData.rows.findIndex(row => row.word === panel.detail.word);
                if (index >= 0)
                    list.positionViewAtIndex(index, ListView.Contain);
            });
        }
    }

    ColumnLayout {
        SplitView.minimumHeight: pendingActions.visible ? 192 : 150
        SplitView.fillHeight: true
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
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
            ActionButton {
                id: multiple
                objectName: "selectTerms"
                checkable: true
                text: checked ? "完成" : "多选"
                enabled: panel.editable
                onToggled: panel.edits.clear_selection()
            }
        }
        RowLayout {
            id: pendingActions
            Layout.fillWidth: true
            Layout.topMargin: 2
            Layout.bottomMargin: 8
            visible: panel.draft.pending.length > 0
            spacing: 4
            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                text: "待保存 " + panel.draft.pending.length + " 个词"
                elide: Text.ElideRight
                color: Theme.green
            }
            ActionButton {
                objectName: "undoWordEdits"
                controlHeight: 28
                flat: true
                text: "撤销"
                onClicked: panel.edits.undo()
            }
            ActionButton {
                objectName: "reviewWordEdits"
                controlHeight: 28
                text: "查看并保存…"
                primary: true
                enabled: panel.editable
                onClicked: review.open()
            }
        }
        Divider {
            objectName: "pendingDivider"
            visible: pendingActions.visible
            Layout.fillWidth: true
            Layout.bottomMargin: 3
        }
        RowLayout {
            objectName: "termHeaders"
            Layout.fillWidth: true
            Layout.preferredHeight: 32
            spacing: 0
            Repeater {
                model: panel.work.single ? ["词语", "出现次数"] : ["词语", "出现次数", panel.work.articles ? "文章数" : "记录数"]
                delegate: ActionButton {
                    id: sortButton
                    required property int index
                    required property string modelData
                    Layout.fillWidth: index === 0
                    Layout.preferredWidth: index === 1 ? 104 : 76
                    Layout.rightMargin: index === (panel.work.single ? 1 : 2) ? 8 : 0
                    flat: true
                    leftPadding: 8
                    rightPadding: 8
                    controlHeight: 28
                    text: modelData
                    icon.source: panel.pageData.column === index ? (panel.pageData.ascending ? "../assets/arrow-up.svg" : "../assets/arrow-down.svg") : ""
                    Accessible.name: text + (panel.pageData.column === index ? (panel.pageData.ascending ? "，升序" : "，降序") : "")
                    contentItem: Row {
                        layoutDirection: sortButton.index === 0 ? Qt.LeftToRight : Qt.RightToLeft
                        spacing: 3
                        Image {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: source.toString().length > 0
                            source: sortButton.icon.source
                            width: 14
                            height: 14
                        }
                        Label {
                            anchors.verticalCenter: parent.verticalCenter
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
                text: "没有匹配的词语。"
                font.pixelSize: Theme.metaSize
                color: Theme.muted
            }
            delegate: ItemDelegate {
                id: row
                required property int index
                required property var modelData
                width: ListView.view.width - 8
                height: 31
                padding: 0
                activeFocusOnTab: index === 0 || highlighted
                text: modelData.word
                readonly property var stopAction: panel.actionFor(modelData, "stopwords")
                readonly property var dictAction: panel.actionFor(modelData, "dictionary")
                readonly property bool chosen: panel.draft.selected.includes(text)
                readonly property string target: typeof panel.draft.targets[text] === "string" ? panel.draft.targets[text] : ""
                highlighted: panel.picking ? chosen : panel.detail.word === modelData.word
                Accessible.name: text + "，" + modelData.count + " 次，" + modelData.docs + " " + panel.unit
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
                    CheckBox {
                        visible: panel.picking
                        checked: row.chosen
                        enabled: panel.editable
                        padding: 2
                        Accessible.name: "选择「" + row.text + "」"
                        onClicked: panel.edits.toggle(row.text)
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        text: row.modelData.word
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    ActionButton {
                        visible: !!row.target || (!panel.picking && panel.editable && (row.highlighted || row.hovered || row.visualFocus || rowMenu.opened))
                        controlHeight: 26
                        flat: true
                        leftPadding: 4
                        rightPadding: 4
                        enabled: panel.editable
                        LayoutMirroring.enabled: !row.target
                        spacing: 2
                        icon.source: row.target ? "" : rowMenu.opened ? "../assets/arrow-up.svg" : "../assets/arrow-down.svg"
                        icon.width: 14
                        icon.height: 14
                        text: row.target ? (row.width < 420 ? "撤销" : (row.target === "normal" ? "移出" : row.target === "stopwords" ? "停用词" : "个人词典") + " · 撤销") : "改词"
                        Accessible.name: row.text + "，" + text
                        onClicked: row.target ? panel.edits.remove(row.text) : rowMenu.open()
                        ActionMenu {
                            id: rowMenu
                            x: Math.round((parent.width - width) / 2)
                            y: parent.height + 4
                            Action {
                                text: row.stopAction.label
                                icon.source: "../assets/minus-circle.svg"
                                onTriggered: panel.edits.stage(row.text, row.stopAction.target)
                            }
                            Action {
                                text: row.dictAction.label
                                icon.source: "../assets/book-plus.svg"
                                onTriggered: panel.edits.stage(row.text, row.dictAction.target)
                            }
                        }
                    }
                    Label {
                        Layout.preferredWidth: 104
                        horizontalAlignment: Text.AlignRight
                        rightPadding: 8
                        text: row.modelData.count
                    }
                    AbstractButton {
                        id: docs
                        visible: !panel.work.single
                        Layout.preferredWidth: 76
                        Layout.fillHeight: true
                        enabled: !panel.work.stale && !panel.work.busy
                        hoverEnabled: true
                        Accessible.name: "查看「" + row.modelData.word + "」的 " + row.modelData.docs + " " + panel.unit + "原文"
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
                onClicked: {
                    if (panel.picking && panel.editable)
                        panel.edits.toggle(text);
                    else
                        panel.api.selectTerm(text);
                }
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
                        if (panel.picking && panel.editable)
                            panel.edits.toggle(text);
                        else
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
            visible: panel.detail.word.length > 0 || panel.picking
            spacing: 4
            Item {
                id: heading
                visible: !panel.picking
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
                    text: panel.work.single ? "在原文中查看" : "查看 " + panel.detail.docs + " " + panel.unit + "原文"
                    enabled: !panel.work.stale && !panel.work.busy
                    onClicked: panel.api.readTerm(panel.detail.word)
                }
            }
            Label {
                visible: panel.picking
                Layout.fillWidth: true
                text: panel.draft.selected.length ? "已选 " + panel.draft.selected.length + " 个词" : "勾选多个词，选择要加入的词表。"
                font.family: panel.api.readingFamily
                font.pixelSize: Theme.titleSize
                color: Theme.green
                wrapMode: Text.Wrap
            }
            Label {
                visible: panel.picking
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: panel.draft.selected.join("、")
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                color: Theme.ink
            }
            ScrollView {
                visible: !panel.picking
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
                    font.pixelSize: Theme.bodySize
                    background: Item {}
                }
            }
            RowLayout {
                spacing: 8
                ActionButton {
                    objectName: "stageStopwords"
                    readonly property var edit: panel.actionFor(panel.picking ? ({}) : panel.detail, "stopwords")
                    text: edit.label
                    enabled: panel.editable && (panel.picking ? panel.draft.selected.length > 0 : !!panel.detail.word)
                    onClicked: panel.edits.stage(panel.picking ? "" : panel.detail.word, edit.target)
                }
                ActionButton {
                    objectName: "stageDictionary"
                    readonly property var edit: panel.actionFor(panel.picking ? ({}) : panel.detail, "dictionary")
                    text: edit.label
                    enabled: panel.editable && (panel.picking ? panel.draft.selected.length > 0 : !!panel.detail.word)
                    onClicked: panel.edits.stage(panel.picking ? "" : panel.detail.word, edit.target)
                }
                Item {
                    Layout.fillWidth: true
                }
            }
        }
    }

    Dialog {
        id: review
        objectName: "wordReview"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: 450
        height: Math.min(520, parent.height - 56, 180 + Math.max(1, panel.draft.pending.length) * 40 + (panel.work.error ? 42 : 0) + (panel.draft.cleanup ? 40 : 0))
        padding: 18
        background: Rectangle { color: Theme.surface; radius: 6 }
        contentItem: ColumnLayout {
            spacing: 12
            Label {
                text: "确认词表改动 · " + panel.draft.pending.length + " 个词"
                font.family: panel.api.readingFamily
                font.pixelSize: Theme.titleSize
                color: Theme.green
            }
            Label {
                Layout.fillWidth: true
                text: (panel.work.articles ? "保存后重新分析全部 " + panel.work.scopeCount + " 篇文章。" : "保存后重新分析所选的 " + panel.work.scopeCount + " 条记录。") + (panel.draft.cleanup ? "\n" + panel.draft.cleanup : "")
                color: Theme.muted
                wrapMode: Text.Wrap
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: panel.draft.pending
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: ListView.view.width - 12
                    height: 40
                    Label {
                        Layout.fillWidth: true
                        text: modelData.word
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    Label { text: modelData.label; color: Theme.green }
                    ActionButton {
                        flat: true
                        text: "撤销此项"
                        onClicked: {
                            panel.edits.remove(modelData.word);
                            if (!panel.draft.pending.length)
                                review.close();
                        }
                    }
                }
            }
            Label {
                visible: !!panel.work.error
                Layout.fillWidth: true
                text: panel.work.error
                wrapMode: Text.Wrap
                color: Theme.error
            }
            RowLayout {
                Layout.fillWidth: true
                ActionButton {
                    flat: true
                    text: "全部撤销"
                    onClicked: { panel.edits.discard(); review.close(); }
                }
                Item { Layout.fillWidth: true }
                ActionButton { text: "返回"; onClicked: review.close() }
                ActionButton {
                    objectName: "commitWordEdits"
                    text: "保存并重新分析"
                    primary: true
                    enabled: panel.editable && panel.draft.pending.length > 0
                    onClicked: {
                        if (panel.api.applyWordEdits()) {
                            multiple.checked = false;
                            review.close();
                        }
                    }
                }
            }
        }
    }
}
