import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var session
    required property string readingFamily
    required property bool canAnalyze
    readonly property bool canSaveAndAnalyze: canAnalyze && (settings.section === 1 || settings.section === 2)
    signal saveAndAnalyze()
    readonly property var settings: session.state
    readonly property bool showingAbout: settings.section === 4
    readonly property bool licenseOpen: !!about.item && about.item.licenseOpen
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
            objectName: "backFromSettings"
            text: "返回工作区"
            icon.source: "../assets/arrow-left.svg"
            onClicked: pane.session.navigate(-1)
        }
    }
    Divider {
        Layout.fillWidth: true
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
                    objectName: "settingsSection" + index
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
                // The two word lists share one editor.
                currentIndex: [0, 1, 1, 2, 3][pane.settings.section]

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
                        FieldLabel {
                            text: "最少出现次数"
                        }
                        RowLayout {
                            NumberField {
                                objectName: "minimumOccurrences"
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
                        FieldLabel {
                            Layout.topMargin: 12
                            text: "每批处理句数"
                        }
                        RowLayout {
                            NumberField {
                                objectName: "analysisBatch"
                                Layout.preferredWidth: 120
                                to: Number.MAX_SAFE_INTEGER
                                value: pane.settings.draft.batch ?? 32
                                Accessible.name: "每批处理句数"
                                onValueModified: pane.session.edit("batch", Math.round(value))
                            }
                            Label {
                                text: "句"
                                color: Theme.muted
                                font.pixelSize: Theme.metaSize
                            }
                        }
                        Label {
                            text: "默认每批 32 句。拾言会根据可用内存自动调整并行任务数。"
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            color: Theme.muted
                            font.pixelSize: Theme.metaSize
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
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: pane.settings.cleanup || "每行一个词。加入另一张词表时，会先请你确认移动。"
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
                            font.pixelSize: Theme.bodySize
                            onTextChanged: {
                                if (activeFocus && pane.settings.draft.text !== undefined && text !== pane.settings.draft.text)
                                    pane.session.edit("text", text);
                            }
                            background: Rectangle {
                                radius: Theme.controlRadius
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
                Loader {
                    id: about
                    active: pane.showingAbout
                    sourceComponent: AboutPane {
                        session: pane.session
                        readingFamily: pane.readingFamily
                    }
                }
            }
            Divider {
                visible: !pane.showingAbout
                Layout.fillWidth: true
            }
            RowLayout {
                visible: !pane.showingAbout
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
                    enabled: pane.settings.dirty || !!pane.settings.cleanup
                    primary: !pane.canSaveAndAnalyze
                    text: pane.settings.section === 0 || pane.settings.section === 3 ? "保存设置" : "保存词表"
                    onClicked: pane.session.save()
                }
                ActionButton {
                    objectName: "saveSettingsAndAnalyze"
                    visible: pane.canSaveAndAnalyze
                    enabled: pane.settings.dirty && !pane.settings.pending
                    text: "保存并重新分析"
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
            text: "卸载拾言 Wordkeep 并删除本机数据？\n\n应用、设置、个人词典、停用词、日志和缓存将被移除。导入的原始文件、自选文件和导出图片会保留。"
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
}
