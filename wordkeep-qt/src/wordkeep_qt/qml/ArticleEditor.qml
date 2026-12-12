import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var api
    readonly property var articles: api.articles
    spacing: 8

    function begin(update) {
        const draft = articles.beginEdit(update);
        if (!articles.state.editing)
            return;
        titleField.text = draft.title;
        body.text = draft.text;
        body.forceActiveFocus();
    }
    onVisibleChanged: {
        if (!visible) {
            titleField.clear();
            body.clear();
        }
    }
    Label {
        Layout.topMargin: 12
        text: pane.articles.state.updating ? "编辑正文" : "粘贴文章"
        color: Theme.green
        font.family: pane.api.readingFamily
        font.bold: true
        font.pixelSize: Theme.titleSize
    }
    InputField {
        id: titleField
        objectName: "articleTitle"
        Layout.fillWidth: true
        placeholderText: "标题（可选）"
        maximumLength: 160
        onAccepted: body.forceActiveFocus()
    }
    ScrollView {
        Layout.fillHeight: true
        Layout.fillWidth: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        background: Rectangle {
            color: Theme.paper
            radius: Theme.controlRadius
            border.color: body.activeFocus ? Theme.green : Theme.border
        }
        TextArea {
            id: body
            objectName: "articleBody"
            textFormat: TextEdit.PlainText
            placeholderText: "在这里输入或粘贴正文…"
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            font.family: pane.api.readingFamily
            font.pixelSize: Theme.readingSize
            padding: 12
            color: Theme.ink
            background: null
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.bottomMargin: 10
        spacing: 6
        Label {
            Layout.fillWidth: true
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            text: "仅在本次会话使用"
            wrapMode: Text.Wrap
        }
        ActionButton {
            objectName: "cancelArticle"
            text: "取消"
            onClicked: pane.articles.cancel()
        }
        ActionButton {
            objectName: "saveArticle"
            text: pane.articles.state.updating ? "保存修改" : pane.api.state.articles ? "加入文章" : "分析全文"
            primary: true
            enabled: body.length > 0 && !pane.api.state.busy
            onClicked: pane.articles.saveText(titleField.text, body.text)
        }
    }
}
