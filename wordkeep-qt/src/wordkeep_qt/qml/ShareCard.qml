import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Dialog {
    id: card
    required property var api
    readonly property var share: api.share
    modal: true
    focus: true
    padding: 16
    anchors.centerIn: parent
    width: parent ? Math.min(450, parent.width - 32) : 450
    height: parent ? Math.min(implicitHeight, parent.height - 32) : implicitHeight
    closePolicy: Popup.CloseOnEscape
    Overlay.modal: Rectangle {
        color: "#60152b21"
    }
    background: Rectangle {
        color: Theme.surface
        border.color: Theme.line
        radius: 4
    }

    function showCard() {
        include.checked = false;
        api.openShare();
        open();
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: "分享卡"
                font.family: card.api.readingFamily
                font.pixelSize: Theme.sectionSize
                font.bold: true
                color: Theme.green
            }
            ActionButton {
                text: "关闭"
                onClicked: card.close()
            }
        }
        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 4
            Layout.bottomMargin: 4
            Layout.preferredWidth: Math.min(parent.width, 302)
            Layout.preferredHeight: Math.min(452, (Layout.preferredWidth - 2) * 1.5 + 2)
            Layout.fillHeight: true
            color: "#f2e2c6"
            border.color: "#d6c5a8"
            Image {
                objectName: "sharePreview"
                anchors.fill: parent
                anchors.margins: 1
                source: card.share.image
                cache: false
                fillMode: Image.PreserveAspectFit
                Accessible.name: "微博这一年分享卡预览"
            }
        }
        Label {
            Layout.fillWidth: true
            visible: card.share.error !== ""
            text: card.share.error
            wrapMode: Text.Wrap
            color: Theme.error
        }
        CheckBox {
            id: include
            objectName: "includeShareTerm"
            visible: card.share.term !== ""
            text: "加入「" + card.share.term + "」"
            onToggled: card.api.renderShare(checked)
        }
        ActionButton {
            Layout.alignment: Qt.AlignRight
            primary: true
            enabled: !!card.share.image
            text: "保存 PNG"
            onClicked: {
                save.selectedFile = card.api.pngDestination(true);
                save.open();
            }
        }
    }
    FileDialog {
        id: save
        objectName: "shareSaveFile"
        title: "导出年度回顾"
        fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]
        defaultSuffix: "png"
        onAccepted: {
            if (card.api.exportPng(selectedFile, true))
                card.close();
        }
    }
}
