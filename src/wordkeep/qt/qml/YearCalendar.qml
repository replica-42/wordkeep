import QtQuick
import QtQuick.Controls

Flickable {
    id: grid
    required property var api
    readonly property var chart: api.calendarData
    readonly property var work: api.state
    readonly property real dayLeft: 22
    readonly property real dayTop: 35
    readonly property real gap: 3
    readonly property real step: (contentWidth - dayLeft) / Math.max(1, chart.weeks)
    property int focusDay: -1
    readonly property int firstActive: chart.days.findIndex(day => day.count > 0)
    onChartChanged: focusDay = -1

    implicitHeight: Math.ceil(dayTop + 7 * step) + (contentWidth > width ? 12 : 4)
    contentWidth: Math.max(470, width)
    contentHeight: height
    flickableDirection: Flickable.HorizontalFlick
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    Accessible.name: "全年记录日历"
    ScrollBar.horizontal: ScrollBar {}

    function moveDay(current, delta) {
        let index = current + delta;
        while (index >= 0 && index < chart.days.length && chart.days[index].count === 0)
            index += delta;
        if (index < 0 || index >= chart.days.length)
            return;
        const day = days.itemAt(index);
        // 先移交焦点，再让旧日期退出 Tab 顺序。
        day.button.forceActiveFocus(Qt.TabFocusReason);
        focusDay = index;
        if (day.x < contentX)
            contentX = day.x;
        else if (day.x + day.width > contentX + width)
            contentX = day.x + day.width - width;
    }

    Repeater {
        model: [
            {
                row: 0,
                label: "一"
            },
            {
                row: 2,
                label: "三"
            },
            {
                row: 4,
                label: "五"
            },
            {
                row: 6,
                label: "日"
            }
        ]
        delegate: Label {
            required property var modelData
            x: 0
            y: grid.dayTop + modelData.row * grid.step
            width: 16
            height: grid.step
            text: modelData.label
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            color: Theme.muted
            font.pixelSize: 9
        }
    }
    Repeater {
        model: grid.chart.months
        delegate: ActionButton {
            id: month
            required property var modelData
            objectName: "reviewMonth-" + modelData.month
            x: grid.dayLeft + modelData.column * grid.step
            y: 4
            width: Math.min(4 * grid.step - grid.gap, grid.contentWidth - x)
            height: 26
            enabled: modelData.count > 0
            flat: true
            text: modelData.month + " 月"
            Accessible.name: text + " · " + modelData.count + " 条记录"
            readonly property bool selected: grid.work.selectionKey === String(modelData.month)
            contentItem: Label {
                text: month.text
                leftPadding: 2
                color: month.selected ? Theme.green : month.enabled ? Theme.muted : Theme.monthDisabled
                font.bold: month.selected
                font.pixelSize: 11
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                radius: Theme.controlRadius
                color: month.selected || month.hovered ? Theme.selection : "transparent"
                border.color: month.visualFocus ? Theme.green : "transparent"
            }
            onClicked: grid.api.selectPeriod("month", String(modelData.month))
        }
    }
    Repeater {
        id: days
        model: grid.chart.days
        delegate: Item {
            id: dayBox
            required property int index
            required property var modelData
            readonly property alias button: cell
            readonly property bool selectedDay: grid.work.selectionKey === modelData.day
            readonly property bool selected: selectedDay || grid.work.selectionKey === String(modelData.month)
            readonly property bool pointed: hover.hovered || cell.visualFocus
            readonly property bool highlighted: selected || pointed
            // 相邻日期共用取整后的边界，间隙只留在色块之间。
            x: grid.dayLeft + Math.round(modelData.column * grid.step)
            y: grid.dayTop + Math.round(modelData.row * grid.step)
            width: Math.round((modelData.column + 1) * grid.step) - Math.round(modelData.column * grid.step)
            height: Math.round((modelData.row + 1) * grid.step) - Math.round(modelData.row * grid.step)
            // 无记录的日期仍可查看计数，按钮禁用时不参与筛选和键盘导航。
            HoverHandler { id: hover }
            ToolTip.visible: pointed
            ToolTip.text: modelData.label
            AbstractButton {
                id: cell
                objectName: "reviewDay-" + dayBox.modelData.day
                anchors.fill: parent
                enabled: dayBox.modelData.count > 0
                activeFocusOnTab: dayBox.index === (grid.focusDay >= 0 ? grid.focusDay : grid.firstActive)
                Accessible.name: dayBox.modelData.label
                Accessible.selected: dayBox.selected
                background: Rectangle {
                    radius: 3
                    color: dayBox.highlighted ? Theme.paper : "transparent"
                    border.width: dayBox.highlighted ? 1 : 0
                    // 选中整月后，仍可辨认鼠标或方向键当前指向哪一天。
                    border.color: dayBox.pointed && !dayBox.selectedDay ? Theme.warm : Theme.green
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width - (dayBox.highlighted ? 4 : grid.gap)
                        height: parent.height - (dayBox.highlighted ? 4 : grid.gap)
                        radius: dayBox.highlighted ? 1 : 2
                        color: dayBox.modelData.color
                    }
                }
                onClicked: {
                    grid.focusDay = dayBox.index;
                    grid.api.selectPeriod("day", dayBox.modelData.day);
                }
                Keys.onPressed: event => {
                    const delta = event.key === Qt.Key_Left ? -7 : event.key === Qt.Key_Right ? 7 : event.key === Qt.Key_Up ? -1 : event.key === Qt.Key_Down ? 1 : 0;
                    if (delta) {
                        grid.moveDay(dayBox.index, delta);
                        event.accepted = true;
                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                        cell.click();
                        event.accepted = true;
                    }
                }
            }
        }
    }
}
