import QtQuick
import QtQuick.Controls.Basic

Button {
    id: hero

    required property int cid
    required property bool selected
    required property bool pending
    required property bool preferred
    required property bool preinputMode
    readonly property string heroName: cid > 0 ? (bridge.hero(cid).name || String(cid)) : ""
    readonly property color stateInk: pending ? T.blue : selected ? T.positive : preferred ? T.accent : T.line

    enabled: cid > 0
    hoverEnabled: true
    focusPolicy: Qt.ClickFocus
    padding: 0
    Accessible.name: pending ? qsTr("取消预输入 %1").arg(heroName) : preinputMode ? qsTr("预输入 %1").arg(heroName) : qsTr("换成 %1").arg(heroName)
    Accessible.description: selected ? qsTr("当前英雄") : preferred ? qsTr("偏好英雄") : ""
    ToolTip.visible: (hovered || visualFocus) && label.truncated
    ToolTip.delay: 350
    ToolTip.text: heroName
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }
    background: Rectangle {
        radius: 11
        color: hero.down ? T.line : hero.hovered ? T.hover : "transparent"
        border.color: hero.visualFocus ? T.blue : "transparent"
        border.width: 2
    }
    contentItem: Item {
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 1
            width: 60
            height: 60
            radius: 16
            visible: hero.pending
            color: T.tint(T.blue, 0.19)
            border.color: T.tint(T.blue, 0.27)
            border.width: 2
            SequentialAnimation on opacity {
                running: hero.pending && hero.visible && !!hero.Window.window?.visible && T.motion
                loops: Animation.Infinite
                OpacityAnimator { from: 0.48; to: 1; duration: 850; easing.type: Easing.InOutSine }
                OpacityAnimator { from: 1; to: 0.48; duration: 850; easing.type: Easing.InOutSine }
            }
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 4
            width: 54
            height: 54
            radius: 13
            color: "transparent"
            border.color: hero.stateInk
            border.width: hero.pending || hero.selected || hero.preferred ? 2 : 1
            Portrait {
                anchors.centerIn: parent
                cid: hero.cid
                size: 46
                radius: 10
            }
            Rectangle {
                visible: hero.pending || hero.selected || hero.preferred
                x: hero.pending ? 38 : hero.selected ? 18 : -2
                y: hero.selected && !hero.pending ? 49 : -1
                width: hero.preferred && !hero.selected && !hero.pending ? 10 : 18
                height: hero.pending ? 18 : hero.selected ? 5 : 10
                radius: hero.pending ? 9 : 3
                color: hero.stateInk
                border.color: T.panel
                Glyph {
                    anchors.centerIn: parent
                    visible: hero.pending
                    name: "clock"
                    size: 12
                    color: T.panel
                }
            }
        }
        Txt {
            id: label

            anchors.bottom: parent.bottom
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 6
            height: 20
            text: hero.heroName
            color: hero.pending || hero.selected ? hero.stateInk : T.sub
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: T.caption
        }
    }
}
