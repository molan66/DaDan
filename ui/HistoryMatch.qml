pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Button {
    id: row
    property var game: null
    property bool focused: false
    readonly property bool header: game === null
    readonly property bool compact: width < 870
    readonly property string champion: header ? "" : bridge.hero(game.champion).name || qsTr("英雄 %1").arg(game.champion)
    readonly property string metadata: header ? "" : [game.mode, game.position].filter(s => s && s !== "—").join(" · ")
    readonly property string score: header ? qsTr("击杀 / 死亡 / 助攻") : qsTr("%1 / %2 / %3").arg(game.k).arg(game.d).arg(game.a)
    readonly property string verdict: header ? qsTr("结果") : game.win ? qsTr("胜利") : qsTr("失败")
    readonly property string award: header ? "" : game.award_label ?? ""
    enabled: !header
    focusPolicy: Qt.NoFocus
    leftPadding: 12
    rightPadding: 12
    verticalPadding: 0
    Accessible.name: header ? qsTr("战绩表头") : qsTr("%1 %2 %3 %4 %5 %6，查看对局详情").arg(game.time).arg(champion).arg(metadata).arg(verdict).arg(score).arg(award)
    Accessible.description: header ? "" : game.award_hint ?? ""
    HoverHandler {
        cursorShape: Qt.PointingHandCursor
        enabled: row.enabled
    }
    background: Rectangle {
        radius: 10
        color: row.down ? T.surface : row.hovered ? T.hover : "transparent"
        border.width: row.focused ? 1 : 0
        border.color: T.accent
        Rectangle {
            width: parent.width - 24
            x: 12
            height: 1
            visible: !row.header
            color: T.line
        }
    }
    component Stat: Txt {
        color: row.header ? T.muted : T.sub
        font.pixelSize: row.header ? T.caption : T.body
        horizontalAlignment: Text.AlignRight
        Layout.preferredWidth: row.compact ? 66 : 84
    }
    contentItem: RowLayout {
        spacing: row.compact ? 12 : 18
        Stat {
            Layout.preferredWidth: 40
            horizontalAlignment: Text.AlignLeft
            text: row.verdict
            font.weight: row.header ? Font.Normal : Font.DemiBold
            color: row.header ? T.muted : row.game.win ? T.positive : T.danger
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 12
            Portrait {
                visible: !row.header
                cid: row.game?.champion ?? 0
                size: 44
                radius: 11
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 8
                    Txt {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: row.header ? qsTr("英雄与模式") : row.champion
                        font.pixelSize: row.header ? T.caption : T.emphasis
                        font.weight: row.header ? Font.Normal : Font.DemiBold
                        color: row.header ? T.muted : T.text
                    }
                    Txt {
                        visible: row.award.length > 0
                        text: row.award
                        color: T.warning
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                    }
                }
                Txt {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: !row.header
                    text: row.metadata
                    font.pixelSize: T.caption
                    color: T.sub
                }
            }
        }
        Stat {
            Layout.preferredWidth: 118
            horizontalAlignment: Text.AlignHCenter
            text: row.score
            color: row.header ? T.muted : T.text
            font.weight: row.header ? Font.Normal : Font.DemiBold
        }
        Stat {
            text: row.header ? qsTr("补刀") : row.game.cs
            Layout.preferredWidth: 42
        }
        Stat {
            text: row.header ? qsTr("经济") : Number(row.game.gold).toLocaleString(Qt.locale(), 'f', 0)
        }
        Stat {
            text: row.header ? qsTr("对英雄伤害") : Number(row.game.damage).toLocaleString(Qt.locale(), 'f', 0)
        }
        ColumnLayout {
            Layout.preferredWidth: row.compact ? 125 : 150
            spacing: 2
            Stat {
                Layout.fillWidth: true
                text: row.header ? qsTr("时长与时间") : row.game.duration
            }
            Stat {
                Layout.fillWidth: true
                visible: !row.header
                text: row.game?.time ?? ""
                font.pixelSize: T.caption
                color: T.muted
            }
        }
        Glyph {
            name: "chevron"
            size: 16
            opacity: row.header ? 0 : 1
            color: row.hovered ? T.accent : T.muted
        }
    }
    ToolTip.visible: !header && (hovered || focused)
    ToolTip.delay: 700
    ToolTip.text: header ? "" : qsTr("%1 · %2 · %3").arg(champion).arg(metadata).arg(game.time)
                  + (game.award_hint ? "\n" + game.award_hint : "")
}
