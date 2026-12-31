import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Control {
    id: field
    property string dateText: ""
    required property string initialDate
    property bool hasDraft: false
    required property string fieldName
    signal editing(string value)
    signal edited(string value)
    implicitHeight: Theme.controlHeight
    implicitWidth: 125

    background: Rectangle {
        radius: Theme.controlRadius
        color: field.enabled ? Theme.paper : Theme.disabled
        border.color: entry.activeFocus ? Theme.green : field.enabled ? Theme.fieldBorder : Theme.line
    }

    contentItem: RowLayout {
        spacing: 0
        TextField {
            id: entry
            objectName: "dateEntry"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            text: field.dateText
            placeholderText: "年 / 月 / 日"
            placeholderTextColor: Theme.muted
            color: Theme.ink
            font.pixelSize: Theme.textSize
            leftPadding: 7
            rightPadding: 0
            background: Item {}
            Accessible.name: field.fieldName
            onTextEdited: field.editing(text)
            onEditingFinished: if (field.hasDraft) field.edited(text)
        }
        ActionButton {
            flat: true
            square: true
            icon.source: "../assets/calendar.svg"
            Accessible.name: "选择" + field.fieldName
            onClicked: {
                const parts = (field.dateText || field.initialDate).split("-");
                const target = parts.length === 3 ? new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2])) : new Date();
                calendarGrid.year = isNaN(target.getTime()) ? new Date().getFullYear() : target.getFullYear();
                calendarGrid.month = isNaN(target.getTime()) ? new Date().getMonth() : target.getMonth();
                popup.open();
            }
        }
    }

    Popup {
        id: popup
        y: field.height
        width: 250
        modal: true
        focus: true
        padding: 8
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            color: Theme.paper
            radius: 5
            border.color: Theme.line
        }
        contentItem: ColumnLayout {
            RowLayout {
                Layout.fillWidth: true
                ActionButton {
                    text: "‹"
                    Accessible.name: "上个月"
                    onClicked: calendarGrid.shift(-1)
                }
                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: calendarGrid.year + " 年 " + (calendarGrid.month + 1) + " 月"
                }
                ActionButton {
                    text: "›"
                    Accessible.name: "下个月"
                    onClicked: calendarGrid.shift(1)
                }
            }
            DayOfWeekRow {
                Layout.fillWidth: true
                locale: calendarGrid.locale
            }
            MonthGrid {
                id: calendarGrid
                Layout.fillWidth: true
                Layout.preferredHeight: 182
                locale: Qt.locale("zh_CN")
                function shift(step) {
                    const target = new Date(year, month + step, 1);
                    year = target.getFullYear();
                    month = target.getMonth();
                }
                onClicked: day => {
                    field.edited(Qt.formatDate(day, "yyyy-MM-dd"));
                    popup.close();
                }
            }
        }
    }
}
