pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: log

    readonly property var recent: bridge.logs.slice(-5)

    spacing: 0
    Txt {
        Layout.fillWidth: true
        Layout.preferredHeight: 38
        visible: log.recent.length === 0
        text: qsTr("暂无运行日志")
        color: T.sub
        font.pixelSize: T.caption
    }
    Repeater {
        model: log.recent.length
        delegate: RowLayout {
            id: line

            required property int index
            readonly property var entry: log.recent[index] || ({})

            Layout.fillWidth: true
            Layout.preferredHeight: 21
            spacing: 9
            Txt {
                Layout.preferredWidth: 58
                text: (line.entry.time || "").slice(-8)
                color: T.sub
                font.family: "Consolas"
                font.pixelSize: 12
            }
            Txt {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                textFormat: Text.PlainText
                text: (line.entry.text || "").replace(/[\r\n]+/g, " ")
                font.pixelSize: T.caption
                color: line.entry.level === "error" ? T.danger : line.entry.level === "warn" ? T.warning : line.index === log.recent.length - 1 ? T.text : T.sub
                elide: Text.ElideLeft
            }
        }
    }
}
