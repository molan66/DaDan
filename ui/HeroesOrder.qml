pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Glass {
    id: panel
    required property var ids
    required property bool canUndo
    signal undoRequested
    signal saveRequested(var updated, int target)

    function reveal(index: int) {
        Qt.callLater(() => {
            if (index >= 0 && index < list.count) {
                list.currentIndex = index;
                list.positionViewAtIndex(index, ListView.Contain);
            }
        });
    }

    function move(from: int, to: int) {
        if (from === to || from < 0 || from >= ids.length || to < 0 || to >= ids.length)
            return;
        const next = ids.slice();
        next.splice(to, 0, next.splice(from, 1)[0]);
        saveRequested(next, to);
    }

    function removeAt(index: int) {
        if (index < 0 || index >= ids.length)
            return;
        const next = ids.slice();
        next.splice(index, 1);
        saveRequested(next, Math.min(next.length - 1, index));
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 6
            Layout.preferredHeight: 40
            spacing: 8
            Txt {
                text: qsTr("选择优先级")
                font.pixelSize: T.section
                font.weight: Font.DemiBold
            }
            Txt {
                Layout.fillWidth: true
                text: panel.ids.length
                color: T.accent
                font.weight: Font.DemiBold
            }
            Btn {
                text: qsTr("撤销")
                enabled: panel.canUndo
                leftPadding: 8
                rightPadding: 8
                tone: "quiet"
                onClicked: panel.undoRequested()
            }
            Btn {
                text: qsTr("清空")
                enabled: list.count > 0
                leftPadding: 8
                rightPadding: 8
                tone: "quiet"
                onClicked: panel.saveRequested([], -1)
            }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: T.line
        }
        ListView {
            id: list
            readonly property int rowHeight: panel.height < 455 ? 48 : 54
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            activeFocusOnTab: count > 0
            Accessible.name: qsTr("偏好英雄，拖动调整顺序，按住 Ctrl 加上下键调整顺序，Delete 移除")
            model: panel.ids.length
            reuseItems: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Delete)
                    panel.removeAt(currentIndex);
                else if ((event.modifiers & Qt.ControlModifier) && (event.key === Qt.Key_Up || event.key === Qt.Key_Down))
                    panel.move(currentIndex, currentIndex + (event.key === Qt.Key_Up ? -1 : 1));
                else
                    return;
                event.accepted = true;
            }
            delegate: Rectangle {
                id: row
                required property int index
                readonly property int cid: panel.ids[index] ?? 0
                readonly property string champion: bridge.hero(cid).name || qsTr("英雄 %1").arg(cid)
                readonly property bool selected: drag.dragging && drag.sourceIndex === index
                width: list.width - 8
                height: list.rowHeight
                radius: 10
                color: selected ? T.surface : hover.hovered ? T.hover : "transparent"
                border.width: selected || (list.activeFocus && ListView.isCurrentItem) ? 1 : 0
                border.color: T.accent
                Accessible.role: Accessible.ListItem
                Accessible.name: qsTr("第 %1 位，%2").arg(index + 1).arg(champion)
                HoverHandler {
                    id: hover
                }
                RowLayout {
                    anchors.fill: parent
                    spacing: 0
                    Glyph {
                        name: "grip"
                        size: 16
                        color: T.muted
                    }
                    Txt {
                        Layout.preferredWidth: 28
                        horizontalAlignment: Text.AlignHCenter
                        text: row.index + 1
                        font.pixelSize: T.control
                        font.weight: Font.DemiBold
                        color: row.index === 0 ? T.accent : T.sub
                    }
                    Portrait {
                        cid: row.cid
                        size: 32
                        radius: 8
                    }
                    Txt {
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        Layout.minimumWidth: 0
                        font.pixelSize: T.control
                        text: row.champion
                        ToolTip.text: text
                        ToolTip.visible: truncated && hover.hovered
                    }
                    HeroesAction {
                        glyph: "close"
                        text: qsTr("移除 %1").arg(row.champion)
                        onClicked: panel.removeAt(row.index)
                    }
                }
            }
            MouseArea {
                id: drag
                parent: list
                width: list.width - 38
                height: list.height
                enabled: list.count > 0
                preventStealing: true
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                property int sourceIndex: -1
                property real startY: 0
                property bool dragging: false
                readonly property int destination: Math.max(0, Math.min(list.count - 1, Math.floor((mouseY + list.contentY - list.originY) / list.rowHeight)))
                onPressed: mouse => {
                    sourceIndex = list.indexAt(mouse.x, mouse.y + list.contentY);
                    if (sourceIndex < 0) {
                        mouse.accepted = false;
                        return;
                    }
                    list.cancelFlick();
                    list.currentIndex = sourceIndex;
                    startY = mouse.y;
                    list.forceActiveFocus();
                }
                onPositionChanged: if (pressed && Math.abs(mouseY - startY) > 5)
                    dragging = true
                onReleased: {
                    if (dragging)
                        panel.move(sourceIndex, destination);
                    dragging = false;
                }
                onCanceled: dragging = false
                Timer {
                    interval: 20
                    repeat: true
                    running: panel.visible && drag.dragging && (drag.mouseY < 24 || drag.mouseY > drag.height - 24)
                    onTriggered: list.contentY = Math.max(list.originY, Math.min(list.originY + list.contentHeight - list.height, list.contentY + (drag.mouseY < 24 ? -6 : 6)))
                }
                Rectangle {
                    visible: drag.dragging && drag.destination !== drag.sourceIndex
                    color: T.accent
                    width: list.width - 8
                    height: 2
                    y: (drag.destination + (drag.destination > drag.sourceIndex ? 1 : 0)) * list.rowHeight - list.contentY + list.originY - 1
                }
            }
            Column {
                anchors.centerIn: parent
                spacing: 10
                visible: list.count === 0
                Glyph {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: "heroes"
                    size: 32
                    color: T.muted
                }
                Txt {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: qsTr("尚未添加偏好")
                }
                Txt {
                    text: qsTr("点击左侧头像，添加想玩的英雄")
                    color: T.sub
                    font.pixelSize: T.caption
                }
            }
        }
        Txt {
            Layout.leftMargin: 6
            Layout.bottomMargin: 4
            text: qsTr("拖动排序，越靠前越优先。更改自动保存。")
            color: T.muted
            font.pixelSize: T.caption
        }
    }
}
