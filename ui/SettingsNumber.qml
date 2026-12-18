pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

SpinBox {
    id: root
    required property string setting
    property bool cancelling: false
    objectName: "number_" + setting

    Layout.preferredWidth: 126
    Layout.preferredHeight: 36
    editable: stepSize === 1
    value: bridge.settings[setting] ?? from
    validator: RegularExpressionValidator { regularExpression: /[0-9]{0,3}/ }
    valueFromText: function(text) {
        return !cancelling && text.length ? Math.max(from, Math.min(to, Number(text))) : value
    }
    font.family: T.font
    font.pixelSize: T.body
    palette.text: T.text
    palette.highlight: T.accent
    palette.highlightedText: T.accentInk
    onValueModified: bridge.send("set", {key: setting, value: value})

    // Releasing focus commits through SpinBox, including clicks on plain labels.
    Connections {
        target: root.contentItem
        function onAccepted() { root.focus = false }
        function onActiveFocusChanged() {
            if (root.contentItem.activeFocus && root.editable)
                Qt.callLater(root.contentItem.selectAll)
        }
    }
    Keys.onEscapePressed: {
        cancelling = true
        focus = false
        cancelling = false
    }
    background: Rectangle {
        radius: 10
        color: T.surface
        border.color: root.activeFocus ? T.accent : T.line
    }
    component Step: Rectangle {
        required property bool increase
        implicitWidth: 34
        implicitHeight: 34
        y: 1
        radius: 9
        color: (increase ? root.up.pressed : root.down.pressed) ? T.tint(T.accent, 0.22)
              : (increase ? root.up.hovered : root.down.hovered) ? T.hover : "transparent"
        Glyph {
            anchors.centerIn: parent
            name: parent.increase ? "plus" : "minus"
            size: 16
            color: parent.enabled ? T.text : T.muted
        }
    }
    up.indicator: Step {
        increase: true
        x: root.width - width - 1
    }
    down.indicator: Step {
        increase: false
        x: 1
    }
}
