import QtQuick
import QtQuick.Layouts

RowLayout {
    id: root

    required property string label
    required property string confirmLabel
    property bool confirming: false
    signal confirmed()

    spacing: 8
    onVisibleChanged: if (!visible) confirming = false
    onEnabledChanged: if (!enabled) confirming = false
    Keys.onEscapePressed: confirming = false

    Btn {
        visible: root.confirming
        text: qsTr("取消")
        tone: "quiet"
        onClicked: root.confirming = false
    }
    Btn {
        text: root.confirming ? root.confirmLabel : root.label
        tone: root.confirming ? "danger" : "normal"
        onClicked: {
            if (root.confirming) {
                root.confirming = false
                root.confirmed()
            } else {
                root.confirming = true
                timeout.restart()
            }
        }
    }
    Timer {
        id: timeout
        interval: 8000
        onTriggered: root.confirming = false
    }
}
