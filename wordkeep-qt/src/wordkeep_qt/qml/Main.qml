import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var controller
    readonly property var work: controller.state
    readonly property bool macDesktop: controller.macDesktop
    property int zoomLevel: 0
    readonly property real zoomFactor: Math.max(0.25, Math.min(5, Math.pow(1.2, zoomLevel)))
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
        x: 12 * root.zoomFactor
        width: root.width / root.zoomFactor - 24
        height: root.height / root.zoomFactor
        scale: root.zoomFactor
        transformOrigin: Item.TopLeft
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
                        anchors.fill: parent
                        anchors.rightMargin: 8
                        api: root.controller
                        choosePosts: () => postsFile.open()
                        openSettings: (section, word) => root.controller.openSettings(section, word)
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
                                }
                            }
                            Item {
                                Layout.fillWidth: true
                            }
                            ComboField {
                                objectName: "reviewYear"
                                Layout.preferredWidth: 104
                                visible: root.work.resultIndex === 1 && count > 1
                                enabled: !root.work.busy
                                Accessible.name: "回顾年份"
                                model: root.work.years
                                currentIndex: model.indexOf(root.work.reviewYear)
                                restingText: currentText ? currentText + " 年" : ""
                                onActivated: index => root.controller.setReviewYear(model[index])
                            }
                            ActionButton {
                                objectName: "openSettings"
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
                                windowWidth: root.width / root.zoomFactor
                                openShare: () => shareCard.showCard()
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
                    text: root.work.status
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
        }
    }

    ShareCard {
        id: shareCard
        objectName: "shareCard"
        parent: Overlay.overlay
        api: root.controller
        scale: root.zoomFactor
    }

    TextMaskDialog {
        id: textMask
        objectName: "textMaskDialog"
        parent: Overlay.overlay
        api: root.controller
        scale: root.zoomFactor
    }

    FileDialog {
        id: postsFile
        objectName: "postsFile"
        title: "导入博文"
        nameFilters: ["博文文件 (*.jsonl *.ndjson)", "所有文件 (*)"]
        onAccepted: root.controller.openPosts(selectedFile)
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
        enabled: !root.work.busy && !root.work.settings && !shareCard.opened && !textMask.opened && root.controller.cloud.ready
        onActivated: root.controller.generate()
    }
    Shortcut {
        sequence: "Ctrl+Shift+S"
        enabled: !root.work.settings && !shareCard.opened && !textMask.opened && root.controller.cloud.exportable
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
        sequences: ["Ctrl+=", "Ctrl++"]
        enabled: root.macDesktop
        onActivated: root.zoomLevel = Math.min(9, root.zoomLevel + 1)
    }
    Shortcut {
        sequence: "Ctrl+-"
        enabled: root.macDesktop
        onActivated: root.zoomLevel = Math.max(-8, root.zoomLevel - 1)
    }
    Shortcut {
        sequence: "Ctrl+0"
        enabled: root.macDesktop
        onActivated: root.zoomLevel = 0
    }
    Shortcut {
        sequence: "Escape"
        enabled: !shareCard.opened && (root.work.settings || root.work.cancellable || (root.work.resultIndex === 1 && root.controller.annual.word !== ""))
        onActivated: {
            if (root.work.settings)
                root.controller.settings.navigate(-1);
            else if (root.work.cancellable)
                root.controller.cancel();
            else
                annual.closeExcerpt();
        }
    }
}
