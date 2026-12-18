pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

FocusScope {
    id: root
    required property var games
    required property var details
    signal closed
    readonly property int current: games.findIndex(g => g.id === details.id)
    readonly property var match: games[current] ?? null
    readonly property var players: details.players ?? []
    readonly property var localPlayer: players.find(p => p.me) ?? null
    readonly property string award: localPlayer?.award_label ?? match?.award_label ?? ""
    readonly property string awardHint: localPlayer?.award_hint ?? match?.award_hint ?? ""
    readonly property bool hasAugments: players.some(p => p.augments?.length > 0)
    readonly property var teams: {
        const result = [];
        for (const p of players) {
            let group = result.find(t => t.id === p.team);
            if (!group) {
                group = {
                    id: p.team,
                    roster: [],
                    local: false,
                    win: p.win,
                    kills: 0
                };
                result.push(group);
            }
            group.roster.push(p);
            group.local = group.local || p.me;
            group.kills += p.k;
        }
        return result.sort((a, b) => Number(b.local) - Number(a.local));
    }
    function step(delta: int) {
        if (current >= 0 && games[current + delta])
            bridge.send("detail", games[current + delta].id);
    }
    focus: true
    Keys.onEscapePressed: closed()
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Keys.onUpPressed: roster.scroll(-46)
    Keys.onDownPressed: roster.scroll(46)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_PageDown || event.key === Qt.Key_PageUp) {
            roster.scroll(event.key === Qt.Key_PageDown ? roster.height : -roster.height);
            event.accepted = true;
        }
    }
    onCurrentChanged: roster.contentY = 0
    ColumnLayout {
        anchors.fill: parent
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            spacing: 14
            Btn {
                glyph: "back"
                text: qsTr("战绩")
                Accessible.name: qsTr("返回战绩列表")
                onClicked: root.closed()
            }
            Txt {
                text: !root.match ? qsTr("对局详情") : root.match.win ? qsTr("胜利") : qsTr("失败")
                color: !root.match ? T.text : root.match.win ? T.positive : T.danger
                font.pixelSize: T.title
                font.weight: Font.DemiBold
            }
            Txt {
                visible: !!root.match
                text: root.match?.mode ?? ""
                font.weight: Font.DemiBold
            }
            Label {
                visible: root.award.length > 0
                text: root.award
                color: T.warning
                font.family: T.font
                font.pixelSize: T.caption
                font.weight: Font.DemiBold
                Accessible.description: root.awardHint
                ToolTip.visible: awardHover.hovered
                ToolTip.delay: 500
                ToolTip.text: root.awardHint
                HoverHandler { id: awardHover }
            }
            Txt {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: root.match ? [root.match.duration, root.match.time].join("  ·  ") : ""
                color: T.sub
                font.pixelSize: T.control
            }
            Btn {
                glyph: "back"
                text: qsTr("上一局")
                enabled: root.current > 0
                onClicked: root.step(-1)
            }
            Txt {
                text: qsTr("%1 / %2").arg(root.current + 1).arg(root.games.length)
                visible: root.current >= 0
                color: T.sub
                font.pixelSize: T.control
            }
            Btn {
                glyph: "next"
                text: qsTr("下一局")
                enabled: root.current >= 0 && root.current < root.games.length - 1
                onClicked: root.step(1)
            }
        }
        Glass {
            Layout.fillHeight: true
            Layout.fillWidth: true
            Flickable {
                id: roster
                anchors.fill: parent
                anchors.margins: 10
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                contentWidth: width
                contentHeight: board.implicitHeight
                visible: root.players.length > 0 && !root.details.loading && !root.details.error
                clip: true
                ScrollBar.vertical: ScrollBar {}
                function scroll(amount: real) {
                    contentY = Math.max(0, Math.min(contentHeight - height, contentY + amount));
                }
                Column {
                    id: board
                    width: roster.width - 8
                    spacing: 6
                    Repeater {
                        model: root.teams
                        delegate: Column {
                            id: group
                            required property var modelData
                            width: board.width
                            HistoryPlayer {
                                width: group.width
                                height: 36
                                team: group.modelData
                                showAugments: root.hasAugments
                            }
                            Repeater {
                                model: group.modelData.roster
                                delegate: HistoryPlayer {
                                    required property var modelData
                                    width: group.width
                                    height: Math.max(40, Math.min(56, Math.floor((roster.height - 78) / 10)))
                                    player: modelData
                                    showAugments: root.hasAugments
                                }
                            }
                        }
                    }
                }
            }
            Column {
                anchors.centerIn: parent
                spacing: 14
                width: parent.width - 64
                visible: !roster.visible
                Glyph {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: root.details.loading ? "clock" : "warning"
                    color: root.details.loading ? T.sub : T.warning
                    size: 32
                }
                Txt {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: root.details.loading ? qsTr("正在读取对局详情…") : root.details.error || qsTr("本局暂无玩家数据")
                }
                Btn {
                    visible: !root.details.loading
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: qsTr("重试")
                    glyph: "refresh"
                    onClicked: bridge.send("detail", root.details.id)
                }
            }
        }
    }
}
