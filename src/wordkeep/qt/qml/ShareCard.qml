import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Dialog {
    id: card
    required property var api
    readonly property var share: api.card.share
    property var themes: []
    property int themeIndex: 0
    property var choices: []
    property string excerpt: ""
    readonly property var current: choices[posts.currentIndex] || null
    modal: true
    focus: true
    padding: 18
    anchors.centerIn: parent
    width: Math.min(980, parent.width - 48)
    height: Math.min(790, parent.height - 48)
    closePolicy: Popup.CloseOnEscape
    Overlay.modal: Rectangle { color: Theme.modalScrim }
    background: Rectangle { color: Theme.surface; border.color: Theme.line; radius: 6 }

    function showCard() {
        themeIndex = 0;
        subject.clear();
        if (!themes.length)
            themes = api.card.shareThemes();
        include.checked = false;
        withQuote.checked = false;
        dated.checked = true;
        zoom.checked = false;
        excerpt = "";
        api.openShare();
        choices = api.card.shareChoices();
        posts.currentIndex = choices.length ? 0 : -1;
        open();
    }

    function refresh() {
        if (opened)
            api.card.renderShare(include.checked, withQuote.checked ? posts.currentIndex : -1,
                                excerpt, dated.checked, themeIndex, subject.text);
    }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Label {
                Layout.fillWidth: true
                text: "年度分享卡"
                font.family: card.api.readingFamily
                font.pixelSize: Theme.titleSize
                font.bold: true
                color: Theme.green
            }
            ActionButton {
                id: zoom
                objectName: "zoomShare"
                checkable: true
                text: checked ? "适应窗口" : "放大至 100%"
                onToggled: { viewport.contentX = 0; viewport.contentY = 0; }
            }
            ActionButton { text: "关闭"; onClicked: card.close() }
        }
        RowLayout {
            spacing: 24
            Layout.fillWidth: true
            Layout.fillHeight: true
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                Layout.minimumHeight: 0
                color: Theme.mat
                Label {
                    anchors.centerIn: parent
                    width: parent.width - 24
                    visible: !card.share.image && !!card.share.error
                    text: card.share.error
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    color: Theme.error
                }
                Flickable {
                    id: viewport
                    anchors.fill: parent
                    anchors.margins: 10
                    clip: true
                    contentWidth: Math.max(width, preview.width)
                    contentHeight: Math.max(height, preview.height)
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    ScrollBar.horizontal: ScrollBar {}
                    Image {
                        id: preview
                        objectName: "sharePreview"
                        width: zoom.checked ? sourceSize.width : Math.min(viewport.width, viewport.height / 1.5)
                        height: width * 1.5
                        x: Math.max(0, (viewport.width - width) / 2)
                        y: Math.max(0, (viewport.height - height) / 2)
                        source: card.share.image
                        cache: false
                        fillMode: Image.PreserveAspectFit
                        Accessible.name: "年度分享卡预览"
                    }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 326
                Layout.maximumWidth: 326
                Layout.fillHeight: true
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    FieldLabel { text: "称呼" }
                    InputField {
                        id: subject
                        objectName: "shareSubject"
                        Layout.fillWidth: true
                        Accessible.name: "分享卡称呼"
                        placeholderText: "我（可填姓名或昵称）"
                        selectByMouse: true
                        onTextEdited: card.refresh()
                    }
                }
                Label {
                    Layout.topMargin: 8
                    text: "背景"
                    font.weight: Font.DemiBold
                    color: Theme.ink
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: card.themes
                        delegate: AbstractButton {
                            id: option
                            required property int index
                            required property var modelData
                            objectName: "shareTheme-" + modelData.key
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            implicitHeight: 73
                            hoverEnabled: true
                            checked: card.themeIndex === index
                            Accessible.name: modelData.name + "背景"
                            Accessible.role: Accessible.RadioButton
                            onClicked: {
                                if (checked)
                                    return;
                                card.themeIndex = index;
                                card.refresh();
                            }
                            contentItem: Column {
                                spacing: 4
                                Item {
                                    width: parent.width
                                    height: 50
                                    clip: true
                                    Image {
                                        anchors.fill: parent
                                        anchors.margins: 3
                                        source: option.modelData.image
                                        fillMode: Image.PreserveAspectCrop
                                        verticalAlignment: Image.AlignBottom
                                        mipmap: true
                                        clip: true
                                    }
                                    Rectangle {
                                        anchors.fill: parent
                                        color: "transparent"
                                        radius: Theme.controlRadius
                                        border.width: option.checked || option.visualFocus ? 2 : 1
                                        border.color: option.visualFocus ? Theme.warm
                                                      : option.checked || option.hovered ? Theme.green : Theme.line
                                    }
                                }
                                Label {
                                    width: parent.width
                                    text: option.modelData.name
                                    horizontalAlignment: Text.AlignHCenter
                                    font.pixelSize: Theme.metaSize
                                    font.weight: option.checked ? Font.DemiBold : Font.Normal
                                    color: option.checked ? Theme.green : Theme.muted
                                }
                            }
                        }
                    }
                }
                Divider { Layout.fillWidth: true }
                CheckBox {
                    id: include
                    objectName: "includeShareTerm"
                    visible: !!card.share.term
                    Layout.fillWidth: true
                    text: "加入「" + card.share.term + "」的统计"
                    onToggled: card.refresh()
                }
                Divider { Layout.fillWidth: true; visible: include.visible }
                CheckBox {
                    id: withQuote
                    objectName: "includeShareQuote"
                    enabled: card.choices.length > 0
                    text: "加入原文摘句"
                    onToggled: card.refresh()
                }
                Label {
                    Layout.fillWidth: true
                    color: Theme.muted
                    wrapMode: Text.Wrap
                    text: card.share.term ? "从含「" + card.share.term + "」的 " + card.choices.length + " 条记录中选择。" : "从这一年的记录中选择。"
                    textFormat: Text.PlainText
                }
                ComboField {
                    id: posts
                    objectName: "sharePost"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    enabled: withQuote.checked
                    model: card.choices
                    textRole: "label"
                    Accessible.name: "选择摘句来源"
                    onActivated: {
                        card.excerpt = "";
                        source.deselect();
                        card.refresh();
                    }
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 60
                    visible: withQuote.checked
                    contentWidth: availableWidth
                    TextArea {
                        id: source
                        objectName: "shareOriginal"
                        readOnly: true
                        selectByMouse: true
                        persistentSelection: true
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        font.family: card.api.readingFamily
                        font.pixelSize: 17
                        text: card.current ? card.current.text : ""
                        readonly property int selectionLength: Array.from(selectedText.trim()).length
                        color: Theme.ink
                        selectionColor: Theme.green
                        selectedTextColor: Theme.paper
                        background: Rectangle { color: Theme.paper; radius: Theme.controlRadius }
                    }
                }
                RowLayout {
                    visible: withQuote.checked
                    Label {
                        Layout.fillWidth: true
                        text: source.selectionLength ? "已选 " + source.selectionLength + " / 72 字" : "可划选最多 72 个字"
                        font.pixelSize: Theme.metaSize
                        color: source.selectionLength > 72 ? Theme.error : Theme.muted
                    }
                    ActionButton {
                        objectName: "useSelection"
                        text: "使用选中原文"
                        enabled: source.selectionLength > 0 && source.selectionLength <= 72
                        onClicked: {
                            card.excerpt = source.selectedText.trim();
                            card.refresh();
                        }
                    }
                }
                CheckBox {
                    id: dated
                    objectName: "includeShareDate"
                    visible: withQuote.checked
                    text: "显示原文日期"
                    onToggled: card.refresh()
                }
                Item { visible: !withQuote.checked; Layout.fillHeight: true }
                Label {
                    Layout.fillWidth: true
                    visible: !!card.share.image && !!card.share.error
                    text: card.share.error
                    wrapMode: Text.Wrap
                    color: Theme.error
                }
                Divider { Layout.fillWidth: true }
                RowLayout {
                    Label {
                        Layout.fillWidth: true
                        text: "900 × 1350 px · 2∶3"
                        color: Theme.muted
                    }
                    ActionButton {
                        objectName: "saveShareCard"
                        primary: true
                        enabled: !!card.share.image
                        text: "保存 PNG"
                        onClicked: {
                            save.selectedFile = card.api.card.pngDestination();
                            save.open();
                        }
                    }
                }
            }
        }
    }

    FileDialog {
        id: save
        objectName: "shareSaveFile"
        title: "导出年度回顾"
        fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]
        defaultSuffix: "png"
        onAccepted: {
            if (card.api.card.exportPng(selectedFile))
                card.close();
        }
    }
}
