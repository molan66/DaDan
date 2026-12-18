pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: bench

    required property var live
    readonly property var heroes: live.bench || []
    readonly property bool preinputMode: bridge.settings.auto_preinput_champion !== false
    readonly property int pending: preinputMode ? live.preinput : 0
    readonly property var favorites: bridge.settings.preferred_champions || []

    spacing: 3
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        Txt {
            text: qsTr("备选英雄")
            font.weight: Font.DemiBold
            font.pixelSize: T.control
        }
        Txt {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            horizontalAlignment: Text.AlignRight
            text: {
                if (!bench.heroes.length)
                    return qsTr("暂无备选");
                if (bench.pending > 0)
                    return qsTr("预输入 %1 · 再点取消").arg(bridge.hero(bench.pending).name || bench.pending);
                return bench.preinputMode ? qsTr("点击头像预输入") : qsTr("点击头像立即换英雄");
            }
            color: bench.pending > 0 ? T.blue : T.sub
            font.pixelSize: T.caption
        }
    }
    GridView {
        id: grid

        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(2, Math.ceil(count / 4)) * cellHeight
        visible: count > 0
        clip: true
        cellWidth: Math.floor(width / 4)
        cellHeight: 79
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        activeFocusOnTab: true
        keyNavigationEnabled: true
        highlightMoveDuration: T.motion ? 120 : 0
        ScrollBar.vertical: ScrollBar {
            width: 6
            policy: grid.count > 8 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        // Keep the focused slot and scroll position when only the live clock changes.
        model: bench.heroes.length
        delegate: MiniHero {
            required property int index

            width: grid.cellWidth
            height: grid.cellHeight
            cid: bench.heroes[index] || 0
            selected: cid === bench.live.current
            pending: cid === bench.pending
            preferred: bench.favorites.includes(cid)
            preinputMode: bench.preinputMode
            onClicked: {
                grid.currentIndex = index;
                bridge.send("bench", cid);
            }
        }
    }
}
