import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var session
    required property string readingFamily
    required property bool canAnalyze
    readonly property bool canSaveAndAnalyze: canAnalyze && (settings.section === 1 || settings.section === 2)
    signal saveAndAnalyze()
    readonly property var settings: session.state
    spacing: 0

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 43
        Label {
            Layout.fillWidth: true
            text: "设置"
            font.family: pane.readingFamily
            font.pixelSize: Theme.titleSize
            font.bold: true
            color: Theme.green
        }
        ActionButton {
            text: "返回工作区"
            icon.source: "../assets/arrow-left.svg"
            onClicked: pane.session.navigate(-1)
        }
    }
    Divider {
        Layout.fillWidth: true
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 48
        visible: pane.settings.pending
        color: Theme.notice
        RowLayout {
            anchors.fill: parent
            anchors.margins: 8
            Label {
                Layout.fillWidth: true
                text: "当前页的修改尚未保存。"
                color: Theme.noticeInk
            }
            ActionButton {
                text: "继续编辑"
                onClicked: pane.session.keepEditing()
            }
            ActionButton {
                text: "放弃修改"
                danger: true
                onClicked: pane.session.discard()
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.topMargin: 16
        spacing: 0
        ColumnLayout {
            Layout.preferredWidth: 163
            Layout.fillHeight: true
            Layout.rightMargin: 12
            spacing: 4
            Repeater {
                model: pane.settings.sections
                delegate: ItemDelegate {
                    id: sectionButton
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true
                    implicitHeight: 32
                    highlighted: pane.settings.section === index
                    text: modelData
                    font.bold: highlighted
                    palette.text: highlighted ? Theme.green : Theme.ink
                    background: Rectangle {
                        color: sectionButton.highlighted ? Theme.selection : sectionButton.hovered ? Theme.hover : "transparent"
                        radius: 3
                        Rectangle {
                            visible: sectionButton.highlighted || sectionButton.visualFocus
                            color: Theme.green
                            width: 2
                            height: parent.height
                        }
                    }
                    onClicked: pane.session.navigate(index)
                }
            }
            Item {
                Layout.fillHeight: true
            }
        }
        Divider {
            Layout.fillHeight: true
            Layout.preferredWidth: 1
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 16
            spacing: 0

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: pane.settings.section === 0 ? 0 : pane.settings.section === 3 ? 2 : 1

                ScrollView {
                    contentWidth: availableWidth
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ColumnLayout {
                        width: Math.min(parent.width, 720)
                        spacing: 4
                        Label {
                            text: "分析设置"
                            color: Theme.green
                            font.family: pane.readingFamily
                            font.pixelSize: Theme.sectionSize
                            font.bold: true
                            Layout.bottomMargin: 8
                        }
                        Label {
                            visible: pane.settings.project
                            text: "此作品使用独立词表。修改后请在工作台保存作品。"
                            color: Theme.green
                        }
                        Repeater {
                            model: pane.settings.project ? [] : [
                                {
                                    key: "dictionary",
                                    name: "个人词典文件"
                                },
                                {
                                    key: "stopwords",
                                    name: "停用词文件"
                                }
                            ]
                            delegate: ColumnLayout {
                                id: field
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.bottomMargin: 12
                                spacing: 4
                                FieldLabel {
                                    text: field.modelData.name
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    InputField {
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        text: pane.settings.draft[field.modelData.key] ?? ""
                                        placeholderText: "使用默认词表"
                                        Accessible.name: field.modelData.name
                                        onTextEdited: pane.session.edit(field.modelData.key, text)
                                        onAccepted: pane.session.save()
                                    }
                                    ActionButton {
                                        text: "选择文件…"
                                        onClicked: {
                                            listFile.key = field.modelData.key;
                                            listFile.open();
                                        }
                                    }
                                }
                            }
                        }
                        FieldLabel {
                            text: "分析批量"
                        }
                        RowLayout {
                            NumberField {
                                objectName: "analysisBatch"
                                Layout.preferredWidth: 120
                                to: Number.MAX_SAFE_INTEGER
                                value: pane.settings.draft.batch ?? 32
                                Accessible.name: "分析批量"
                                onValueModified: pane.session.edit("batch", Math.round(value))
                            }
                            Label {
                                text: "句 / 批"
                                color: Theme.muted
                                font.pixelSize: Theme.metaSize
                            }
                        }
                        Label {
                            Layout.bottomMargin: 12
                            text: "默认 32，内存不足时可调小。"
                            color: Theme.muted
                            font.pixelSize: Theme.metaSize
                        }
                        FieldLabel {
                            text: "最少出现次数"
                        }
                        RowLayout {
                            NumberField {
                                Layout.preferredWidth: 120
                                to: Number.MAX_SAFE_INTEGER
                                value: pane.settings.draft.minimum ?? 2
                                Accessible.name: "最少出现次数"
                                onValueModified: pane.session.edit("minimum", Math.round(value))
                            }
                            Label {
                                text: "次"
                                color: Theme.muted
                                font.pixelSize: Theme.metaSize
                            }
                        }
                    }
                }

                ColumnLayout {
                    spacing: 4
                    Label {
                        text: pane.settings.section === 1 ? "个人词典" : "停用词"
                        font.family: pane.readingFamily
                        font.pixelSize: Theme.sectionSize
                        font.bold: true
                        color: Theme.green
                    }
                    Label {
                        text: "每行一个词。个人词典优先于停用词。"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    Label {
                        Layout.fillWidth: true
                        text: pane.settings.project ? "作品内的独立词表" : pane.settings.path ? "当前文件：" + pane.settings.path : "使用默认词表"
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.topMargin: 4
                        horizontalAlignment: Text.AlignRight
                        text: pane.settings.count + " 个词"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.bottomMargin: 8
                        contentWidth: availableWidth
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        clip: true
                        TextArea {
                            objectName: "wordEditor"
                            text: pane.settings.draft.text ?? ""
                            Accessible.name: pane.settings.section === 1 ? "个人词典内容" : "停用词内容"
                            textFormat: TextEdit.PlainText
                            wrapMode: TextEdit.Wrap
                            selectByMouse: true
                            selectionColor: Theme.selection
                            selectedTextColor: Theme.ink
                            padding: 8
                            font.pixelSize: 14
                            onTextChanged: {
                                if (activeFocus && pane.settings.draft.text !== undefined && text !== pane.settings.draft.text)
                                    pane.session.edit("text", text);
                            }
                            background: Rectangle {
                                radius: 4
                                color: Theme.paper
                                border.color: Theme.line
                            }
                        }
                    }
                }

                ColumnLayout {
                    spacing: 4
                    Label {
                        Layout.bottomMargin: 8
                        text: "应用维护"
                        font.family: pane.readingFamily
                        font.pixelSize: Theme.sectionSize
                        font.bold: true
                        color: Theme.green
                    }
                    FieldLabel {
                        text: "日志级别"
                    }
                    ComboField {
                        Layout.preferredWidth: 120
                        model: pane.settings.levels
                        textRole: "label"
                        valueRole: "value"
                        currentIndex: indexOfValue(pane.settings.draft.level ?? "WARNING")
                        Accessible.name: "日志级别"
                        onActivated: pane.session.edit("level", currentValue)
                    }
                    ActionButton {
                        Layout.topMargin: 12
                        text: "清理缓存"
                        onClicked: pane.session.clearCache()
                    }
                    Label {
                        text: "清理已加载的模型和界面缓存。"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    ActionButton {
                        Layout.topMargin: 12
                        text: "重置面板布局"
                        onClicked: pane.session.resetLayout()
                    }
                    Label {
                        Layout.topMargin: 12
                        Layout.fillWidth: true
                        text: pane.settings.profile
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    ActionButton {
                        text: "打开应用数据目录"
                        icon.source: "../assets/folder-open.svg"
                        onClicked: pane.session.openProfile()
                    }
                    ActionButton {
                        objectName: "uninstallApplication"
                        Layout.topMargin: 12
                        visible: pane.settings.canUninstall
                        enabled: !pane.settings.dirty
                        text: "卸载应用…"
                        onClicked: confirmUninstall.open()
                    }
                    Item {
                        Layout.fillHeight: true
                    }
                }
            }
            Divider {
                Layout.fillWidth: true
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.toolbarHeight
                spacing: 8
                Label {
                    Layout.fillWidth: true
                    text: pane.settings.error || pane.settings.notice || (pane.settings.dirty ? "有未保存的修改" : "")
                    color: pane.settings.error ? Theme.error : Theme.muted
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.metaSize
                }
                ActionButton {
                    enabled: pane.settings.dirty
                    text: "撤销修改"
                    onClicked: pane.session.undo()
                }
                ActionButton {
                    objectName: "saveSettings"
                    enabled: pane.settings.dirty
                    primary: !pane.canSaveAndAnalyze
                    text: pane.settings.section === 0 || pane.settings.section === 3 ? "保存设置" : pane.settings.project ? "应用词表" : "保存词表"
                    onClicked: pane.session.save()
                }
                ActionButton {
                    objectName: "saveSettingsAndAnalyze"
                    visible: pane.canSaveAndAnalyze
                    enabled: pane.settings.dirty && !pane.settings.pending
                    text: pane.settings.project ? "应用并重新分析" : "保存并重新分析"
                    primary: true
                    onClicked: pane.saveAndAnalyze()
                }
            }
        }
    }
    Dialog {
        id: confirmUninstall
        objectName: "confirmUninstall"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: 360
        title: "卸载拾言 Wordkeep"
        onAccepted: pane.session.uninstall()

        contentItem: Label {
            wrapMode: Text.Wrap
            text: "卸载拾言 Wordkeep 并删除本机数据？\n\n应用、设置、个人词典、停用词、日志和缓存将被移除。导入的博文、自选文件和导出图片会保留。"
        }
        footer: DialogButtonBox {
            ActionButton {
                objectName: "cancelUninstall"
                text: "取消"
                focus: true
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            ActionButton {
                objectName: "acceptUninstall"
                text: "卸载"
                DialogButtonBox.buttonRole: DialogButtonBox.DestructiveRole
                onClicked: confirmUninstall.accept()
            }
        }
    }
    FileDialog {
        id: listFile
        property string key: ""
        title: "选择词表文件"
        nameFilters: ["词表 (*.txt)", "所有文件 (*)"]
        onAccepted: pane.session.choosePath(key, selectedFile)
    }
}
