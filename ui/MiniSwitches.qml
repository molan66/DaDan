pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

RowLayout {
    spacing: 5
    Repeater {
        model: [
            { key: "auto_queue", label: qsTr("匹配") },
            { key: "auto_accept", label: qsTr("接受") },
            { key: "auto_pick_champion", label: qsTr("换英雄") }
        ]
        delegate: RowLayout {
            id: option

            required property var modelData

            Layout.fillWidth: true
            spacing: 6
            Toggle {
                id: toggle

                Accessible.name: qsTr("自动%1").arg(option.modelData.label)
                checked: bridge.settings[option.modelData.key]
                onClicked: bridge.send("set", {key: option.modelData.key, value: checked})
            }
            Txt {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                text: option.modelData.label
                font.pixelSize: T.control
                color: toggle.checked ? T.text : T.sub
                HoverHandler {
                    cursorShape: Qt.PointingHandCursor
                }
                TapHandler {
                    onTapped: toggle.click()
                }
            }
        }
    }
}
