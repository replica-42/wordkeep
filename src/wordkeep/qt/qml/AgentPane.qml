import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: pane
    required property var agent
    required property string readingFamily
    readonly property var info: agent.state
    contentWidth: availableWidth
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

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
            text: "启用后，持有令牌的本机 Agent 可以阅读和移除原文、修改设置和词表、生成词云。由 Agent 指定导入文件、蒙版图片和导出位置。整份移除须在窗口确认，磁盘上的文件会保留。"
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
    }
}
