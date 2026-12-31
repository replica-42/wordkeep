import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    property string restingText: currentText
    property string searchText: ""
    property real roomAbove: 224
    property real roomBelow: 224
    readonly property int popupGap: 4
    readonly property real desiredPopupHeight: Math.min(224, popup.contentItem.implicitHeight + popup.topPadding + popup.bottomPadding)
    readonly property bool opensAbove: roomBelow < desiredPopupHeight && roomAbove > roomBelow

    implicitHeight: Theme.controlHeight
    displayText: popup.visible && searchText ? searchText : restingText
    leftPadding: 10
    font.pixelSize: Theme.textSize
    palette.text: Theme.ink
    palette.buttonText: Theme.ink
    palette.base: Theme.paper
    palette.highlight: Theme.selection
    palette.highlightedText: Theme.ink
    popup.height: Math.min(desiredPopupHeight, opensAbove ? roomAbove : roomBelow)
    popup.y: opensAbove ? -popup.height - popupGap : height + popupGap

    function measurePopupSpace() {
        const top = mapToItem(null, 0, 0).y;
        const bottom = mapToItem(null, 0, height).y;
        const scale = (bottom - top) / height;
        roomAbove = Math.max(0, (top - popup.topMargin) / scale - popupGap);
        roomBelow = Math.max(0, (control.Window.height - bottom - popup.bottomMargin) / scale - popupGap);
    }

    Connections {
        target: control.popup
        function onAboutToShow() {
            control.measurePopupSpace();
        }
        function onClosed() {
            control.searchText = "";
        }
    }

    Keys.onPressed: event => {
        if (!popup.visible || event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return;
        if (event.key === Qt.Key_Backspace) {
            searchText = searchText.slice(0, -1);
        } else if (event.text.length === 1 && event.text > " ") {
            searchText += event.text;
        } else {
            if (event.key !== Qt.Key_Shift)
                searchText = "";
            return;
        }
        event.accepted = true;
        const match = searchText ? find(searchText, Qt.MatchStartsWith) : -1;
        if (match < 0)
            return;
        const distance = match - highlightedIndex;
        for (let step = 0; step < Math.abs(distance); ++step) {
            if (distance > 0)
                incrementCurrentIndex();
            else
                decrementCurrentIndex();
        }
    }

    background: Rectangle {
        radius: Theme.controlRadius
        color: control.enabled ? Theme.paper : Theme.disabled
        border.color: control.activeFocus ? Theme.green : control.enabled ? Theme.fieldBorder : Theme.line
        border.width: control.visualFocus ? 2 : 1
    }
}
