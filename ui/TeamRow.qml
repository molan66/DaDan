pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: row

    required property var player
    readonly property bool available: player.fetch === "ok"
    readonly property bool compact: height < 50
    readonly property color ink: "#f2f7fb"
    readonly property color secondary: "#c1d0de"
    readonly property color localInk: "#86f5da"

    radius: compact ? 10 : 14
    border.color: player.me ? "#9885ead5" : "#4cbed3ed"
    gradient: Gradient {
        GradientStop {
            position: 0
            color: T.tint(row.player.me ? "#173e43" : "#1c3046", T.glass ? 0.95 : 1)
        }
        GradientStop {
            position: 1
            color: T.tint(row.player.me ? "#0b232e" : "#091622", T.glass ? 0.9 : 1)
        }
    }

    component Cell: Txt {
        textFormat: Text.PlainText
        maximumLineCount: 1
        font.pixelSize: T.caption
        color: row.secondary
        elide: Text.ElideRight
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 11
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: parent.width - 22
        spacing: row.compact ? 0 : 3
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            Cell {
                Layout.maximumWidth: 40
                text: row.player.me ? qsTr("%1楼·我").arg(row.player.floor) : qsTr("%1楼").arg(row.player.floor)
                color: row.player.me ? row.localInk : row.secondary
            }
            Cell {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: row.player.title
                font.pixelSize: row.compact ? T.control : T.body
                font.weight: Font.DemiBold
                color: row.player.me ? row.localInk : row.ink
            }
            Cell {
                Layout.maximumWidth: 54
                visible: row.available
                text: row.player.score_label || qsTr("综合评分")
            }
            Cell {
                Layout.maximumWidth: 58
                visible: row.available
                text: row.player.score || "--"
                font.pixelSize: row.compact ? T.control : T.emphasis
                font.weight: Font.DemiBold
                color: row.player.me ? row.localInk : row.ink
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: row.available
            spacing: 5
            Cell {
                Layout.maximumWidth: 60
                text: row.player.win_label || qsTr("胜率")
            }
            Cell {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: row.player.win || "--"
                color: row.ink
            }
            Cell {
                text: qsTr("KDA")
            }
            Cell {
                Layout.maximumWidth: 72
                text: row.player.kda || "--"
                color: row.ink
            }
        }
        Cell {
            Layout.fillWidth: true
            visible: !row.available
            text: row.player.fetch === "failed" ? qsTr("查询失败") : qsTr("暂无战绩")
            color: row.player.fetch === "failed" ? "#ffd29c" : row.secondary
        }
    }
}
