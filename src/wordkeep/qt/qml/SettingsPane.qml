import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var session
    required property var agent
    required property string readingFamily
    readonly property var settings: session.state
    readonly property bool wordSection: settings.section === 1 || settings.section === 2
    readonly property bool showingAbout: settings.section === 5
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
                // 两份词表共用一个编辑器。
                currentIndex: [0, 1, 1, 2, 3, 4][pane.settings.section]

                ScrollView {
                    contentWidth: availableWidth
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ColumnLayout {
                        width: Math.min(parent.width, 720)
                        spacing: Theme.relatedGap
                        Label {
                            text: "分析设置"
                            color: Theme.green
                            font.family: pane.readingFamily
                            font.pixelSize: Theme.sectionSize
                            font.bold: true
                            Layout.bottomMargin: Theme.groupGap - Theme.relatedGap
                        }
                        RowLayout {
                            spacing: 6
                            FieldLabel {
                                text: "最少出现次数"
                            }
                            ToolButton {
                                id: minimumHelp
                                objectName: "minimumHelp"
                                implicitWidth: 22
                                implicitHeight: 22
                                hoverEnabled: true
                                padding: 0
                                Accessible.name: "最少出现次数的计算方式"
                                Accessible.description: explanation
                                readonly property string explanation: "按当前分析范围累计每个词的出现次数。\n设为 2 时，同一篇里出现两次，或两篇里各出现一次，都算达标。\n个人词典里的词出现一次就会保留。停用词始终排除。"
                                contentItem: Label {
                                    text: "?"
                                    font.bold: true
                                    font.pixelSize: Theme.metaSize
                                    color: Theme.green
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: width / 2
                                    border.color: minimumHelp.hovered ? Theme.green : Theme.line
                                    color: Theme.paper
                                }
                                ToolTip {
                                    objectName: "minimumTooltip"
                                    visible: minimumHelp.hovered || minimumHelp.visualFocus || minimumHelp.down
                                    x: minimumHelp.width + 8
                                    y: 0
                                    width: 344
                                    padding: 12
                                    text: minimumHelp.explanation
                                    contentItem: Label {
                                        text: minimumHelp.explanation
                                        color: Theme.paper
                                        wrapMode: Text.Wrap
                                        font.pixelSize: Theme.textSize
                                    }
                                    background: Rectangle {
                                        color: Theme.ink
                                        radius: Theme.controlRadius
                                    }
                                }
                            }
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
                    }
                }

                ColumnLayout {
                    spacing: Theme.relatedGap
                    Label {
                        text: pane.settings.section === 1 ? "个人词典" : "停用词"
                        font.family: pane.readingFamily
                        font.pixelSize: Theme.sectionSize
                        font.bold: true
                        color: Theme.green
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.bottomMargin: Theme.contentGap - Theme.relatedGap
                        wrapMode: Text.Wrap
                        text: pane.settings.editingWords ? "每行一个词。离开此页会放弃未保存的修改。"
                            : pane.settings.section === 1 ? "优先把这些词识别为一个整体，出现一次就会保留。"
                            : "分析时忽略这些词。"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    Label {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignRight
                        visible: pane.settings.editingWords
                        text: pane.settings.count + " 个词"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    Loader {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.bottomMargin: 8
                        active: pane.wordSection
                        sourceComponent: pane.settings.editingWords ? editor : savedWords
                        onLoaded: {
                            if (pane.settings.editingWords)
                                item.focusEditor();
                        }
                    }
                    Component {
                        id: savedWords
                        WordListView {
                            words: pane.settings.words
                            title: pane.settings.sections[pane.settings.section]
                        }
                    }
                    Component {
                        id: editor
                        ScrollView {
                            function focusEditor() { wordEditor.forceActiveFocus(); }
                            contentWidth: availableWidth
                            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                            clip: true
                            TextArea {
                                id: wordEditor
                                objectName: "wordEditor"
                                placeholderText: "每行输入一个词"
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
                                    if (pane.settings.editingWords && activeFocus && pane.settings.draft.text !== undefined && text !== pane.settings.draft.text)
                                        pane.session.edit("text", text);
                                }
                                background: Rectangle {
                                    radius: Theme.controlRadius
                                    color: Theme.paper
                                    border.color: Theme.green
                                }
                            }
                        }
                    }
                }

                ColumnLayout {
                    spacing: Theme.relatedGap
                    Label {
                        Layout.bottomMargin: Theme.groupGap - Theme.relatedGap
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
                        Layout.topMargin: Theme.groupGap - Theme.relatedGap
                        text: "清理缓存"
                        onClicked: pane.session.clearCache()
                    }
                    Label {
                        text: "清理已加载的模型和界面缓存。"
                        color: Theme.muted
                        font.pixelSize: Theme.metaSize
                    }
                    ActionButton {
                        Layout.topMargin: Theme.groupGap - Theme.relatedGap
                        text: "重置面板布局"
                        onClicked: pane.session.resetLayout()
                    }
                    Label {
                        Layout.topMargin: Theme.groupGap - Theme.relatedGap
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
                    Item {
                        Layout.fillHeight: true
                    }
                }
                AgentPane {
                    agent: pane.agent
                    readingFamily: pane.readingFamily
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
                visible: pane.settings.section < 4
                Layout.fillWidth: true
            }
            RowLayout {
                visible: pane.settings.section < 4
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.toolbarHeight
                spacing: 8
                Label {
                    Layout.fillWidth: true
                    text: pane.settings.error || pane.settings.notice || pane.settings.cleanup || (!pane.wordSection && pane.settings.dirty ? "有未保存的修改" : "")
                    color: pane.settings.error ? Theme.error : Theme.muted
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.metaSize
                }
                ActionButton {
                    objectName: "editWords"
                    visible: pane.wordSection && !pane.settings.editingWords
                    enabled: pane.settings.canEditWords
                    primary: true
                    text: "编辑词表"
                    onClicked: pane.session.beginWordEdit()
                }
                ActionButton {
                    objectName: "cancelWordEdit"
                    visible: pane.settings.editingWords
                    text: "取消"
                    onClicked: pane.session.cancelWordEdit()
                }
                ActionButton {
                    objectName: "saveSettings"
                    visible: !pane.wordSection || pane.settings.editingWords
                    enabled: pane.settings.dirty || !!pane.settings.cleanup
                    primary: true
                    text: pane.settings.section === 0 || pane.settings.section === 3 ? "保存设置" : "保存词表"
                    onClicked: pane.session.save()
                }
            }
        }
    }
}
