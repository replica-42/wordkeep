pragma Singleton
import QtQuick

QtObject {
    readonly property color surface: "#f8f9f6"
    readonly property color paper: "#ffffff"
    readonly property color ink: "#232d29"
    readonly property color muted: "#606e65"
    readonly property color green: "#28573f"
    readonly property color darkGreen: "#1c432e"
    readonly property color line: "#d3ddd6"
    readonly property color border: "#9dad9f"
    readonly property color fieldBorder: "#7b9081"
    readonly property color hover: "#e8efeb"
    readonly property color selection: "#e0eee2"
    readonly property color notice: "#f0f2e8"
    readonly property color noticeInk: "#5f6342"
    readonly property color error: "#963d35"
    readonly property color errorSurface: "#f9ede9"
    readonly property color disabled: "#e9eeeb"
    readonly property color mat: "#e8ede7"
    readonly property color faint: "#e3e9e3"
    readonly property color warm: "#92522d"

    readonly property color errorBorder: "#bb8078"
    readonly property color modalScrim: "#60152b21"
    readonly property color dropOverlay: "#f0f4f8f3"
    readonly property color menuShadow: "#0c163827"
    readonly property color hourBar: "#7b9581"
    readonly property color hourEmpty: "#b7c7bd"
    readonly property color monthDisabled: "#a2b1a9"

    readonly property int toolbarHeight: 44
    readonly property int controlHeight: 32
    readonly property int controlRadius: 4
    readonly property int relatedGap: 4
    readonly property int contentGap: 16
    readonly property int groupGap: 24
    readonly property int metaSize: 12
    readonly property int textSize: 13
    readonly property int bodySize: 14
    readonly property int sectionSize: 16
    readonly property int readingSize: 16
    readonly property int readingLineHeight: 25
    readonly property int readingWidth: readingSize * 40
    readonly property int annualSectionSize: 23
    readonly property int titleSize: 20
}
