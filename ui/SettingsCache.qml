pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: root

    property var selected: []
    readonly property var entries: bridge.cacheInfo
    readonly property real selectedBytes: entries.reduce((sum, item) => sum + (selected.includes(item.key) ? item.bytes : 0), 0)

    spacing: 0
    Component.onCompleted: bridge.send("scan", 0)

    RowLayout {
        Layout.fillWidth: true
        Layout.bottomMargin: 8
        Txt {
            Layout.fillWidth: true
            text: root.entries.length ? qsTr("选择要清理的文件") : qsTr("暂无缓存信息")
            color: T.sub
        }
        Btn {
            text: qsTr("重新扫描")
            glyph: "refresh"
            tone: "quiet"
            onClicked: {
                root.selected = []
                bridge.send("scan", 0)
            }
        }
    }
    Repeater {
        model: root.entries
        delegate: CheckBox {
            id: option
            required property var modelData

            Layout.fillWidth: true
            Layout.preferredHeight: 48
            enabled: modelData.count > 0
            text: modelData.name
            checked: root.selected.includes(modelData.key)
            onClicked: {
                cleanupButton.confirming = false
                root.selected = checked ? root.selected.concat(modelData.key)
                                        : root.selected.filter(key => key !== modelData.key)
            }
            leftPadding: 38
            rightPadding: 12
            background: Rectangle {
                radius: 10
                color: option.hovered || option.visualFocus ? T.hover : "transparent"
                border.width: option.visualFocus ? 1 : 0
                border.color: T.accent
            }
            indicator: Rectangle {
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                width: 19
                height: 19
                radius: 5
                color: option.checked ? T.accent : T.surface
                border.color: option.checked ? T.accent : option.enabled ? T.muted : T.line
                Glyph {
                    visible: option.checked
                    anchors.centerIn: parent
                    name: "check"
                    size: 14
                    color: T.accentInk
                }
            }
            contentItem: RowLayout {
                spacing: 16
                Txt {
                    Layout.fillWidth: true
                    text: option.text
                    color: option.enabled ? T.text : T.muted
                }
                Txt {
                    text: qsTr("%1 个文件").arg(option.modelData.count)
                    color: T.sub
                    font.pixelSize: T.caption
                }
                Txt {
                    Layout.preferredWidth: 104
                    text: Qt.locale().formattedDataSize(option.modelData.bytes, 1)
                    horizontalAlignment: Text.AlignRight
                    color: T.sub
                    font.pixelSize: T.control
                }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: 8
        Layout.bottomMargin: 12
        Layout.preferredHeight: 1
        color: T.line
    }
    RowLayout {
        Layout.fillWidth: true
        Txt {
            Layout.fillWidth: true
            text: qsTr("已选 %1 项，共 %2").arg(root.selected.length).arg(Qt.locale().formattedDataSize(root.selectedBytes, 1))
            color: T.sub
            font.pixelSize: T.control
        }
        SettingsConfirm {
            id: cleanupButton
            enabled: root.selected.length > 0
            label: qsTr("清理所选")
            confirmLabel: qsTr("确认清理")
            onConfirmed: {
                bridge.send("clean", root.selected)
                root.selected = []
            }
        }
    }
}
