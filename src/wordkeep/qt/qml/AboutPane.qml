import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: pane
    required property var session
    required property string readingFamily
    readonly property var info: session.aboutInfo()
    readonly property bool licenseOpen: licenses.visible
    property string linkError: ""

    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    component Heading: Label {
        Layout.fillWidth: true
        Layout.bottomMargin: 8
        color: Theme.green
        font.family: pane.readingFamily
        font.pixelSize: Theme.sectionSize
        font.bold: true
    }

    ColumnLayout {
        width: Math.min(pane.availableWidth - 16, 800)
        x: Math.round((pane.availableWidth - width) / 2)
        spacing: 0

        RowLayout {
            Layout.topMargin: Math.max(6, Math.min(48, (pane.height - 600) * 0.15))
            Layout.bottomMargin: 24
            Layout.rightMargin: 8
            Layout.fillWidth: true
            spacing: 14
            Image {
                source: "../assets/wordkeep.png"
                sourceSize: Qt.size(176, 176)
                Layout.preferredWidth: 88
                Layout.preferredHeight: 88
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                RowLayout {
                    spacing: 10
                    Label {
                        text: "拾言"
                        font.family: pane.readingFamily
                        font.pixelSize: 28
                        font.bold: true
                        color: Theme.darkGreen
                    }
                    Label {
                        text: "Wordkeep"
                        font.pixelSize: Theme.titleSize
                        font.weight: Font.Medium
                        color: Theme.green
                    }
                }
                Label {
                    objectName: "aboutVersion"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: "版本 " + pane.info.version + "   ·   " + pane.info.platform
                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.bodySize
                    color: Theme.ink
                }
                Label {
                    text: "© 2026 replica42"
                    color: Theme.muted
                    font.pixelSize: Theme.metaSize
                }
            }
            ColumnLayout {
                spacing: 8
                Label {
                    Layout.alignment: Qt.AlignHCenter
                    text: "基于 Qt " + pane.info.qt
                    color: Theme.muted
                    font.pixelSize: Theme.metaSize
                }
                ActionButton {
                    objectName: "openLicenses"
                    text: "开源许可…"
                    onClicked: licenses.open()
                }
            }
        }

        Frame {
            Layout.fillWidth: true
            padding: 20
            background: Rectangle {
                radius: 8
                color: Theme.paper
                border.color: Theme.line
            }
            contentItem: ColumnLayout {
                spacing: 0
                Heading { text: "支持" }
                Divider { Layout.fillWidth: true; Layout.bottomMargin: 6 }
                Repeater {
                    model: pane.info.links
                    delegate: RowLayout {
                        id: row
                        required property var modelData
                        readonly property bool email: modelData.key === "email"
                        Layout.fillWidth: true
                        spacing: 8
                        AbstractButton {
                            id: link
                            objectName: "support-" + row.modelData.key
                            Layout.fillWidth: true
                            implicitHeight: 38
                            leftPadding: 8
                            rightPadding: 8
                            hoverEnabled: true
                            Accessible.role: Accessible.Link
                            Accessible.name: row.modelData.label + "，" + row.modelData.title
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: row.email ? "打开默认邮件应用" : row.modelData.url
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            background: Rectangle {
                                color: link.hovered || link.visualFocus ? Theme.hover : "transparent"
                                radius: Theme.controlRadius
                            }
                            contentItem: RowLayout {
                                spacing: 12
                                Label {
                                    Layout.preferredWidth: 100
                                    text: row.modelData.label
                                    color: Theme.ink
                                }
                                Label {
                                    objectName: row.email ? "feedbackAddress" : ""
                                    Layout.fillWidth: true
                                    text: row.modelData.title
                                    color: Theme.green
                                    font.underline: link.hovered || link.visualFocus
                                }
                                Label {
                                    visible: !row.email
                                    text: "↗"
                                    color: Theme.green
                                    font.pixelSize: Theme.sectionSize
                                }
                            }
                            onClicked: {
                                if (pane.session.openSupport(row.modelData.key))
                                    pane.linkError = ""
                                else if (row.email)
                                    pane.linkError = "无法打开邮件应用，请复制邮箱地址后自行发送。"
                                else
                                    pane.linkError = "无法打开链接  " + row.modelData.url
                            }
                        }
                        ActionButton {
                            objectName: row.email ? "copyFeedbackEmail" : ""
                            visible: row.email
                            text: "复制邮箱"
                            icon.source: "../assets/copy.svg"
                            flat: true
                            onClicked: {
                                pane.session.copyFeedbackEmail()
                                pane.linkError = ""
                                ToolTip.show("邮箱地址已复制", 2000)
                            }
                        }
                    }
                }
                Label {
                    objectName: "supportError"
                    visible: !!pane.linkError
                    Layout.fillWidth: true
                    text: pane.linkError
                    wrapMode: Text.WrapAnywhere
                    color: Theme.error
                }
                Heading { text: "开源致谢"; Layout.topMargin: 22 }
                Divider { Layout.fillWidth: true; Layout.bottomMargin: 8 }
                Repeater {
                    model: [
                        { role: "桌面界面", names: "Qt for Python   ·   Remix Icon" },
                        { role: "中文分析", names: "HanLP   ·   ExecuTorch" },
                        { role: "词云绘制", names: "wordcloud   ·   Matplotlib" },
                        { role: "文章读取", names: "markdown-it-py   ·   legacy-doc" }
                    ]
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        Layout.preferredHeight: 32
                        spacing: 12
                        Label {
                            Layout.preferredWidth: 100
                            text: parent.modelData.role
                            color: Theme.muted
                        }
                        Label {
                            Layout.fillWidth: true
                            text: parent.modelData.names
                            color: Theme.ink
                        }
                    }
                }
            }
        }
        Item { Layout.preferredHeight: 16 }
    }

    Dialog {
        id: licenses
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(740, parent.width - 48)
        height: Math.min(570, parent.height - 48)
        padding: 20
        modal: true
        focus: true
        background: Rectangle {
            color: Theme.surface
            border.color: Theme.line
            radius: 8
        }
        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Heading { text: "开源许可"; Layout.bottomMargin: 0 }
                ComboField {
                    id: notice
                    objectName: "licenseChoice"
                    Layout.preferredWidth: 280
                    model: pane.info.licenses
                    Accessible.name: "选择许可或声明"
                }
            }
            ScrollView {
                id: paper
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                TextArea {
                    objectName: "licenseText"
                    text: licenses.visible ? pane.session.licenseText(notice.currentText) : ""
                    textFormat: pane.info.markdown.includes(notice.currentText)
                        ? TextEdit.MarkdownText : TextEdit.PlainText
                    onLinkActivated: url => {
                        if (url.startsWith("https://"))
                            Qt.openUrlExternally(url);
                    }
                    readOnly: true
                    palette.link: Theme.green
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    color: Theme.ink
                    padding: 14
                    rightPadding: 22
                    font.pixelSize: Theme.bodySize
                    background: Rectangle { color: Theme.paper; border.color: Theme.line }
                    onTextChanged: paper.contentItem.contentY = 0
                }
            }
            ActionButton {
                objectName: "closeLicenses"
                Layout.alignment: Qt.AlignRight
                text: "关闭"
                onClicked: licenses.close()
            }
        }
    }
}
