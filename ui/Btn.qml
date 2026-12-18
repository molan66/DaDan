import QtQuick
import QtQuick.Controls.Basic

Button {
    id: btn
    property string tone: 'normal'
    property string glyph: ''
    readonly property bool primary: tone === 'primary'
    readonly property color ink: primary ? T.accentInk : tone === 'danger' ? T.danger : T.text
    implicitHeight: 38
    leftPadding: 15
    rightPadding: 15
    spacing: 8
    font.family: T.font
    font.pixelSize: T.control
    font.weight: primary ? Font.DemiBold : Font.Medium
    palette.buttonText: ink
    icon.color: ink
    icon.width: 17
    icon.height: 17
    icon.source: glyph ? 'art/' + glyph + '.svg' : ''
    opacity: enabled ? 1 : .48
    hoverEnabled: true
    background: Rectangle {
        radius: 10
        color: btn.primary ? (btn.down ? Qt.darker(T.accent, 1.12) : btn.hovered ? Qt.lighter(T.accent, 1.09) : T.accent)
            : btn.tone === 'danger' ? T.tint(T.danger, btn.down ? .24 : btn.hovered ? .19 : .10)
            : btn.down ? T.line : btn.hovered ? T.hover : btn.tone === 'quiet' ? 'transparent' : T.surface
        border.width: btn.visualFocus ? 2 : 1
        border.color: btn.visualFocus ? T.blue : btn.tone === 'normal' ? T.line : 'transparent'
        Behavior on color { enabled: T.motion && btn.hovered; ColorAnimation { duration: 95 } }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor; enabled: btn.enabled }
}
