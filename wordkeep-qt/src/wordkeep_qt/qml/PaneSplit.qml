import QtQuick
import QtQuick.Controls

SplitView {
    id: split

    required property var api
    required property string layoutName
    property real firstRatio: 0.43
    property int secondSize: 0
    readonly property bool horizontal: orientation === Qt.Horizontal
    readonly property real span: horizontal ? width : height
    readonly property real available: Math.max(1, span - 6)
    property bool ready: false
    property bool restored: false

    function applyRatio(ratio) {
        if (horizontal) {
            itemAt(0).SplitView.preferredWidth = Qt.binding(() => split.available * ratio);
        } else {
            itemAt(1).SplitView.preferredHeight = Qt.binding(() => ratio === null ? split.secondSize : split.available * (1 - ratio));
        }
    }

    function reset() {
        applyRatio(horizontal ? firstRatio : null);
    }

    function resizeFirst(pixels) {
        const first = itemAt(0);
        const second = itemAt(1);
        const minFirst = horizontal ? first.SplitView.minimumWidth : first.SplitView.minimumHeight;
        const minSecond = horizontal ? second.SplitView.minimumWidth : second.SplitView.minimumHeight;
        const scale = Math.min(1, available / (minFirst + minSecond));
        const ratio = Math.max(minFirst * scale, Math.min(available - minSecond * scale, pixels)) / available;
        saveRatio(ratio);
    }

    function saveRatio(ratio) {
        if (ratio > 0 && ratio < 1) {
            applyRatio(ratio);
            api.saveSplit(layoutName, ratio);
        }
    }

    function restore() {
        if (!ready || restored || span <= 6)
            return;
        restored = true;
        const saved = api.loadSplit(layoutName);
        if (saved.ratio > 0 && saved.ratio < 1) {
            applyRatio(saved.ratio);
        } else if (saved.legacy && restoreState(saved.legacy)) {
            const ratio = horizontal ? itemAt(0).SplitView.preferredWidth / available : 1 - itemAt(1).SplitView.preferredHeight / available;
            if (ratio > 0 && ratio < 1)
                saveRatio(ratio);
            else
                reset();
        } else {
            reset();
        }
    }

    Component.onCompleted: {
        ready = true;
        Qt.callLater(restore);
    }
    onSpanChanged: Qt.callLater(restore)
    onResizingChanged: {
        if (restored && !resizing) {
            const first = itemAt(0);
            saveRatio((horizontal ? first.width : first.height) / available);
        }
    }

    Connections {
        target: split.api
        function onResetSplits() {
            split.reset();
        }
    }

    handle: Item {
        id: grip
        implicitWidth: 6
        implicitHeight: 6
        activeFocusOnTab: true
        Accessible.role: Accessible.Separator
        Accessible.name: split.layoutName === "workspace" ? "左右栏分隔线" : split.layoutName === "cloud" ? "预览与配置分隔线" : "词频与原文分隔线"
        Rectangle {
            anchors.centerIn: parent
            width: split.horizontal ? 1 : parent.width
            height: split.horizontal ? parent.height : 1
            color: grip.activeFocus || grip.SplitHandle.hovered || grip.SplitHandle.pressed ? Theme.green : Theme.line
        }
        TapHandler {
            onDoubleTapped: {
                split.reset();
                split.api.saveSplit(split.layoutName, null);
            }
        }
        Keys.onPressed: event => {
            const before = split.horizontal ? Qt.Key_Left : Qt.Key_Up;
            const after = split.horizontal ? Qt.Key_Right : Qt.Key_Down;
            const first = split.itemAt(0);
            const size = split.horizontal ? first.width : first.height;
            const step = event.modifiers & Qt.ShiftModifier ? 50 : 10;
            if (event.key === Qt.Key_Home)
                split.resizeFirst(0);
            else if (event.key === Qt.Key_End)
                split.resizeFirst(split.available);
            else if (event.key === before || event.key === after)
                split.resizeFirst(size + (event.key === before ? -step : step));
            else
                return;
            event.accepted = true;
        }
    }
}
