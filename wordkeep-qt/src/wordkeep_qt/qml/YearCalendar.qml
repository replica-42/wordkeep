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
    readonly property real step: (contentWidth - dayLeft + gap) / chart.weeks
    property int focusDay: -1
    readonly property int firstActive: chart.days.findIndex(day => day.count > 0)
    onChartChanged: focusDay = -1

    implicitHeight: Math.ceil(dayTop + 7 * step - gap) + (contentWidth > width ? 12 : 4)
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
        focusDay = index;
        const day = days.itemAt(index);
        day.forceActiveFocus();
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
            height: grid.step - grid.gap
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
        delegate: AbstractButton {
            id: cell
            required property int index
            required property var modelData
            x: grid.dayLeft + modelData.column * grid.step
            y: grid.dayTop + modelData.row * grid.step
            width: grid.step - grid.gap
            height: width
            enabled: modelData.count > 0
            activeFocusOnTab: index === (grid.focusDay >= 0 ? grid.focusDay : grid.firstActive)
            hoverEnabled: true
            Accessible.name: modelData.label
            ToolTip.visible: hovered
            ToolTip.text: modelData.label
            background: Rectangle {
                radius: 2
                color: cell.modelData.color
                border.color: cell.hovered || cell.visualFocus || grid.work.selectionKey === cell.modelData.day || grid.work.selectionKey === String(cell.modelData.month) ? Theme.green : "transparent"
            }
            onClicked: {
                grid.focusDay = index;
                grid.api.selectPeriod("day", modelData.day);
            }
            Keys.onPressed: event => {
                const delta = event.key === Qt.Key_Left ? -7 : event.key === Qt.Key_Right ? 7 : event.key === Qt.Key_Up ? -1 : event.key === Qt.Key_Down ? 1 : 0;
                if (delta) {
                    grid.moveDay(index, delta);
                    event.accepted = true;
                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                    grid.api.selectPeriod("day", modelData.day);
                    event.accepted = true;
                }
            }
        }
    }
}
