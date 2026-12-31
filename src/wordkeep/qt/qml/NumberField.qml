import QtQuick
import QtQuick.Controls

DoubleSpinBox {
    id: control
    implicitWidth: 88
    implicitHeight: Theme.controlHeight
    decimals: 0
    editable: true
    from: 1
    to: 65535
    padding: 0
    leftPadding: 7
    rightPadding: 23
    font.pixelSize: Theme.textSize

    contentItem: TextInput {
        text: control.displayText
        font: control.font
        color: Theme.ink
        selectionColor: Theme.selection
        selectedTextColor: Theme.ink
        verticalAlignment: TextInput.AlignVCenter
        selectByMouse: true
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: control.inputMethodHints
        clip: true
    }

    background: Rectangle {
        radius: Theme.controlRadius
        color: control.enabled ? Theme.paper : Theme.disabled
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 2
            color: control.activeFocus ? Theme.green : control.enabled ? Theme.fieldBorder : Theme.line
        }
    }

    up.indicator: Rectangle {
        x: control.width - width - 1
        width: 20
        height: control.height / 2
        color: control.up.hovered ? Theme.selection : "transparent"
        Image {
            anchors.centerIn: parent
            source: "../assets/arrow-up.svg"
            width: 12
            height: 12
            opacity: control.value < control.to ? 1 : 0.35
        }
    }

    down.indicator: Rectangle {
        x: control.width - width - 1
        y: control.height / 2
        width: 20
        height: control.height / 2
        color: control.down.hovered ? Theme.selection : "transparent"
        Image {
            anchors.centerIn: parent
            source: "../assets/arrow-down.svg"
            width: 12
            height: 12
            opacity: control.value > control.from ? 1 : 0.35
        }
    }
}
