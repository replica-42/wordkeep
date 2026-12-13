import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var controller
    readonly property var work: controller.state
    readonly property var articles: controller.articles
    readonly property var articleState: articles.state
    readonly property bool sheet: articleState.importing || articleState.editing
    readonly property bool modalOpen: shareCard.opened || textMask.opened || wordPrompt.visible
        || articlePrompt.visible || sheet || settingsPane.licenseOpen || promptPreview.visible
    property bool appendFiles: false

    function chooseFiles(append, folder) {
        appendFiles = append;
        if (folder)
            folderPicker.open();
        else
            postsFile.open();
    }
    readonly property bool macDesktop: controller.macDesktop
    visible: true
    title: controller.windowTitle
    minimumWidth: 900
    minimumHeight: 660
    width: 1440
    height: 1000
    color: Theme.surface
    font.pixelSize: Theme.textSize
    palette.window: Theme.surface
    palette.base: Theme.paper
    palette.text: Theme.ink
    palette.windowText: Theme.ink
    palette.highlight: Theme.selection
    palette.highlightedText: Theme.ink

    Component.onCompleted: {
        const geometry = controller.loadGeometry();
        width = Math.max(minimumWidth, geometry.width);
        height = Math.max(minimumHeight, geometry.height);
    }
    onClosing: event => {
        event.accepted = controller.requestClose();
        if (event.accepted)
            controller.saveGeometry(width, height);
    }

    Connections {
        target: root.controller
        function onCloseReady() {
            root.close();
        }
    }

    StackLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        currentIndex: root.work.settings ? 1 : 0

        ColumnLayout {
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: Math.max(40, errorRow.implicitHeight + 8)
                visible: root.work.error !== ""
                color: Theme.errorSurface
                border.color: Theme.errorBorder
                RowLayout {
                    id: errorRow
                    anchors.fill: parent
                    anchors.margins: 4
                    TextEdit {
                        Layout.fillWidth: true
                        Layout.leftMargin: 4
                        color: Theme.error
                        text: root.work.error
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        selectByMouse: true
                        Accessible.name: "错误提示"
                    }
                    ActionButton {
                        square: true
                        icon.source: "../assets/close.svg"
                        Accessible.name: "关闭错误提示"
                        onClicked: root.controller.dismissError()
                    }
                }
            }

            PaneSplit {
                id: workspace
                objectName: "workspaceSplit"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                api: root.controller
                layoutName: "workspace"

                Item {
                    SplitView.minimumWidth: 300
                    SplitView.preferredWidth: workspace.width * 0.43
                    DetailsPane {
                        visible: !root.controller.reader.word && !root.sheet
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        api: root.controller
                        chooseFiles: root.chooseFiles
                        onEditArticle: update => editor.begin(update)
                        onPreviewPrompt: promptPreview.showPrompt()
                    }
                    Reader {
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        api: root.controller
                        visible: !!root.controller.reader.word && !root.sheet
                    }
                    ArticleImport {
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        visible: root.articleState.importing
                        api: root.controller
                    }
                    ArticleEditor {
                        id: editor
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        visible: root.articleState.editing
                        api: root.controller
                        onPreviewPrompt: promptPreview.showPrompt()
                    }
                }

                Item {
                    SplitView.minimumWidth: 360
                    SplitView.fillWidth: true

                    ColumnLayout {
                        enabled: !root.sheet
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        spacing: 0
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 43
                            Tabs {
                                currentIndex: root.work.resultIndex
                                onCurrentIndexChanged: {
                                    if (currentIndex !== root.work.resultIndex && currentIndex >= 0)
                                        root.controller.setResultTab(currentIndex);
                                }
                                TabLabel {
                                    text: "词云"
                                }
                                TabLabel {
                                    objectName: "annualTab"
                                    text: "年度回顾"
                                    visible: root.controller.annual.hasPosts
                                    enabled: visible
                                }
                            }
                            Item {
                                Layout.fillWidth: true
                            }
                            ComboField {
                                objectName: "reviewYear"
                                Layout.preferredWidth: parent.width < 425 ? 88 : 104
                                visible: root.work.resultIndex === 1 && count > 1
                                enabled: !root.work.busy
                                Accessible.name: "回顾年份"
                                model: root.work.years
                                currentIndex: model.indexOf(root.work.reviewYear)
                                restingText: currentText ? currentText + " 年" : ""
                                onActivated: index => root.controller.setReviewYear(model[index])
                            }
                            ActionButton {
                                objectName: "openShareCard"
                                visible: root.work.resultIndex === 1 && root.controller.annual.hasPosts
                                enabled: !root.work.busy
                                text: parent.width < 425 ? "分享…" : "分享卡…"
                                primary: true
                                onClicked: shareCard.showCard()
                            }
                            ActionButton {
                                objectName: "openSettings"
                                square: parent.width < 425
                                Accessible.name: "设置"
                                icon.source: "../assets/settings.svg"
                                text: "设置"
                                enabled: !root.work.busy
                                onClicked: root.controller.openSettings(0)
                            }
                        }
                        Divider {
                            Layout.fillWidth: true
                        }
                        StackLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            currentIndex: root.work.resultIndex
                            CloudPane {
                                id: cloud
                                api: root.controller
                                onCreateTextMask: textMask.showMask()
                            }
                            AnnualPane {
                                id: annual
                                api: root.controller
                                windowWidth: root.width
                            }
                        }
                    }
                }
            }

            Divider {
                Layout.fillWidth: true
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 43
                spacing: 8
                ProgressBar {
                    objectName: "workProgress"
                    Layout.preferredWidth: 80
                    visible: root.work.busy && (root.work.job !== "generate" || root.work.resultIndex !== 0)
                    indeterminate: root.work.analysisProgress < 0
                    value: Math.max(0, root.work.analysisProgress)
                    Accessible.name: root.work.status
                }
                Label {
                    objectName: "workStatus"
                    Layout.fillWidth: true
                    text: root.work.status
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.metaSize
                    color: root.work.statusKind === "stale" ? Theme.warm : Theme.muted
                    elide: Text.ElideRight
                }
                ActionButton {
                    objectName: "cancelJob"
                    visible: root.work.cancellable
                    text: "取消"
                    onClicked: root.controller.cancel()
                }
            }
        }

        SettingsPane {
            id: settingsPane
            session: root.controller.settings
            readingFamily: root.controller.readingFamily
            canAnalyze: root.work.canAnalyze && !root.controller.edits.state.pending.length
            onSaveAndAnalyze: root.controller.saveAndAnalyze()
        }
    }

    ImportPromptDialog {
        id: promptPreview
        api: root.controller
    }

    WordPrompt {
        id: wordPrompt
        objectName: "wordPrompt"
        readonly property bool staged: !!root.work.editsPrompt.title
        prompt: staged ? root.work.editsPrompt : root.controller.settings.state.prompt
        readingFamily: root.controller.readingFamily
        onChoice: action => {
            if (staged)
                root.controller.resolveWordEdits(action);
            else
                root.controller.settings.resolvePrompt(action);
        }
    }

    WordPrompt {
        id: articlePrompt
        objectName: "articlePrompt"
        prompt: root.articleState.prompt
        readingFamily: root.controller.readingFamily
        onChoice: action => root.articles.resolve(action === "save")
    }

    DropArea {
        id: fileDrop
        anchors.fill: parent
        enabled: !root.work.settings && !root.work.busy && !root.modalOpen
        property string actionText: ""
        onEntered: drag => {
            drag.accepted = drag.hasUrls;
            const dated = drag.urls.length === 1 && /\.(jsonl|ndjson)$/i.test(drag.urls[0].toString());
            actionText = dated ? "松开以导入带日期的记录" : root.work.articles ? "松开以追加文章" : "松开以导入文章";
        }
        onDropped: drop => {
            if (root.controller.dropPosts(drop.urls))
                drop.acceptProposedAction();
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: 8
            visible: parent.containsDrag
            border.color: Theme.green
            border.width: 2
            radius: 8
            color: Theme.dropOverlay
            Label {
                anchors.centerIn: parent
                text: fileDrop.actionText
                font.family: root.controller.readingFamily
                font.pixelSize: 30
                color: Theme.green
            }
        }
    }

    ShareCard {
        id: shareCard
        objectName: "shareCard"
        parent: Overlay.overlay
        api: root.controller
    }

    TextMaskDialog {
        id: textMask
        objectName: "textMaskDialog"
        parent: Overlay.overlay
        api: root.controller
    }

    FileDialog {
        id: postsFile
        objectName: "postsFile"
        title: root.appendFiles ? "追加文章" : "打开文件"
        fileMode: FileDialog.OpenFiles
        nameFilters: root.appendFiles ? ["文章 (*.txt *.md *.doc *.docx *.zip)"] :
            ["支持的文件 (*.jsonl *.ndjson *.txt *.md *.doc *.docx *.zip)", "带日期的记录 (*.jsonl *.ndjson)", "文章 (*.txt *.md *.doc *.docx *.zip)", "所有文件 (*)"]
        onAccepted: root.controller.openFiles(selectedFiles, root.appendFiles)
    }
    FolderDialog {
        id: folderPicker
        objectName: "articleFolder"
        title: root.appendFiles ? "追加文件夹中的文章" : "打开文章文件夹"
        onAccepted: root.controller.openFiles([selectedFolder], root.appendFiles)
    }

    Shortcut {
        sequences: [StandardKey.Open]
        enabled: !root.work.settings && !root.work.busy && !root.modalOpen
        onActivated: root.chooseFiles(false, false)
    }
    Shortcut {
        sequence: "Ctrl+,"
        enabled: !root.work.busy && !root.modalOpen
        onActivated: {
            if (root.work.settings)
                root.controller.settings.navigate(-1);
            else
                root.controller.openSettings(0);
        }
    }
    Shortcut {
        sequence: "Ctrl+Return"
        enabled: root.work.canAnalyze && !root.work.settings && !root.modalOpen
        onActivated: root.controller.analyze()
    }
    Shortcut {
        sequence: "Ctrl+Shift+Return"
        enabled: !root.work.busy && !root.work.settings && !root.modalOpen && root.controller.studio.cloud.ready
        onActivated: root.controller.studio.generate()
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: !root.work.settings && !root.modalOpen && root.controller.studio.cloud.exportable
        onActivated: cloud.exportCloud()
    }
    Shortcut {
        sequences: [StandardKey.Close]
        onActivated: promptPreview.visible ? promptPreview.close() : root.close()
    }
    Shortcut {
        sequences: [StandardKey.Quit]
        enabled: root.macDesktop
        onActivated: Qt.quit()
    }
    Shortcut {
        sequence: "Ctrl+M"
        enabled: root.macDesktop
        onActivated: root.showMinimized()
    }
    Shortcut {
        sequence: "Ctrl+Meta+F"
        enabled: root.macDesktop
        onActivated: {
            if (root.visibility === Window.FullScreen)
                root.showNormal();
            else
                root.showFullScreen();
        }
    }
    Shortcut {
        sequence: "Escape"
        enabled: !wordPrompt.visible && !articlePrompt.visible && !promptPreview.visible
            && (root.sheet || (!root.modalOpen && (root.work.settings || root.work.cancellable || !!root.controller.reader.word || root.articleState.reading)))
        onActivated: {
            if (root.work.settings)
                root.controller.settings.navigate(-1);
            else if (root.work.cancellable)
                root.controller.cancel();
            else if (root.sheet)
                root.articles.cancel();
            else if (root.articleState.reading)
                root.articles.back();
            else
                root.controller.closeReader();
        }
    }
}
