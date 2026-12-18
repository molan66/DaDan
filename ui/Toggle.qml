import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    implicitWidth: 44
    implicitHeight: 34
    padding: 0
    opacity: enabled ? 1 : .45
    indicator: Rectangle {
        x: 1
        y: (control.height - height) / 2
        width: 42
        height: 23
        radius: 12
        color: control.checked ? T.accent : control.hovered ? T.hover : T.line
        border.color: control.visualFocus ? T.blue : 'transparent'
        border.width: 2
        Rectangle {
            width: 17; height: 17; radius: 9
            x: 3 + control.visualPosition * 19
            y: 3
            color: control.checked ? T.accentInk : T.dark ? T.sub : 'white'
            Behavior on x { enabled: T.motion && !control.down; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        }
    }
    HoverHandler { enabled: control.enabled; cursorShape: Qt.PointingHandCursor }
}
