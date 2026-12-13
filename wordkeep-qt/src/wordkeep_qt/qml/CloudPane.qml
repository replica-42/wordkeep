import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

PaneSplit {
    id: pane
    readonly property var studio: api.studio
    readonly property var work: api.state
    readonly property var cloud: studio.cloud
    readonly property bool generating: work.job === "generate"
    readonly property bool prior: work.articles && !!cloud.previous && !cloud.image && !cloud.mask && !generating
    readonly property bool hasWords: work.hasTerms && !work.stale
    readonly property bool narrow: width <= 620
    readonly property string previewSource: generating ? "" : prior ? cloud.previous
        : cloud.image || cloud.maskPreview || (cloud.maskPreviewPending ? "" : cloud.maskImage)
    readonly property bool blankCanvas: !previewSource && !generating && !cloud.maskPreviewPending
        && (!work.analyzed || hasWords)
    readonly property int previewWidth: prior ? preview.sourceSize.width : cloud.image ? cloud.imageWidth : cloud.width
    readonly property int previewHeight: prior ? preview.sourceSize.height : cloud.image ? cloud.imageHeight : cloud.height
    signal createTextMask()
    layoutName: "cloud"
    orientation: Qt.Vertical
    secondSize: narrow && more.checked ? 290 : 240

    component PaletteStrip: Item {
        id: strip
        required property var colors
        Layout.preferredWidth: Math.min(64, parent.width * 0.36)
        Layout.preferredHeight: 12
        visible: colors.length > 0

        Row {
            anchors.fill: parent
            Repeater {
                model: strip.colors
                Rectangle {
                    required property string modelData
                    width: strip.width / strip.colors.length
                    height: strip.height
                    color: modelData
                }
            }
        }
        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.color: Theme.line
        }
    }

    function exportCloud() {
        if (cloud.exportable && !work.busy) {
            saveFile.selectedFile = api.pngDestination(false);
            saveFile.open();
        }
    }

    ColumnLayout {
        SplitView.minimumHeight: 150
        SplitView.fillHeight: true
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.toolbarHeight
            Label {
                objectName: "cloudPreviewTitle"
                Layout.minimumWidth: 0
                elide: Text.ElideRight
                text: {
                    if (pane.prior)
                        return "上次成图 · " + pane.cloud.sourceCount + " 篇";
                    if (pane.generating)
                        return "正在生成词云";
                    if (!pane.cloud.image) {
                        if (pane.cloud.maskPreview || pane.cloud.maskPreviewPending)
                            return "配色示例 · 内置样例词";
                        if (pane.previewSource)
                            return "蒙版预览";
                    }
                    return "词云预览";
                }
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.titleSize
                font.bold: true
                color: Theme.green
            }
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                horizontalAlignment: Text.AlignRight
                rightPadding: 6
                color: pane.cloud.stale && !pane.cloud.maskPreview ? Theme.warm : Theme.muted
                font.pixelSize: Theme.metaSize
                elide: Text.ElideRight
                text: {
                    if (pane.generating)
                        return "";
                    if (pane.work.job === "recolor")
                        return "保留布局换色中…";
                    if (pane.cloud.image)
                        return (pane.cloud.stale ? "预览待更新 · " : "") + pane.cloud.wordCount + " 个词 · " + pane.previewWidth + " × " + pane.previewHeight + " px";
                    return "";
                }
            }
            ActionButton {
                objectName: "viewPrevious"
                visible: !!pane.cloud.previous && !pane.prior && pane.work.job !== "recolor"
                text: pane.width < 500 ? "旧图" : "查看上次成图"
                Accessible.name: "查看上次成图"
                onClicked: previous.open()
            }
            ComboField {
                id: zoom
                visible: !!pane.previewSource
                objectName: "cloudZoom"
                Layout.preferredWidth: pane.width < 450 ? 98 : 120
                model: ["适应窗口", "100%", "50%"]
                readonly property var values: ["fit", "100", "50"]
                currentIndex: values.indexOf(pane.cloud.zoom)
                Accessible.name: "预览缩放"
                onActivated: {
                    pane.studio.setCloudZoom(values[currentIndex]);
                    stage.contentX = 0;
                    stage.contentY = 0;
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            color: pane.previewSource || pane.blankCanvas ? Theme.mat : Theme.paper
            border.color: Theme.line
            Rectangle {
                objectName: "emptyCanvas"
                anchors.centerIn: parent
                visible: pane.blankCanvas
                readonly property real fit: Math.min(stage.width / pane.cloud.width, stage.height / pane.cloud.height)
                width: pane.cloud.width * fit
                height: pane.cloud.height * fit
                color: Theme.paper
            }
            Flickable {
                id: stage
                anchors.fill: parent
                anchors.margins: pane.blankCanvas || zoom.currentIndex === 0 ? Math.max(8, Math.min(parent.height, parent.width) * 0.045) : 1
                visible: !!pane.previewSource
                clip: true
                contentWidth: Math.max(width, preview.width)
                contentHeight: Math.max(height, preview.height)
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                ScrollBar.horizontal: ScrollBar {}
                Rectangle {
                    x: preview.x + (preview.width - width) / 2
                    y: preview.y + (preview.height - height) / 2
                    width: preview.paintedWidth
                    height: preview.paintedHeight
                    color: Theme.paper
                }
                Image {
                    id: preview
                    x: Math.max(0, (stage.width - width) / 2)
                    y: Math.max(0, (stage.height - height) / 2)
                    objectName: "cloudPreview"
                    width: zoom.currentIndex === 0 ? stage.width : pane.previewWidth * (zoom.currentIndex === 1 ? 1 : 0.5)
                    height: zoom.currentIndex === 0 ? stage.height : pane.previewHeight * (zoom.currentIndex === 1 ? 1 : 0.5)
                    source: pane.previewSource
                    visible: !!pane.previewSource
                    cache: false
                    fillMode: Image.PreserveAspectFit
                    opacity: pane.prior || (pane.cloud.image && pane.cloud.stale) ? 0.7 : 1
                    Accessible.name: pane.prior ? "上次成图" : pane.cloud.image ? "根据词频生成的词云" : pane.cloud.maskPreview ? "蒙版填充示例" : "词云蒙版预览"
                }
            }
            Column {
                anchors.centerIn: parent
                visible: !pane.previewSource
                spacing: 8
                Label {
                    objectName: "cloudPreviewHint"
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !pane.generating && text.length > 0
                    text: {
                        if (pane.cloud.maskPreviewPending)
                            return "正在准备配色预览…";
                        if (!pane.work.analyzed)
                            return pane.work.filename ? "分析后可生成词云" : "";
                        if (pane.work.stale)
                            return "等待重新分析";
                        if (pane.hasWords)
                            return "尚未生成词云";
                        return pane.work.articles ? "尚无符合条件的词语" : "未提取到词语，请调整日期或词表";
                    }
                    color: Theme.muted
                    font.pixelSize: Theme.metaSize
                }
                ProgressBar {
                    objectName: "cloudGenerationProgress"
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.max(0, Math.min(180, stage.width - 32))
                    visible: pane.generating
                    indeterminate: true
                    palette.highlight: Theme.green
                    Accessible.name: "正在生成词云…"
                }
            }
        }
        Item {
            Layout.preferredHeight: 8
        }
    }

    ColumnLayout {
        SplitView.minimumHeight: 188
        SplitView.preferredHeight: 240
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 8
            Label {
                Layout.fillWidth: true
                text: "排版"
                font.family: pane.api.readingFamily
                font.pixelSize: Theme.titleSize
                font.bold: true
                color: Theme.green
            }
            Label {
                objectName: "targetSize"
                visible: !!pane.cloud.target
                text: pane.cloud.target
                font.pixelSize: Theme.metaSize
                color: Theme.muted
            }
            ActionButton {
                id: more
                objectName: "moreLayout"
                flat: true
                visible: pane.narrow
                checkable: true
                controlHeight: 26
                text: checked ? "收起排版" : "更多排版"
                icon.source: checked ? "../assets/arrow-up.svg" : "../assets/arrow-down.svg"
            }
        }

        ScrollView {
            id: fields
            objectName: "layoutFields"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            contentWidth: availableWidth
            contentHeight: fieldGrid.implicitHeight
            onContentHeightChanged: {
                if (pane.narrow)
                    contentItem.contentY = more.checked ? Math.max(0, contentHeight - availableHeight) : 0;
            }
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            GridLayout {
                id: fieldGrid
                width: parent.width
                columns: pane.narrow ? 2 : 3
                columnSpacing: columns === 3 ? 12 : 8
                rowSpacing: 8
                enabled: !pane.work.busy

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                    spacing: 4
                    FieldLabel {
                        text: "字体"
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        ComboField {
                            id: fontBox
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            model: pane.cloud.fonts
                            textRole: "name"
                            valueRole: "path"
                            currentIndex: indexOfValue(pane.cloud.font)
                            restingText: currentIndex < 0 ? "选择系统字体" : currentText
                            Accessible.name: "字体"
                            onActivated: pane.studio.setCloud("font", currentValue)
                        }
                        ActionButton {
                            square: true
                            icon.source: "../assets/folder-open.svg"
                            Accessible.name: "选择字体文件…"
                            ToolTip.visible: hovered
                            ToolTip.text: Accessible.name
                            onClicked: fontFile.open()
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                    spacing: 4
                    FieldLabel {
                        text: "配色"
                    }
                    ComboField {
                        id: paletteBox
                        objectName: "cloudPalette"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        model: Object.keys(pane.cloud.colormaps)
                        currentIndex: model.indexOf(pane.cloud.colormap)
                        Accessible.name: "配色"
                        onActivated: index => pane.studio.setCloud("colormap", model[index])
                        contentItem: RowLayout {
                            Label {
                                Layout.fillWidth: true
                                text: paletteBox.displayText
                                font: paletteBox.font
                                color: Theme.ink
                                elide: Text.ElideRight
                            }
                            PaletteStrip {
                                objectName: "selectedCloudPalette"
                                colors: paletteBox.popup.visible && paletteBox.searchText
                                        ? [] : (pane.cloud.colormaps[paletteBox.currentText] || [])
                            }
                        }
                        delegate: ItemDelegate {
                            id: option
                            required property int index
                            required property string modelData
                            width: paletteBox.width
                            leftPadding: paletteBox.leftPadding
                            rightPadding: paletteBox.leftPadding
                            text: modelData
                            highlighted: paletteBox.highlightedIndex === index
                            contentItem: RowLayout {
                                Label {
                                    Layout.fillWidth: true
                                    text: option.text
                                    font: paletteBox.font
                                    color: Theme.ink
                                    elide: Text.ElideRight
                                }
                                PaletteStrip {
                                    colors: pane.cloud.colormaps[option.modelData] || []
                                }
                            }
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                    spacing: 4
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        FieldLabel { text: "蒙版" }
                        Label {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            visible: !!pane.cloud.mask
                            text: pane.cloud.mask
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.muted
                            font.pixelSize: Theme.metaSize
                            ToolTip.visible: maskStatusHover.hovered
                            ToolTip.text: pane.cloud.mask
                            HoverHandler { id: maskStatusHover }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        ActionButton {
                            objectName: "chooseMaskImage"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: pane.width < 460 ? "图片…" : "选择图片…"
                            ToolTip.visible: hovered
                            ToolTip.text: "白色和透明区域留空"
                            onClicked: maskFile.open()
                        }
                        ActionButton {
                            objectName: "createTextMask"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: pane.width < 460 ? "文字…" : pane.cloud.textMaskApplied ? "编辑文字…" : "输入文字…"
                            onClicked: pane.createTextMask()
                        }
                        ActionButton {
                            visible: !!pane.cloud.mask
                            square: true
                            icon.source: "../assets/close.svg"
                            Accessible.name: "移除蒙版"
                            onClicked: pane.studio.removeMask()
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                    spacing: 4
                    FieldLabel { text: pane.cloud.mask ? "画布 · 由蒙版确定" : "画布" }
                    Label {
                        visible: !!pane.cloud.mask
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.controlHeight
                        verticalAlignment: Text.AlignVCenter
                        color: Theme.muted
                        text: pane.cloud.width + " × " + pane.cloud.height + " px"
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        visible: !pane.cloud.mask
                        enabled: visible
                        NumberField {
                            objectName: "canvasWidth"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 38
                            value: pane.cloud.width
                            Accessible.name: "画布宽度"
                            onValueModified: pane.studio.setCloud("width", Math.round(value))
                        }
                        Label {
                            text: "×"
                            color: Theme.muted
                        }
                        NumberField {
                            objectName: "canvasHeight"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 38
                            value: pane.cloud.height
                            Accessible.name: "画布高度"
                            onValueModified: pane.studio.setCloud("height", Math.round(value))
                        }
                        Label {
                            text: "px"
                            color: Theme.muted
                            font.pixelSize: Theme.metaSize
                        }
                    }
                }
                ColumnLayout {
                    visible: !pane.narrow || more.checked
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    spacing: 4
                    FieldLabel {
                        text: "最多词数"
                    }
                    NumberField {
                        objectName: "wordLimit"
                        Layout.fillWidth: true
                        to: 10000
                        value: pane.cloud.words
                        Accessible.name: "最多词数"
                        onValueModified: pane.studio.setCloud("words", Math.round(value))
                    }
                }
                ColumnLayout {
                    visible: !pane.narrow || more.checked
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    spacing: 4
                    FieldLabel {
                        text: "导出倍率"
                    }
                    NumberField {
                        objectName: "exportScale"
                        Layout.fillWidth: true
                        to: 8
                        decimals: 2
                        stepSize: 0.5
                        value: pane.cloud.scale
                        Accessible.name: "导出倍率"
                        onValueModified: pane.studio.setCloud("scale", value)
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.bottomMargin: 8
            spacing: 8
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: pane.cloud.hint
                elide: Text.ElideRight
                font.pixelSize: Theme.metaSize
                color: Theme.muted
            }
            ActionButton {
                objectName: "generateCloud"
                primary: !pane.cloud.exportable
                enabled: !pane.work.busy && pane.cloud.ready
                text: pane.generating ? "正在生成…" : pane.cloud.exportable ? "换个布局"
                    : pane.hasWords && pane.cloud.mask ? (pane.width > 510 ? "用我的 " + pane.work.numTerms + " 个词生成" : "用我的词生成")
                    : pane.cloud.hasOutput ? "重新生成" : "生成词云"
                onClicked: pane.studio.generate()
            }
            ActionButton {
                objectName: "exportCloud"
                primary: pane.cloud.exportable
                enabled: !pane.work.busy && pane.cloud.exportable
                text: "导出 PNG…"
                onClicked: pane.exportCloud()
            }
            ActionButton {
                objectName: "exportGlyphZip"
                visible: pane.cloud.hasMaskGlyphs
                enabled: !pane.work.busy && pane.cloud.exportable
                text: pane.width < 420 ? "按字 ZIP…" : "按字导出 ZIP…"
                onClicked: {
                    zipFile.selectedFile = pane.studio.glyphZipDestination();
                    zipFile.open();
                }
            }
        }
    }

    Dialog {
        id: previous
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(1050, parent.width - 48)
        height: Math.min(800, parent.height - 48)
        modal: true
        focus: true
        padding: 16
        background: Rectangle { color: Theme.surface; radius: 6 }
        contentItem: ColumnLayout {
            RowLayout {
                Label {
                    Layout.fillWidth: true
                    text: pane.work.articles ? "上次成图 · " + pane.cloud.sourceCount + " 篇" : "上次成图 · 仅供对照"
                    font.family: pane.api.readingFamily
                    font.pixelSize: Theme.titleSize
                    color: Theme.green
                }
                ActionButton { text: "关闭"; onClicked: previous.close() }
            }
            Image {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                Layout.minimumWidth: 0
                fillMode: Image.PreserveAspectFit
                cache: false
                source: previous.visible ? pane.cloud.previous : ""
            }
        }
    }
    FileDialog {
        id: fontFile
        objectName: "fontFile"
        title: "选择字体"
        nameFilters: ["字体 (*.ttf *.otf *.ttc)"]
        onAccepted: pane.studio.chooseFont(selectedFile)
    }
    FileDialog {
        id: maskFile
        objectName: "maskFile"
        title: "选择蒙版"
        nameFilters: ["图片 (*.png *.jpg *.jpeg *.bmp *.webp)"]
        onAccepted: pane.studio.chooseMask(selectedFile)
    }
    FileDialog {
        id: saveFile
        objectName: "cloudSaveFile"
        title: "导出词云"
        fileMode: FileDialog.SaveFile
        nameFilters: ["PNG 图片 (*.png)"]
        defaultSuffix: "png"
        onAccepted: pane.api.exportPng(selectedFile, false)
    }
    FileDialog {
        id: zipFile
        objectName: "glyphZipSaveFile"
        title: "按字导出 ZIP"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ZIP 压缩包 (*.zip)"]
        defaultSuffix: "zip"
        onAccepted: pane.studio.exportGlyphZip(selectedFile)
    }
}
