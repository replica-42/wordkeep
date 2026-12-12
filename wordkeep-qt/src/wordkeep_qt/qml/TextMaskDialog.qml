import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var api
    readonly property var studio: api.studio
    readonly property var preview: studio.textMask
    readonly property bool busy: api.state.busy && api.state.job !== "text-mask"
    readonly property bool valid: !!textInput.text.trim() && !!fontInput.currentValue
        && widthInput.acceptableInput && heightInput.acceptableInput
        && (sizeInput.text === "" || sizeInput.acceptableInput)
    readonly property bool rendering: api.state.job === "text-mask"
    property bool adjustingSize: false
    property bool needsPreview: false
    modal: true
    focus: true
    padding: 16
    anchors.centerIn: parent
    width: parent ? Math.min(480, parent.width - 32) : 480
    height: parent ? Math.min(implicitHeight, parent.height - 32) : implicitHeight
    closePolicy: busy ? Popup.NoAutoClose : Popup.CloseOnEscape
    Overlay.modal: Rectangle {
        color: Theme.modalScrim
    }
    background: Rectangle {
        color: Theme.surface
        border.color: Theme.line
        radius: Theme.controlRadius
    }

    function showMask() {
        const saved = studio.textMaskDefaults();
        needsPreview = false;
        studio.clearTextMaskPreview();
        textInput.text = saved.text;
        widthInput.text = String(saved.width);
        heightInput.text = String(saved.height);
        sizeInput.text = saved.font_size ? String(saved.font_size) : "";
        boldInput.checked = saved.bold;
        italicInput.checked = saved.italic;
        const selected = fontInput.indexOfValue(saved.font_path);
        const fallback = fontInput.indexOfValue(studio.cloud.font);
        const index = selected >= 0 ? selected : fallback;
        fontInput.currentIndex = index >= 0 ? index : (fontInput.count > 0 ? 0 : -1);
        open();
        textInput.forceActiveFocus();
        textInput.selectAll();
    }
    function edited() {
        if (!opened || adjustingSize)
            return;
        if (preview.image || rendering)
            needsPreview = true;
        studio.clearTextMaskPreview();
        if (widthInput.acceptableInput && heightInput.acceptableInput
                && (sizeInput.text === "" || sizeInput.acceptableInput))
            studio.rememberTextMask(textInput.text, fontInput.currentValue || "",
                                    Number(widthInput.text), Number(heightInput.text),
                                    Number(sizeInput.text), boldInput.checked, italicInput.checked);
    }
    onClosed: studio.clearTextMaskPreview()

    Connections {
        target: dialog.studio
        function onTextMaskChanged() {
            if (dialog.preview.image && sizeInput.text !== "") {
                dialog.adjustingSize = true;
                sizeInput.text = String(dialog.preview.fontSize);
                dialog.adjustingSize = false;
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            text: "文字蒙版"
            font.family: dialog.api.readingFamily
            font.pixelSize: Theme.sectionSize
            font.bold: true
            color: Theme.green
        }
        FieldLabel {
            text: "文字"
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: 62
            TextArea {
                id: textInput
                objectName: "textMaskText"
                enabled: !dialog.busy
                Accessible.name: "文字"
                wrapMode: TextEdit.Wrap
                color: Theme.ink
                font.pixelSize: Theme.textSize
                onTextChanged: dialog.edited()
                background: Rectangle {
                    color: Theme.paper
                    border.color: textInput.activeFocus ? Theme.green : textInput.enabled ? Theme.border : Theme.line
                    radius: Theme.controlRadius
                }
            }
        }
        FieldLabel {
            text: "蒙版字体"
        }
        RowLayout {
            Layout.fillWidth: true
            enabled: !dialog.busy
            ComboField {
                id: fontInput
                objectName: "textMaskFont"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Accessible.name: "蒙版字体"
                model: dialog.studio.cloud.fonts
                textRole: "name"
                valueRole: "path"
                onCurrentValueChanged: dialog.edited()
            }
            ActionButton {
                id: boldInput
                objectName: "textMaskBold"
                text: "粗体"
                checkable: true
                primary: checked
                font.bold: true
                onCheckedChanged: dialog.edited()
            }
            ActionButton {
                id: italicInput
                objectName: "textMaskItalic"
                text: "斜体"
                checkable: true
                primary: checked
                font.italic: true
                onCheckedChanged: dialog.edited()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            enabled: !dialog.busy
            ColumnLayout {
                Layout.fillWidth: true
                FieldLabel { text: "宽度（px）" }
                InputField {
                    id: widthInput
                    objectName: "textMaskWidth"
                    Layout.fillWidth: true
                    Accessible.name: "宽度（px）"
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: IntValidator { bottom: 1; top: 65535 }
                    onTextChanged: dialog.edited()
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                FieldLabel { text: "高度（px）" }
                InputField {
                    id: heightInput
                    objectName: "textMaskHeight"
                    Layout.fillWidth: true
                    Accessible.name: "高度（px）"
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: IntValidator { bottom: 1; top: 65535 }
                    onTextChanged: dialog.edited()
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                FieldLabel { text: "字号（px）" }
                InputField {
                    id: sizeInput
                    objectName: "textMaskSize"
                    Layout.fillWidth: true
                    Accessible.name: "字号（px）"
                    placeholderText: "自动贴合"
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: IntValidator { bottom: 1; top: 65535 }
                    onTextChanged: dialog.edited()
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 208
            Layout.minimumHeight: 1
            color: Theme.hover
            border.color: Theme.line
            Image {
                objectName: "textMaskImage"
                anchors.fill: parent
                anchors.margins: 4
                fillMode: Image.PreserveAspectFit
                cache: false
                visible: !!dialog.preview.image
                source: dialog.preview.image
                Accessible.name: "文字蒙版形状"
            }
            Label {
                objectName: "textMaskHint"
                anchors.centerIn: parent
                visible: !dialog.preview.image && !dialog.preview.error
                text: dialog.rendering ? "正在预览字形…" : !textInput.text.trim() ? "请输入蒙版文字"
                      : !fontInput.currentValue ? "请选择蒙版字体" : !dialog.valid ? "请检查尺寸和字号"
                      : dialog.needsPreview ? "字形已更改，请重新预览" : "在此预览文字轮廓"
                color: Theme.muted
                font.pixelSize: Theme.metaSize
            }
        }
        Label {
            objectName: "textMaskFit"
            visible: !!dialog.preview.image
            text: sizeInput.text === "" ? "已贴合 · " + dialog.preview.fontSize + " px"
                                        : "字号 " + dialog.preview.fontSize + " px · 最大 " + dialog.preview.maxFontSize + " px"
            color: Theme.muted
            font.pixelSize: Theme.metaSize
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.preview.error
            text: dialog.preview.error
            wrapMode: Text.Wrap
            color: Theme.error
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            ActionButton {
                text: "取消"
                enabled: !dialog.busy
                onClicked: dialog.close()
            }
            ActionButton {
                objectName: "renderTextMask"
                text: "预览形状"
                primary: !dialog.preview.image
                enabled: dialog.valid && !dialog.api.state.busy
                onClicked: dialog.studio.previewTextMask(textInput.text, fontInput.currentValue,
                                                         Number(widthInput.text), Number(heightInput.text),
                                                         Number(sizeInput.text), boldInput.checked, italicInput.checked)
            }
            ActionButton {
                objectName: "applyTextMask"
                primary: !!dialog.preview.image
                text: "应用蒙版"
                enabled: dialog.valid && !dialog.rendering && !dialog.busy && !!dialog.preview.image
                onClicked: {
                    if (dialog.studio.applyTextMask())
                        dialog.close();
                }
            }
        }
    }
}
