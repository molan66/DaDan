import QtQuick
import QtQuick.Controls.Basic

Button {
    id: tile
    required property var modelData
    required property int rank
    required property bool focused
    readonly property string label: [modelData.name, modelData.title, (modelData.positions ?? []).join("、")].filter(Boolean).join("  ·  ")
    text: modelData.name
    focusPolicy: Qt.NoFocus
    Accessible.name: rank ? qsTr("%1，偏好第 %2 位，点击移除").arg(label).arg(rank) : qsTr("%1，加入偏好").arg(label)
    Accessible.selected: rank > 0
    ToolTip.visible: hovered || focused
    ToolTip.delay: 550
    ToolTip.text: label
    padding: 0
    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }
    background: Rectangle {
        radius: 12
        color: tile.down ? T.tint(T.accent, 0.18) : tile.hovered ? T.hover : "transparent"
        border.width: tile.focused ? 1 : 0
        border.color: T.accent
    }
    contentItem: Column {
        topPadding: 9
        spacing: 6
        Item {
            anchors.horizontalCenter: parent.horizontalCenter
            width: face.size
            height: width
            Portrait {
                id: face
                cid: tile.modelData.id
                size: tile.height < 105 ? 54 : 66
                radius: 13
            }
            Rectangle {
                anchors.fill: parent
                anchors.margins: -3
                radius: face.radius + 3
                visible: tile.rank > 0
                color: "transparent"
                border.width: 2
                border.color: T.accent
            }
            Rectangle {
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.margins: -5
                height: 21
                width: Math.max(height, number.implicitWidth + 8)
                radius: 7
                visible: tile.rank > 0
                color: T.accent
                Txt {
                    id: number
                    anchors.centerIn: parent
                    text: tile.rank
                    color: T.accentInk
                    font.pixelSize: T.caption
                    font.weight: Font.Bold
                }
            }
        }
        Txt {
            width: parent.width - 4
            anchors.horizontalCenter: parent.horizontalCenter
            text: tile.text
            font.pixelSize: T.control
            color: tile.rank > 0 ? T.accent : T.text
            horizontalAlignment: Text.AlignHCenter
        }
    }
}
