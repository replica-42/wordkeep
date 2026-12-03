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

    function save() {
        if (span > 0)
            api.saveSplit(layoutName, saveState());
    }

    function reset() {
        if (horizontal)
            itemAt(0).SplitView.preferredWidth = Qt.binding(() => split.span * split.firstRatio);
        else
            itemAt(1).SplitView.preferredHeight = secondSize;
    }

    function resizeFirst(pixels) {
        const first = itemAt(0);
        const second = itemAt(1);
        if (horizontal) {
            first.SplitView.preferredWidth = Math.max(first.SplitView.minimumWidth, Math.min(width - second.SplitView.minimumWidth - 6, pixels));
        } else {
            second.SplitView.preferredHeight = Math.max(second.SplitView.minimumHeight, Math.min(height - first.SplitView.minimumHeight - 6, height - pixels - 6));
        }
    }

    Component.onCompleted: {
        const saved = api.loadSplit(layoutName);
        if (!saved || !restoreState(saved))
            Qt.callLater(reset);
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
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Home) {
                split.reset();
                event.accepted = true;
            } else {
                const before = split.horizontal ? Qt.Key_Left : Qt.Key_Up;
                const after = split.horizontal ? Qt.Key_Right : Qt.Key_Down;
                if (event.key === before || event.key === after) {
                    const first = split.itemAt(0);
                    const size = split.horizontal ? first.width : first.height;
                    split.resizeFirst(size + (event.key === before ? -16 : 16));
                    event.accepted = true;
                }
            }
        }
    }
}
