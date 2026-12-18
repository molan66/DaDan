import QtQuick
import QtQuick.Layouts

Item {
    id: root
    required property var modelData
    required property string levelLabel
    readonly property color levelColor: modelData.level === "error" ? T.danger
                                        : modelData.level === "warn" ? T.warning : T.blue

    implicitHeight: Math.max(44, row.implicitHeight + 20)

    RowLayout {
        id: row
        anchors.fill: parent
        anchors.margins: 10
        spacing: 16
        Txt {
            Layout.alignment: Qt.AlignTop
            Layout.preferredWidth: 90
            text: root.modelData.time
            font.family: "Consolas"
            font.pixelSize: T.control
            color: T.muted
        }
        Txt {
            Layout.alignment: Qt.AlignTop
            Layout.preferredWidth: 42
            text: root.levelLabel
            color: root.levelColor
            font.pixelSize: T.control
            font.weight: Font.Medium
        }
        Txt {
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: true
            text: root.modelData.text
            elide: Text.ElideNone
            wrapMode: Text.Wrap
            font.pixelSize: T.control
        }
    }
    Rectangle {
        anchors.bottom: parent.bottom
        height: 1
        width: parent.width
        color: T.tint(T.line, 0.5)
    }
}
