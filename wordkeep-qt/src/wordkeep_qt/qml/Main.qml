import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var controller
    readonly property var work: controller.state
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
                border.color: "#bb8078"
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
                        visible: !root.controller.reader.word
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        api: root.controller
                        choosePosts: () => postsFile.open()
                    }
                    Reader {
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        api: root.controller
                        visible: !!root.controller.reader.word
                    }
                }

                Item {
                    SplitView.minimumWidth: 360
                    SplitView.fillWidth: true

                    ColumnLayout {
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
                                id: saveProject
                                objectName: "saveProject"
                                visible: root.work.resultIndex === 0 && root.work.analyzed
                                enabled: root.work.canSaveProject && !root.controller.edits.state.pending.length
                                text: parent.width < 425 ? "保存…" : "保存作品…"
                                ToolTip.visible: hovered
                                ToolTip.text: "保存原文、分析结果、独立词表和排版"
                                onClicked: projectInfo.open()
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
                                onClicked: root.controller.openSettings(0, "")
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
                    Layout.fillWidth: true
                    text: root.work.status + (root.work.changes && !root.work.busy && root.work.status !== root.work.changes ? "　·　" + root.work.changes : "")
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.metaSize
                    color: Theme.muted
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
            session: root.controller.settings
            readingFamily: root.controller.readingFamily
            canAnalyze: root.work.canAnalyze && !root.controller.edits.state.pending.length
            onSaveAndAnalyze: root.controller.saveAndAnalyze()
        }
    }

    DropArea {
        anchors.fill: parent
        enabled: !root.work.settings && !root.work.busy && !shareCard.opened && !textMask.opened
        onEntered: drag => drag.accepted = drag.hasUrls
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
            color: "#f0f4f8f3"
            Label {
                anchors.centerIn: parent
                text: "松开以打开博文或作品"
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
        title: "导入博文或打开作品"
        nameFilters: ["博文和作品 (*.jsonl *.ndjson *.wordkeep)", "拾言作品 (*.wordkeep)", "所有文件 (*)"]
        onAccepted: root.controller.openPosts(selectedFile)
    }

    Dialog {
        id: projectInfo
        objectName: "projectInfo"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: 440
        padding: 20
        background: Rectangle { color: Theme.surface; radius: 6 }
        contentItem: ColumnLayout {
            spacing: 14
            Label {
                text: "保存独立作品"
                font.family: root.controller.readingFamily
                font.pixelSize: Theme.titleSize
                color: Theme.green
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                lineHeight: 1.4
                text: "作品包含全部 " + root.work.totalPosts + " 篇原文、当前时段的分析结果、词表副本和排版设置" + (root.controller.studio.cloud.exportable ? "，以及当前成图和字词位置。" : "。")
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                lineHeight: 1.4
                color: Theme.muted
                text: "打开 .wordkeep 文件后，改词只影响该作品。重新生成时使用本机字体。"
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: projectInfo.close() }
                ActionButton {
                    text: "选择保存位置…"
                    primary: true
                    onClicked: {
                        projectInfo.close();
                        projectFile.selectedFile = root.controller.projectDestination();
                        projectFile.open();
                    }
                }
            }
        }
    }

    FileDialog {
        id: projectFile
        title: "保存独立作品"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "wordkeep"
        nameFilters: ["拾言作品 (*.wordkeep)"]
        onAccepted: root.controller.saveProject(selectedFile)
    }
    Shortcut {
        sequences: [StandardKey.Save]
        enabled: !root.work.settings && !shareCard.opened && !textMask.opened && saveProject.visible && saveProject.enabled
        onActivated: projectInfo.open()
    }

    Shortcut {
        sequences: [StandardKey.Open]
        enabled: !root.work.settings && !root.work.busy && !shareCard.opened && !textMask.opened
        onActivated: postsFile.open()
    }
    Shortcut {
        sequence: "Ctrl+,"
        enabled: !root.work.busy && !shareCard.opened && !textMask.opened
        onActivated: {
            if (root.work.settings)
                root.controller.settings.navigate(-1);
            else
                root.controller.openSettings(0, "");
        }
    }
    Shortcut {
        sequence: "Ctrl+Return"
        enabled: root.work.canAnalyze && !root.work.settings && !shareCard.opened && !textMask.opened
        onActivated: root.controller.analyze()
    }
    Shortcut {
        sequence: "Ctrl+Shift+Return"
        enabled: !root.work.busy && !root.work.settings && !shareCard.opened && !textMask.opened && root.controller.studio.cloud.ready
        onActivated: root.controller.studio.generate()
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: !root.work.settings && !shareCard.opened && !textMask.opened && root.controller.studio.cloud.exportable
        onActivated: cloud.exportCloud()
    }
    Shortcut {
        sequences: [StandardKey.Close]
        onActivated: root.close()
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
        enabled: !shareCard.opened && !textMask.opened && (root.work.settings || root.work.cancellable || !!root.controller.reader.word)
        onActivated: {
            if (root.work.settings)
                root.controller.settings.navigate(-1);
            else if (root.work.cancellable)
                root.controller.cancel();
            else
                root.controller.closeReader();
        }
    }
}
