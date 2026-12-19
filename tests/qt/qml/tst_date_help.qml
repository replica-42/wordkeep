import QtQuick
import QtTest
import "../../../src/wordkeep/qt/qml" as WK

Item {
    id: root
    width: 900
    height: 660

    WK.DateHelpDialog {
        id: dialog
        readingFamily: workbench.readingFamily
    }
    SignalSpy { id: closed; target: dialog; signalName: "closed" }

    TestCase {
        name: "DateHelp"
        when: windowShown

        function cleanup() {
            testHost.captureFailure()
            dialog.close()
        }

        function test_dismiss_data() {
            return [{ tag: "button", escape: false }, { tag: "escape", escape: true }]
        }

        function test_dismiss(row) {
            closed.clear()
            dialog.open()
            tryCompare(dialog, "opened", true)
            verify(waitForPolish(root.Window.window))
            const button = findChild(dialog, "closeDateHelp")
            tryCompare(button, "activeFocus", true)
            verify(findChild(dialog, "articleDateExplanation").text.includes("无日期"))
            if (row.escape)
                keyClick(Qt.Key_Escape)
            else
                mouseClick(button)
            tryCompare(closed, "count", 1)
            verify(!dialog.visible)
        }
    }
}
