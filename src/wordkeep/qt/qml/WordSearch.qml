import QtQuick

InputField {
    id: field
    signal searchRequested(string query)

    leftPadding: 30
    rightPadding: text.length ? 34 : 8
    placeholderText: "搜索词语"
    Accessible.name: placeholderText
    onTextEdited: searchRequested(text)

    Image {
        x: 8
        anchors.verticalCenter: parent.verticalCenter
        source: "../assets/search.svg"
        width: 16
        height: 16
    }
    ActionButton {
        objectName: field.objectName + "Clear"
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        visible: field.text.length > 0
        flat: true
        square: true
        icon.source: "../assets/close.svg"
        Accessible.name: "清除搜索"
        onClicked: {
            field.clear();
            field.searchRequested("");
            field.forceActiveFocus();
        }
    }
}
