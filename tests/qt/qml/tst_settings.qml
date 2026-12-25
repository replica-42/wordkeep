import QtQuick
import QtQuick.Controls
import QtTest
import "../../../src/wordkeep/qt/qml" as WK

Item {
    id: root
    width: 1440
    height: 1000

    WK.SettingsPane {
        id: settings
        x: 12
        width: root.Window.window ? root.Window.window.width - 24 : root.width - 24
        height: root.Window.window ? root.Window.window.height : root.height
        session: workbench.settings
        agent: workbench.agent
        readingFamily: workbench.readingFamily
    }
    WK.WordPrompt {
        id: prompt
        objectName: "wordPrompt"
        prompt: workbench.settings.state.prompt
        readingFamily: workbench.readingFamily
        onChoice: action => workbench.settings.resolvePrompt(action)
    }
    SignalSpy { id: clicks; signalName: "clicked" }
    SignalSpy { id: choices; target: prompt; signalName: "choice" }

    TestCase {
        name: "Settings"
        when: windowShown

        function initTestCase() {
            workbench.openSettings(0)
        }

        function init() {
            root.Window.window.width = 1440
            root.Window.window.height = 1000
            choices.clear()
            testHost.resetSettings()
            compare(settings.settings.section, 0)
            verify(waitForPolish(root.Window.window))
        }

        function cleanup() {
            testHost.captureFailure()
            clicks.target = null
        }

        function test_minimumHelp() {
            const button = findChild(settings, "minimumHelp")
            const tip = findChild(settings, "minimumTooltip")
            mouseMove(root, 0, 0)
            tryCompare(tip, "visible", false)
            mouseMove(button)
            tryCompare(tip, "visible", true)
            verify(tip.text.includes("两篇里各出现一次"))
            verify(tip.text.includes("个人词典") && tip.text.includes("停用词"))
        }

        function test_agentGroups() {
            mouseClick(findChild(settings, "settingsSection4"))
            tryCompare(settings.settings, "section", 4)
            verify(waitForPolish(root.Window.window))
            const status = findChild(settings, "agentStatus")
            const title = findChild(settings, "agentPluginsTitle")
            const hint = findChild(settings, "agentPluginsDescription")
            compare(title.y - status.y - status.height, 24, "分组之间留白")
            compare(hint.y - title.y - title.height, 4, "同组标题紧邻说明")
        }

        function test_leaveWithChanges() {
            const minimum = findChild(settings, "minimumOccurrences")
            mouseClick(minimum)
            keyClick(Qt.Key_Up)
            verify(settings.settings.dirty)
            const about = findChild(settings, "settingsSection5")
            mouseClick(about)
            tryCompare(prompt, "opened", true)
            verify(waitForPolish(root.Window.window))
            mouseClick(findChild(prompt, "wordPromptCancel"))
            compare(choices.count, 1)
            compare(choices.signalArguments[0][0], "cancel")
            tryCompare(prompt, "visible", false)
            verify(settings.settings.dirty)
            mouseClick(about)
            tryCompare(prompt, "opened", true)
            verify(waitForPolish(root.Window.window))
            mouseClick(findChild(prompt, "wordPromptOther"))
            compare(choices.count, 2)
            compare(choices.signalArguments[1][0], "discard")
            tryCompare(settings, "showingAbout", true)
            verify(!findChild(settings, "saveSettings").visible)
        }

        function aboutSizes() {
            return [{ tag: "compact", width: 900, height: 660 },
                    { tag: "compact-wide-text", width: 900, height: 660, versionWidth: 545 },
                    { tag: "wide", width: 1440, height: 1000 }]
        }

        function openAbout(row) {
            mouseClick(findChild(settings, "settingsSection5"))
            tryCompare(settings, "showingAbout", true)
            root.Window.window.width = row.width
            root.Window.window.height = row.height
            tryCompare(settings, "width", row.width - 24)
            tryCompare(settings, "height", row.height)
            verify(waitForPolish(root.Window.window))
            const version = findChild(settings, "aboutVersion")
            if (row.versionWidth) {
                // 在本机复现 Windows 离屏环境的版本行宽度，保留真实版本和平台文案。
                const extra = Math.max(0, row.versionWidth - version.implicitWidth)
                version.font.letterSpacing += extra / version.text.length
                verify(waitForPolish(root.Window.window))
            }
            return version
        }

        function test_feedbackLayout_data() {
            return aboutSizes()
        }

        function test_feedbackLayout(row) {
            openAbout(row)
            const email = findChild(settings, "support-email")
            const address = findChild(settings, "feedbackAddress")
            const copy = findChild(settings, "copyFeedbackEmail")
            verify(email.visible && email.enabled && copy.visible && copy.enabled)
            verify(address.visible && address.width >= address.contentWidth, "邮箱地址完整显示")
            verify(email.mapToItem(copy, email.width, 0).x <= 0, "反馈和复制的点击区域分开")
            const edge = copy.mapToItem(settings, copy.width, copy.height)
            verify(edge.x <= settings.width && edge.y <= settings.height, "复制按钮完整可见")
        }

        function test_openLicenses_data() {
            return aboutSizes()
        }

        function test_openLicenses(row) {
            const version = openAbout(row)
            const button = findChild(settings, "openLicenses")
            verify(button && button.visible && button.enabled, "开源许可入口")
            const right = button.mapToItem(settings, button.width, 0).x
            verify(right <= settings.width, "许可按钮右边界 " + right + " 超出设置区域 " + settings.width)
            if (row.versionWidth)
                verify(version.lineCount > 1 && !version.truncated, "较宽的版本信息应完整换行")
            clicks.target = button
            verify(clicks.valid)
            clicks.clear()
            mouseClick(button)
            compare(clicks.count, 1, "许可按钮收到鼠标点击")
            tryCompare(settings, "licenseOpen", true)
            const text = findChild(settings, "licenseText")
            tryCompare(text, "visible", true)
            verify(waitForPolish(root.Window.window))
            verify(text.text.includes("MIT License"))
            compare(text.text, workbench.settings.licenseText("拾言 Wordkeep · MIT"))
            mouseClick(findChild(settings, "closeLicenses"))
            tryCompare(settings, "licenseOpen", false)
            verify(!text.visible)
            mouseClick(button)
            compare(clicks.count, 2, "关闭后可再次打开许可")
            tryCompare(text, "visible", true)
            keyClick(Qt.Key_Escape)
            tryCompare(settings, "licenseOpen", false)
        }

        function test_selectLicenseAndEscape() {
            workbench.settings.navigate(5)
            verify(waitForPolish(root.Window.window))
            mouseClick(findChild(settings, "openLicenses"))
            tryCompare(settings, "licenseOpen", true)
            verify(waitForPolish(root.Window.window))
            const text = findChild(settings, "licenseText")
            const choice = findChild(settings, "licenseChoice")
            mouseClick(choice)
            tryCompare(choice.popup, "opened", true)
            keyClick(Qt.Key_Down)
            keyClick(Qt.Key_Down)
            keyClick(Qt.Key_Return)
            tryCompare(choice.popup, "visible", false)
            compare(choice.currentText, "Qt for Python")
            verify(text.text.includes("PySide6"))
            keyClick(Qt.Key_Down)
            verify(text.text.includes("GNU LESSER GENERAL PUBLIC LICENSE"))
            const font = choice.find("思源宋体 CN · SIL OFL 1.1")
            verify(font >= 0)
            choice.currentIndex = font
            verify(text.text.includes("SIL OPEN FONT LICENSE Version 1.1"))
            keyClick(Qt.Key_Escape)
            tryCompare(settings, "licenseOpen", false)
            verify(workbench.state.settings)
        }
    }
}
