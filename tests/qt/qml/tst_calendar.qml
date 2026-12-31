import QtQuick
import QtQuick.Controls
import QtTest
import "../../../src/wordkeep/qt/qml" as WK

Item {
    id: root
    width: 900
    height: 300

    QtObject {
        id: source
        property var state: ({selectionKey: ""})
        // 2024 年从周一开始。保留一个空日用于检验方向键和悬停。
        readonly property var calendarData: ({
            weeks: 53, months: [],
            days: Array.from({length: 15}, (_, i) => ({
                day: "2024-01-" + String(i + 1).padStart(2, "0"),
                column: Math.floor(i / 7), row: i % 7, month: 1,
                count: i === 1 ? 0 : 2, color: i === 1 ? "#e7eeeb" : "#386348",
                label: "1 月 " + (i + 1) + " 日 · " + (i === 1 ? 0 : 2) + " 条记录"
            }))
        })
        signal selectPeriod(string kind, string day)
    }
    WK.YearCalendar {
        id: calendar
        api: source
        width: 470
        y: 60
    }
    SignalSpy { id: picked; target: source; signalName: "selectPeriod" }

    TestCase {
        name: "YearCalendar"
        when: windowShown

        function day(n) {
            return findChild(calendar, "reviewDay-2024-01-" + String(n).padStart(2, "0"))
        }
        function cleanup() {
            testHost.captureFailure()
            source.state = {selectionKey: ""}
            root.forceActiveFocus()
            mouseMove(root, 1, 1)
            picked.clear()
        }
        function test_sharedEdges_data() {
            return [{tag: "compact", width: 470}, {tag: "wide", width: 780}]
        }
        function test_sharedEdges(row) {
            calendar.width = row.width
            verify(waitForPolish(root.Window.window))
            const first = day(1)
            const next = day(8)
            compare(first.parent.x + first.width, next.parent.x)
            compare(first.parent.y + first.height, day(2).parent.y)
            // 分别点在原来间隙的两侧，必须各命中一次。
            mouseClick(first, first.width - 1, 3)
            mouseClick(next, 0, 3)
            compare(picked.count, 2)
            compare(Array.from(picked.signalArguments[0]), ["day", "2024-01-01"])
            compare(Array.from(picked.signalArguments[1]), ["day", "2024-01-08"])
            mouseClick(next, 3, next.height - 1)
            mouseClick(day(9), 3, 0)
            compare(picked.count, 4)
            compare(Array.from(picked.signalArguments[2]), ["day", "2024-01-08"])
            compare(Array.from(picked.signalArguments[3]), ["day", "2024-01-09"])
        }
        function test_hoverAndSelection() {
            const first = day(1)
            const empty = day(2)
            mouseMove(first, 3, 3)
            tryCompare(first.parent, "highlighted", true)
            tryVerify(() => first.parent.ToolTip.visible)
            compare(first.parent.ToolTip.text, "1 月 1 日 · 2 条记录")
            mouseMove(empty, 3, 3)
            tryCompare(empty.parent, "highlighted", true)
            tryVerify(() => empty.parent.ToolTip.visible)
            compare(empty.parent.ToolTip.text, "1 月 2 日 · 0 条记录")
            mouseClick(empty)
            compare(picked.count, 0)
            source.state = {selectionKey: "2024-01-01"}
            verify(first.parent.selected)
            compare(first.background.border.color, WK.Theme.green)
            compare(first.background.color, WK.Theme.paper)
            compare(first.background.children[0].color, "#386348")
            source.state = {selectionKey: "1"}
            verify(day(8).parent.selected)
        }
        function test_keyboard() {
            source.state = {selectionKey: "1"}
            day(1).forceActiveFocus(Qt.TabFocusReason)
            keyClick(Qt.Key_Down)
            tryCompare(day(3), "activeFocus", true)
            compare(day(1).background.border.color, WK.Theme.green)
            compare(day(3).background.border.color, WK.Theme.warm)
            keyClick(Qt.Key_Right)
            tryCompare(day(10), "activeFocus", true)
            compare(day(3).background.border.color, WK.Theme.green)
            compare(day(10).background.border.color, WK.Theme.warm)
            keyClick(Qt.Key_Return)
            compare(picked.count, 1)
            compare(Array.from(picked.signalArguments[0]), ["day", "2024-01-10"])
        }
    }
}
