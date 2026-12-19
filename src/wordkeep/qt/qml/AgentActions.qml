import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

RowLayout {
    id: actions
    required property var agent
    property string prefix: ""
    spacing: 8

    function choosePackage(kind) {
        packageFile.kind = kind;
        packageFile.selectedFile = agent.packageDestination(kind);
        packageFile.open();
    }

    FileDialog {
        id: packageFile
        objectName: actions.prefix + "agentPackageFile"
        property string kind
        title: "导出插件或技能"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ZIP 压缩包 (*.zip)"]
        defaultSuffix: "zip"
        onAccepted: actions.agent.exportPackage(kind, selectedFile)
    }

    ActionButton {
        id: exportButton
        objectName: actions.prefix + "exportAgentPackage"
        text: "导出安装包"
        icon.source: "../assets/arrow-down.svg"
        LayoutMirroring.enabled: true
        onClicked: packageMenu.open()
        ActionMenu {
            id: packageMenu
            width: 318
            y: exportButton.height + 4
            Action {
                objectName: actions.prefix + "exportPortablePlugin"
                text: "Codex、Antigravity · 插件"
                onTriggered: actions.choosePackage("agent-plugins")
            }
            Action {
                objectName: actions.prefix + "exportClaudePlugin"
                text: "Claude Code、Qoder、千问办公 · 插件"
                onTriggered: actions.choosePackage("claude")
            }
            Action {
                objectName: actions.prefix + "exportStandaloneSkill"
                text: "WorkBuddy、DSH 等 · 通用技能"
                onTriggered: actions.choosePackage("skill")
            }
        }
    }
    ActionButton {
        objectName: actions.prefix + "copyInstallPrompt"
        text: "复制安装指令"
        onClicked: actions.agent.copyInstallPrompt()
    }
}
