import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: help
    required property bool compact
    required property string readingFamily
    readonly property real expansionHeight: formats.checked ? details.height + spacing : 0
    signal previewPrompt()
    spacing: 4

    Label {
        Layout.fillWidth: true
        text: "也可拖入文档、文件夹或 ZIP 压缩包。"
        wrapMode: Text.Wrap
        color: Theme.muted
        font.pixelSize: Theme.textSize
    }
    ActionButton {
        id: formats
        objectName: "toggleImportFormats"
        text: "支持哪些文件？"
        flat: true
        checkable: true
        controlHeight: 28
        leftPadding: 2
        LayoutMirroring.enabled: true
        icon.source: checked ? "../assets/arrow-up.svg" : "../assets/arrow-down.svg"
        icon.width: 14
        icon.height: 14
        Accessible.expanded: checked
    }
    Frame {
        id: details
        Layout.fillWidth: true
        visible: formats.checked
        padding: 10
        background: Rectangle {
            color: Theme.hover
            radius: Theme.controlRadius
        }
        Label {
            objectName: "importFormats"
            width: parent.width
            wrapMode: Text.Wrap
            font.pixelSize: Theme.metaSize
            color: Theme.ink
            lineHeight: 1.15
            text: "<b>文章</b>　Word（DOC、DOCX）、TXT、Markdown（MD）。文件名可用 2026-04-03 开头，MD 也可在文档头写 date。"
                + "<br><b>记录</b>　JSONL 或 NDJSON。每行一条，正文必填，日期可选。"
        }
    }
    Divider {
        Layout.fillWidth: true
        Layout.topMargin: help.compact ? 8 : 14
        Layout.bottomMargin: help.compact ? 8 : 14
    }
    Label {
        Layout.fillWidth: true
        text: "想按月查看或做年度回顾？"
        color: Theme.green
        font.family: help.readingFamily
        font.pixelSize: Math.min(Theme.titleSize, Math.floor(width / 13))
        font.bold: true
        wrapMode: Text.Wrap
    }
    Label {
        Layout.fillWidth: true
        Layout.topMargin: 2
        text: "年度回顾只统计带日期的原文。\n聊天记录和日记可以请 AI 帮忙整理。"
        color: Theme.muted
        font.pixelSize: Theme.bodySize
        wrapMode: Text.Wrap
        lineHeight: 1.35
    }
    ActionButton {
        objectName: "previewImportPrompt"
        Layout.topMargin: 6
        text: "预览 AI 整理指令…"
        controlHeight: 36
        leftPadding: 14
        onClicked: help.previewPrompt()
    }
}
