import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: root
    implicitHeight: 40
    leftPadding: 12
    rightPadding: 12
    color: T.text
    font.family: T.font
    font.pixelSize: T.control
    placeholderTextColor: T.sub
    selectionColor: T.accent
    selectedTextColor: T.accentInk
    selectByMouse: true
    background: Rectangle {
        radius: 10
        color: T.surface
        border.color: root.activeFocus ? T.accent : root.hovered ? T.muted : T.line
    }
}
