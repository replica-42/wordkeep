import QtQuick
import QtQuick.Controls

Item {
    id: clock
    required property var api
    readonly property var chart: api.calendarData
    readonly property string selection: api.state.selectionKey
    readonly property bool hasPeak: typeof chart.peak === "number"
    readonly property int selected: selection.startsWith("hour:") ? Number(selection.slice(5)) : -1
    property int hovering: -1
    property int focusHour: -1
    readonly property int currentHour: hovering >= 0 ? hovering : focusHour >= 0 ? focusHour : selected >= 0 ? selected : hasPeak ? chart.peak : 0
    readonly property real diameter: Math.min(width, height)

    implicitWidth: 325
    implicitHeight: width
    visible: hasPeak
    Accessible.name: "24 小时记录分布"

    function timeWindow(hour) {
        return String(hour).padStart(2, "0") + ":00–" + String(hour + 1).padStart(2, "0") + ":00";
    }

    Repeater {
        model: [0.78, 0.54]
        delegate: Rectangle {
            required property real modelData
            anchors.centerIn: clock
            width: clock.diameter * modelData
            height: width
            radius: width / 2
            color: "transparent"
            border.color: Theme.line
        }
    }
    Repeater {
        model: [
            {
                x: 0.5,
                y: 0.05,
                text: "00"
            },
            {
                x: 0.95,
                y: 0.5,
                text: "06"
            },
            {
                x: 0.5,
                y: 0.95,
                text: "12"
            },
            {
                x: 0.05,
                y: 0.5,
                text: "18"
            }
        ]
        delegate: Label {
            required property var modelData
            x: clock.width * modelData.x - width / 2
            y: clock.height * modelData.y - height / 2
            text: modelData.text
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
    }
    Repeater {
        model: clock.chart.hours
        delegate: Item {
            id: hour
            required property int index
            required property int modelData
            anchors.centerIn: clock
            width: clock.diameter * 0.08
            height: clock.diameter
            rotation: index * 15
            AbstractButton {
                id: target
                y: clock.diameter * 0.1
                width: parent.width
                height: clock.diameter * 0.17
                enabled: hour.modelData > 0
                hoverEnabled: true
                Accessible.name: clock.timeWindow(hour.index) + " · " + hour.modelData + " 条记录"
                ToolTip.text: Accessible.name
                ToolTip.visible: hovered
                onHoveredChanged: {
                    if (hovered)
                        clock.hovering = hour.index;
                    else if (clock.hovering === hour.index)
                        clock.hovering = -1;
                }
                onActiveFocusChanged: {
                    if (activeFocus)
                        clock.focusHour = hour.index;
                    else if (clock.focusHour === hour.index)
                        clock.focusHour = -1;
                }
                onClicked: clock.api.selectPeriod("hour", String(hour.index))
                background: Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    width: clock.diameter * 0.025
                    height: clock.diameter * (0.016 + 0.10 * hour.modelData / Math.max(1, clock.chart.hours[clock.chart.peak] ?? 1))
                    radius: 3
                    color: target.hovered || target.visualFocus || clock.currentHour === hour.index ? Theme.green : hour.modelData ? Theme.hourBar : Theme.hourEmpty
                }
                Keys.onReturnPressed: clock.api.selectPeriod("hour", String(hour.index))
            }
        }
    }
    Column {
        anchors.centerIn: parent
        spacing: 4
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            text: clock.timeWindow(clock.currentHour)
            font.family: clock.api.readingFamily
            // 在两侧柱条之间给最宽的时间范围留出空隙。
            font.pixelSize: Math.round(clock.diameter * 0.07)
            color: Theme.green
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            text: (clock.chart.hours[clock.currentHour] ?? 0) + " 条"
            font.pixelSize: Theme.textSize
            color: Theme.muted
        }
    }
}
