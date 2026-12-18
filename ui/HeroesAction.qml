import QtQuick
import QtQuick.Controls.Basic

Btn {
    implicitWidth: 30
    implicitHeight: 32
    padding: 0
    leftPadding: 0
    rightPadding: 0
    tone: "quiet"
    display: AbstractButton.IconOnly
    icon.color: hovered && glyph === "close" ? T.danger : hovered ? T.accent : T.sub
    ToolTip.text: text
    ToolTip.visible: hovered || visualFocus
    ToolTip.delay: 400
}
