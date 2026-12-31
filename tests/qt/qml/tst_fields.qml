import QtQuick
import QtTest
import "../../../src/wordkeep/qt/qml" as WK

Column {
    id: root
    width: 320
    spacing: 8
    WK.InputField { id: entry; width: 260 }
    WK.ComboField { id: choice; width: 260; model: ["全部内容", "无日期"] }
    WK.DateField { id: date; width: 260; fieldName: "开始日期"; initialDate: "2026-01-01" }
    WK.NumberField { id: number; width: 260 }

    TestCase {
        name: "FieldContrast"
        when: windowShown

        // WCAG 2.2 的 sRGB 相对亮度与对比度，按实际颜色比较，判定前不取整。
        function linear(c) {
            return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)
        }
        function luminance(color) {
            return 0.2126 * linear(color.r) + 0.7152 * linear(color.g) + 0.0722 * linear(color.b)
        }
        function contrast(a, b) {
            const x = luminance(a)
            const y = luminance(b)
            return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
        }
        function test_controlBoundary() {
            root.forceActiveFocus()
            for (const field of [entry, choice, date, number]) {
                const bg = field.background
                const edge = field === number ? bg.children[0].color : bg.border.color
                compare(edge, WK.Theme.fieldBorder)
                verify(contrast(edge, bg.color) >= 3)
                verify(contrast(edge, WK.Theme.surface) >= 3)
            }
            entry.forceActiveFocus()
            compare(entry.background.border.color, WK.Theme.green)
            entry.enabled = false
            compare(entry.background.border.color, WK.Theme.line)
            entry.enabled = true
        }
        function test_readingAndActionColors() {
            for (const color of [WK.Theme.ink, WK.Theme.muted, WK.Theme.green]) {
                verify(contrast(color, WK.Theme.surface) >= 4.5)
                verify(contrast(color, WK.Theme.paper) >= 4.5)
            }
            verify(contrast(WK.Theme.paper, WK.Theme.darkGreen) >= 4.5)
            verify(contrast(WK.Theme.paper, WK.Theme.warm) >= 3)
        }
    }
}
