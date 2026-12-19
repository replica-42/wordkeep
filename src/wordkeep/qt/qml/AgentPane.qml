import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ScrollView {
    id: pane
    required property var agent
    required property string readingFamily
    readonly property var info: agent.state
    contentWidth: availableWidth
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    FolderDialog {
        id: picker
        property string role
        title: "选择授权文件夹"
        onAccepted: pane.agent.setFolder(role, selectedFolder)
    }

    ColumnLayout {
        width: Math.min(pane.availableWidth, 720)
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "允许本机 Agent 连接"
                color: Theme.green
                font.family: pane.readingFamily
                font.pixelSize: Theme.sectionSize
                font.bold: true
                Layout.fillWidth: true
            }
            ActionButton {
                objectName: "toggleAgent"
                primary: !pane.info.enabled
                text: pane.info.enabled ? "关闭连接" : "启用连接"
                onClicked: pane.agent.setEnabled(!pane.info.enabled)
            }
        }
        Label {
            Layout.fillWidth: true
            text: "连接后，Agent 可以阅读和移除当前范围内的原文、调整分析设置和全局词表、排版并生成词云。移除原文会保留磁盘上的文件。"
            wrapMode: Text.Wrap
            color: Theme.ink
            lineHeight: 1.25
        }
        Label {
            Layout.fillWidth: true
            objectName: "agentStatus"
            text: pane.info.error || (!pane.info.enabled ? "连接已关闭" : pane.info.running ? "正在监听  ·  " + pane.info.url : "正在启动…")
            color: pane.info.error ? Theme.error : pane.info.running ? Theme.green : Theme.muted
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
        }
        RowLayout {
            visible: pane.info.running
            spacing: 8
            ActionButton {
                objectName: "copyAgentConfig"
                text: "复制 MCP 配置"
                primary: true
                onClicked: pane.agent.copy(true)
            }
            ActionButton {
                text: "复制令牌"
                objectName: "copyAgentToken"
                onClicked: pane.agent.copy(false)
            }
            ActionButton {
                text: "重置令牌"
                objectName: "resetAgentToken"
                onClicked: pane.agent.resetToken()
            }
        }
        Label {
            visible: pane.info.running
            Layout.fillWidth: true
            text: pane.info.notice || "配置内含访问令牌，请只粘贴到受信任的客户端。重置后旧令牌立即失效。"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            wrapMode: Text.Wrap
        }

        Divider {
            Layout.topMargin: 12
            Layout.fillWidth: true
        }
        Label {
            text: "文件夹授权"
            color: Theme.green
            font.family: pane.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
            Layout.topMargin: 8
        }
        Label {
            text: "按需选择文件夹。导入可读取子目录，导出只会新建 PNG 文件。授权更改立即生效。"
            color: Theme.muted
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Repeater {
            model: [
                { role: "source", label: "导入素材" },
                { role: "mask", label: "图片蒙版" },
                { role: "export", label: "导出词云" }
            ]
            delegate: RowLayout {
                id: row
                required property var modelData
                readonly property string path: pane.info[modelData.role]
                Layout.fillWidth: true
                spacing: 12
                Label {
                    text: row.modelData.label
                    color: Theme.ink
                }
                Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: row.path || "未授权"
                    elide: Text.ElideMiddle
                    textFormat: Text.PlainText
                    color: Theme.muted
                    ToolTip.visible: hover.hovered && truncated
                    ToolTip.text: row.path
                    HoverHandler { id: hover }
                }
                ActionButton {
                    objectName: "agentFolder-" + row.modelData.role
                    text: row.path ? "更改…" : "选择…"
                    onClicked: {
                        picker.role = row.modelData.role;
                        picker.open();
                    }
                }
                ActionButton {
                    text: "移除"
                    flat: true
                    enabled: !!row.path
                    objectName: "agentRemove-" + row.modelData.role
                    onClicked: pane.agent.setFolder(row.modelData.role, "")
                }
            }
        }
    }
}
