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

    function choosePackage(kind) {
        packageFile.kind = kind;
        packageFile.selectedFile = agent.packageDestination(kind);
        packageFile.open();
    }

    FileDialog {
        id: packageFile
        objectName: "agentPackageFile"
        property string kind
        title: "导出插件或技能"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ZIP 压缩包 (*.zip)"]
        defaultSuffix: "zip"
        onAccepted: pane.agent.exportPackage(kind, selectedFile)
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
            text: "配置内含访问令牌，请只粘贴到受信任的客户端。重置后旧令牌立即失效。"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
            wrapMode: Text.Wrap
        }
        Divider {
            Layout.fillWidth: true
            Layout.topMargin: 8
            Layout.bottomMargin: 6
        }
        Label {
            text: "插件与技能"
            color: Theme.green
            font.family: pane.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            text: "插件包含技能和本机服务地址，访问令牌需在客户端填写。已有拾言连接时，只需安装通用技能。"
            wrapMode: Text.Wrap
            color: Theme.ink
            lineHeight: 1.25
        }
        RowLayout {
            spacing: 8
            ActionButton {
                id: exportButton
                objectName: "exportAgentPackage"
                text: "导出安装包"
                icon.source: "../assets/arrow-down.svg"
                LayoutMirroring.enabled: true
                onClicked: packageMenu.open()
                ActionMenu {
                    id: packageMenu
                    width: 318
                    y: exportButton.height + 4
                    Action {
                        objectName: "exportPortablePlugin"
                        text: "Codex、Antigravity · 插件"
                        onTriggered: pane.choosePackage("agent-plugins")
                    }
                    Action {
                        objectName: "exportClaudePlugin"
                        text: "Claude Code、Qoder、千问办公 · 插件"
                        onTriggered: pane.choosePackage("claude")
                    }
                    Action {
                        objectName: "exportStandaloneSkill"
                        text: "WorkBuddy、DSH 等 · 通用技能"
                        onTriggered: pane.choosePackage("skill")
                    }
                }
            }
            ActionButton {
                objectName: "copyInstallPrompt"
                text: "复制安装指令"
                visible: pane.info.running
                onClicked: pane.agent.copyInstallPrompt()
            }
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
