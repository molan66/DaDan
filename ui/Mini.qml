// THESIS: Keep only the current phase's actions within reach of the player.
// OWN-WORLD: Navy or frost glass, celadon status, blue light for queued choices.
// STORY: Confirm the match, choose a hero, then check the last five events.
// FIRST VIEWPORT: Drag rail, phase, live actions, automatic controls, log and run state.
// FORM: A 330 px floating instrument, fixed by the desktop contract.
// FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, and DESIGN.md
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Window {
    id: mini

    readonly property var live: bridge.live
    readonly property bool choosing: live.connected && live.phase === "ChampSelect"
    readonly property bool confirming: live.connected && live.phase === "ReadyCheck"
    readonly property string response: confirming ? live.ready_response : ""
    readonly property bool answered: response === "Accepted" || response === "Declined"
    readonly property string timerText: {
        if (!live.connected || answered)
            return "";
        if (live.countdown)
            return live.countdown;
        return confirming && live.ready_seconds > 0 ? qsTr("剩余 %1 秒").arg(live.ready_seconds) : "";
    }

    objectName: "mini"
    transientParent: null
    title: qsTr("大蛋小助手")
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint
    width: 330
    height: Math.ceil(body.childrenRect.height) + 22
    onClosing: close => {
        close.accepted = false;
        bridge.send("closeMini", 0);
    }

    Rectangle {
        anchors.fill: parent
        radius: 20
        color: T.tint(T.bg, T.glass ? 0.86 : 1)
    }
    Glass {
        anchors.fill: parent
        radius: 20
        strong: true
    }

    ColumnLayout {
        id: body

        x: 16
        y: 7
        width: mini.width - 32
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                spacing: 6
                Glyph {
                    name: "grip"
                    color: T.muted
                    size: 16
                }
                Txt {
                    Layout.fillWidth: true
                    text: mini.title
                    font.weight: Font.DemiBold
                }
                HoverHandler {
                    cursorShape: Qt.SizeAllCursor
                }
                DragHandler {
                    target: null
                    onActiveChanged: if (active) mini.startSystemMove()
                }
            }
            Btn {
                Layout.preferredWidth: 98
                Layout.preferredHeight: 32
                text: qsTr("主窗口")
                glyph: "window"
                tone: "quiet"
                Accessible.name: qsTr("返回主窗口，保持运行状态")
                onClicked: bridge.send("showMain", 0)
            }
            Btn {
                Layout.preferredWidth: 32
                Layout.preferredHeight: 32
                tone: "quiet"
                glyph: "close"
                padding: 0
                leftPadding: 0
                rightPadding: 0
                Accessible.name: qsTr("停止并关闭小窗")
                ToolTip.visible: hovered || visualFocus
                ToolTip.text: Accessible.name
                ToolTip.delay: 400
                onClicked: mini.close()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 9
            Portrait {
                visible: mini.choosing && cid > 0
                cid: mini.choosing ? mini.live.current : 0
                size: 42
                radius: 11
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 1
                Txt {
                    Layout.fillWidth: true
                    text: mini.live.phaseName || qsTr("等待客户端")
                    font.pixelSize: T.dialogTitle
                    font.weight: Font.DemiBold
                }
                Txt {
                    Layout.fillWidth: true
                    visible: mini.choosing && mini.live.current > 0
                    text: visible ? qsTr("%1  ·  %2").arg(bridge.hero(mini.live.current).name || mini.live.current).arg(mini.live.locked ? qsTr("已锁定") : qsTr("未锁定")) : ""
                    color: T.sub
                    font.pixelSize: T.caption
                }
            }
            Txt {
                Layout.maximumWidth: 148
                visible: text.length > 0
                text: mini.timerText
                color: T.accent
                font.weight: Font.DemiBold
                font.pixelSize: T.emphasis
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 13
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            visible: mini.choosing && (mini.live.side === "蓝方" || mini.live.side === "红方")
            Rectangle {
                implicitWidth: 9
                implicitHeight: 9
                radius: 5
                color: mini.live.side === "蓝方" ? "#4388f5" : "#ef5350"
                Accessible.ignored: true
            }
            Txt {
                text: mini.live.side
                color: mini.live.side === "蓝方" ? "#4388f5" : "#ef5350"
                font.pixelSize: T.caption
                Accessible.name: qsTr("我方阵营：%1").arg(mini.live.side)
            }
        }
        Txt {
            Layout.fillWidth: true
            visible: text.length > 0
            text: mini.answered ? (mini.response === "Accepted" ? qsTr("已接受，等待其他玩家确认") : qsTr("已拒绝，自动匹配已暂停")) : mini.live.notice === mini.live.phaseName ? "" : mini.live.notice
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 2
            font.pixelSize: T.caption
            color: mini.answered ? (mini.response === "Accepted" ? T.positive : T.danger) : T.sub
        }
        RowLayout {
            Layout.fillWidth: true
            visible: mini.confirming
            spacing: 8
            Btn {
                objectName: "readyAcceptButton"
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                enabled: mini.live.running && !mini.live.stopping
                          && mini.live.ready_state === "InProgress"
                          && mini.response !== "Accepted"
                text: mini.response === "Accepted" ? qsTr("已接受") : qsTr("接受")
                tone: "primary"
                onClicked: bridge.send("accept", 0)
            }
            Btn {
                objectName: "readyDeclineButton"
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                enabled: mini.live.running && !mini.live.stopping
                          && mini.live.ready_state === "InProgress"
                          && mini.response !== "Declined"
                text: mini.response === "Declined" ? qsTr("已拒绝") : qsTr("拒绝")
                tone: "danger"
                onClicked: bridge.send("decline", 0)
            }
        }
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            implicitHeight: mini.choosing ? benchLoader.implicitHeight : 0
            height: mini.choosing ? benchLoader.implicitHeight : 0
            Loader {
                id: benchLoader
                anchors.fill: parent
                active: mini.choosing
                visible: active
                sourceComponent: MiniBench {
                    live: mini.live
                }
            }
        }

        MiniSwitches {
            Layout.fillWidth: true
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: T.line
        }
        MiniLog {
            Layout.fillWidth: true
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 7
            Rectangle {
                implicitWidth: 9
                implicitHeight: 9
                radius: 5
                color: mini.live.connected ? T.positive : T.warning
            }
            Txt {
                Layout.fillWidth: true
                text: mini.live.connected ? qsTr("已连接") : qsTr("未连接")
                color: T.sub
                font.pixelSize: T.caption
            }
            Btn {
                Layout.preferredWidth: 80
                visible: mini.live.paused
                text: qsTr("继续")
                tone: "primary"
                onClicked: bridge.send("resume", 0)
            }
            Btn {
                Layout.preferredWidth: 94
                readonly property bool canStop: mini.live.running || mini.live.paused
                readonly property bool locked: !canStop && !bridge.demo && !bridge.licenseInfo.ok
                glyph: canStop ? "stop" : locked ? "shield" : "play"
                text: canStop ? qsTr("停止") : locked ? qsTr("激活") : qsTr("启动")
                tone: canStop ? "danger" : "primary"
                onClicked: bridge.send(canStop ? "stop" : locked ? "license" : "start", 0)
            }
        }
    }
}
