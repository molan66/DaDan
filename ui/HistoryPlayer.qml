pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: row
    property var team: null
    property var player: null
    required property bool showAugments
    readonly property bool header: !!team
    readonly property bool compact: width < 880
    readonly property int iconSize: compact ? 18 : 22
    readonly property string champion: player ? bridge.hero(player.champion).name : ""
    readonly property string teamName: !team ? "" : team.local ? qsTr("我方") : team.id === 100 ? qsTr("蓝方") : qsTr("红方")
    readonly property string score: player ? [player.k, player.d, player.a].join(" / ") : qsTr("KDA")
    readonly property string name: player?.me ? qsTr("我 · %1").arg(player.name) : player?.name ?? ""
    color: header ? T.tint(team.win ? T.positive : T.danger, 0.09) : player?.me ? T.tint(T.accent, 0.12) : hover.hovered ? T.hover : "transparent"
    radius: 8
    HoverHandler {
        id: hover
    }
    Accessible.role: Accessible.Row
    Accessible.name: header ? heading.text : qsTr("%1，%2，%3 级，%4").arg(name).arg(champion).arg(player?.level ?? 0).arg(score)
    component Stat: Txt {
        color: row.header ? T.muted : T.sub
        font.pixelSize: row.compact || row.header ? T.caption : T.control
        horizontalAlignment: Text.AlignRight
        Layout.preferredWidth: row.compact ? 56 : 68
    }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        spacing: row.compact ? 8 : 12
        Txt {
            id: heading
            visible: row.header
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: !row.team ? "" : qsTr("%1 %2 · %3 杀").arg(row.teamName).arg(row.team.win ? qsTr("胜利") : qsTr("失败")).arg(row.team.kills)
            color: row.team?.win ? T.positive : T.danger
            font.weight: Font.DemiBold
            font.pixelSize: row.compact ? T.caption : T.control
        }
        RowLayout {
            visible: !row.header
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 8
            Portrait {
                cid: row.player?.champion ?? 0
                size: row.compact ? 30 : 34
                radius: 8
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 0
                Txt {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: row.name
                    font.pixelSize: row.compact ? T.caption : T.control
                    color: row.player?.me ? T.accent : T.text
                    font.weight: Font.Medium
                }
                Txt {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: qsTr("%1 级 · %2").arg(row.player?.level ?? 0).arg(row.champion)
                    font.pixelSize: T.caption
                    color: T.muted
                }
            }
            HoverHandler {
                id: nameHover
            }
            ToolTip.visible: nameHover.hovered
            ToolTip.delay: 300
            ToolTip.text: qsTr("%1 · %2").arg(row.name).arg(row.champion)
        }
        Stat {
            Layout.preferredWidth: row.compact ? 87 : 100
            horizontalAlignment: Text.AlignHCenter
            text: row.score
            color: row.header ? T.muted : T.text
            font.weight: row.header ? Font.Normal : Font.DemiBold
        }
        Stat {
            Layout.preferredWidth: 33
            text: row.header ? qsTr("补刀") : row.player?.cs ?? ""
        }
        Stat {
            text: row.header ? qsTr("经济") : row.player?.gold ?? ""
        }
        Stat {
            text: row.header ? qsTr("输出") : row.player?.damage ?? ""
        }
        Stat {
            text: row.header ? qsTr("承伤") : row.player?.taken ?? ""
        }
        HistoryStrip {
            title: qsTr("技能")
            size: row.iconSize
            slots: 2
            dataSet: row.player?.spells ?? []
            header: row.header
        }
        HistoryStrip {
            title: qsTr("装备")
            size: row.iconSize
            slots: 7
            dataSet: row.player?.items ?? []
            header: row.header
        }
        HistoryStrip {
            visible: row.showAugments
            title: qsTr("海克斯")
            size: row.iconSize
            slots: 4
            dataSet: row.player?.augments ?? []
            header: row.header
            augment: true
        }
    }
}
