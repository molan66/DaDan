pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root
    readonly property var games: bridge.matches
    readonly property var detail: bridge.detail
    readonly property int wins: games.filter(g => g.win).length
    readonly property bool viewing: !!detail.id
    property bool keyboardNavigation: false

    ColumnLayout {
        anchors.fill: parent
        visible: !root.viewing
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            spacing: 16
            Txt {
                text: qsTr("近期战绩")
                font.pixelSize: T.title
                font.weight: Font.DemiBold
            }
            Row {
                visible: root.games.length > 0
                spacing: 12
                Txt {
                    text: qsTr("近 %1 场").arg(root.games.length)
                    color: T.sub
                }
                Txt {
                    text: qsTr("%1 胜").arg(root.wins)
                    color: T.positive
                    font.weight: Font.DemiBold
                }
                Txt {
                    text: qsTr("%1 负").arg(root.games.length - root.wins)
                    color: T.danger
                    font.weight: Font.DemiBold
                }
                Txt {
                    text: qsTr("胜率 %1%").arg(Math.round(100 * root.wins / Math.max(root.games.length, 1)))
                    color: T.sub
                }
            }
            Item {
                Layout.fillWidth: true
            }
            Btn {
                text: bridge.busy ? qsTr("刷新中…") : qsTr("刷新")
                glyph: "refresh"
                enabled: !bridge.busy
                onClicked: bridge.send("refresh", 0)
            }
        }
        Glass {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 0
                visible: root.games.length > 0
                HistoryMatch {
                    Layout.fillWidth: true
                    Layout.rightMargin: 8
                    Layout.preferredHeight: 36
                }
                ListView {
                    id: history
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    reuseItems: true
                    activeFocusOnTab: count > 0
                    Accessible.name: qsTr("近期战绩，按回车查看详情")
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    model: root.games
                    Keys.onReturnPressed: if (currentIndex >= 0) {
                        root.keyboardNavigation = true;
                        bridge.send("detail", root.games[currentIndex].id);
                    }
                    Keys.onSpacePressed: if (currentIndex >= 0) {
                        root.keyboardNavigation = true;
                        bridge.send("detail", root.games[currentIndex].id);
                    }
                    Keys.onPressed: event => {
                        if ([Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right,
                             Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(event.key))
                            root.keyboardNavigation = true;
                    }
                    Keys.onReleased: event => {
                        if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab)
                            root.keyboardNavigation = true;
                    }
                    delegate: HistoryMatch {
                        required property var modelData
                        required property int index
                        game: modelData
                        width: history.width - 8
                        height: root.height < 510 ? 62 : 72
                        focused: root.keyboardNavigation && history.activeFocus && ListView.isCurrentItem
                        onClicked: {
                            root.keyboardNavigation = false;
                            history.currentIndex = index;
                            bridge.send("detail", modelData.id);
                        }
                    }
                }
            }
            Column {
                anchors.centerIn: parent
                visible: root.games.length === 0
                spacing: 12
                Glyph {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: "history"
                    size: 40
                    color: T.muted
                }
                Txt {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: bridge.busy ? qsTr("正在读取战绩…") : qsTr("暂无近期战绩")
                    font.pixelSize: T.section
                    font.weight: Font.DemiBold
                }
                Txt {
                    visible: !bridge.busy
                    text: bridge.live.connected ? bridge.historyHint || qsTr("客户端暂无可用战绩") : qsTr("登录游戏客户端后，点击刷新查看战绩。")
                    color: T.sub
                    font.pixelSize: T.control
                }
            }
        }
    }
    Loader {
        anchors.fill: parent
        active: root.viewing
        focus: active
        sourceComponent: HistoryDetail {
            games: root.games
            details: root.detail
            onClosed: {
                bridge.send("detail", "");
                history.forceActiveFocus(Qt.TabFocusReason);
            }
        }
    }
}
