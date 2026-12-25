import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: pane
    required property var agent
    required property string readingFamily
    readonly property var info: agent.state
    readonly property int savedPort: info.port
    contentWidth: availableWidth
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    ColumnLayout {
        width: Math.min(pane.availableWidth, 720)
        spacing: Theme.relatedGap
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
            text: "MCP 默认随窗口启动，关闭后拾言会记住你的选择。本机程序可通过 MCP 读取原文、修改词表和分析设置、生成并导出词云。助手发起的导入、替换和移除由助手确认，直接在工作区生效。磁盘上的原文件保持不变。"
            wrapMode: Text.Wrap
            color: Theme.ink
            lineHeight: 1.25
        }
        RowLayout {
            Layout.topMargin: Theme.groupGap - Theme.relatedGap
            spacing: 8
            Label {
                text: "本机端口"
                color: Theme.ink
            }
            InputField {
                id: port
                objectName: "agentPort"
                Accessible.name: "本机端口"
                Layout.preferredWidth: 88
                text: pane.visible ? String(pane.savedPort) : ""
                inputMethodHints: Qt.ImhDigitsOnly
                validator: RegularExpressionValidator { regularExpression: /[0-9]{1,5}/ }
                readonly property int value: Number(text)
                readonly property bool valid: value >= 1 && value <= 65535
                onAccepted: applyPort.click()
            }
            ActionButton {
                id: applyPort
                objectName: "applyAgentPort"
                readonly property bool retry: pane.info.enabled && pane.info.error !== "" && port.value === pane.savedPort
                text: retry ? "重试连接" : "应用端口"
                enabled: port.valid && (port.value !== pane.savedPort || retry)
                primary: enabled
                onClicked: pane.agent.setPort(port.value)
            }
            ActionButton {
                objectName: "copyAgentConfig"
                text: "复制 MCP 配置"
                onClicked: pane.agent.copyConfig()
            }
        }
        Label {
            Layout.fillWidth: true
            objectName: "agentStatus"
            text: !port.valid ? "请输入 1 到 65535 之间的端口号。"
                : pane.info.error || (!pane.info.enabled ? "连接已关闭" : pane.info.running ? "正在监听  ·  " + pane.info.url : "正在启动…")
            color: !port.valid || pane.info.error ? Theme.error : pane.info.running ? Theme.green : Theme.muted
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
        }
        Label {
            objectName: "agentPluginsTitle"
            Layout.topMargin: Theme.groupGap - Theme.relatedGap
            text: "插件与技能"
            color: Theme.green
            font.family: pane.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
        }
        Label {
            objectName: "agentPluginsDescription"
            Layout.fillWidth: true
            text: "插件包含技能和本机服务地址。已配置连接时，只需安装通用技能。"
            wrapMode: Text.Wrap
            color: Theme.ink
            lineHeight: 1.25
        }
        AgentActions {
            Layout.topMargin: Theme.contentGap - Theme.relatedGap
            agent: pane.agent
        }
        Label {
            visible: text.length > 0
            Layout.fillWidth: true
            text: pane.info.notice
            textFormat: Text.PlainText
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            wrapMode: Text.Wrap
        }
    }
}
