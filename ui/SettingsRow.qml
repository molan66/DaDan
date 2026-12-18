import QtQuick
import QtQuick.Layouts

Item {
    id: root

    required property string label
    property string hint
    property string setting
    property bool separator: true
    default property alias extras: controls.data

    Layout.fillWidth: true
    implicitHeight: Math.max(68, row.implicitHeight + 26)

    RowLayout {
        id: row
        anchors.fill: parent
        spacing: 18

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            Txt {
                Layout.fillWidth: true
                text: root.label
                font.weight: Font.Medium
            }
            Txt {
                visible: root.hint.length > 0
                Layout.fillWidth: true
                text: root.hint
                font.pixelSize: T.caption
                color: T.sub
                elide: Text.ElideNone
                wrapMode: Text.Wrap
            }
        }
        RowLayout {
            id: controls
            spacing: 8
            visible: children.length > 0
        }
        Toggle {
            visible: root.setting.length > 0
            checked: Boolean(bridge.settings[root.setting])
            Accessible.name: root.label
            Accessible.description: root.hint
            onClicked: bridge.send("set", {key: root.setting, value: checked})
        }
    }
    Rectangle {
        visible: root.separator
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: T.line
    }
}
