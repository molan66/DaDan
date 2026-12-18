pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root
    readonly property var catalogue: bridge.heroes
    readonly property var preferred: bridge.settings.preferred_champions ?? []
    readonly property var sync: bridge.heroStatus
    readonly property bool connected: bridge.live.connected
    readonly property bool hasIcons: Object.keys(bridge.heroIcons).length > 0
    readonly property bool waiting: !hasIcons && !(connected && (bridge.demo || namesOnly))
    readonly property bool retry: connected && (sync.state === "error" || sync.state === "cleared")
    property bool namesOnly: false
    onConnectedChanged: if (!connected) namesOnly = false
    property var revisions: []
    property int lane: 0
    property string query: ""
    property string pendingQuery: ""
    readonly property var positions: [[], ["上单", "上路"], ["打野"], ["中单", "中路"], ["下路", "射手", "ADC"], ["辅助"]]
    readonly property var results: {
        const names = positions[lane];
        if (!lane && !query)
            return catalogue;
        return catalogue.filter(h => {
            if (lane && !(h.positions ?? []).some(p => names.includes(p)))
                return false;
            if (!query || String(h.id) === query || h.name.toLowerCase().includes(query) || h.title.toLowerCase().includes(query))
                return true;
            if ((h.aliases ?? []).some(alias => String(alias).toLowerCase().replace(/\s+/g, "").includes(query)))
                return true;
            const terms = String(h.search).toLowerCase();
            return /^[a-z]+$/.test(query) ? terms.split(/[^a-z]+/).some(s => s.startsWith(query)) : terms.includes(query);
        });
    }

    function save(ids: var, focusIndex: int) {
        revisions = revisions.slice(-29).concat([preferred.slice()]);
        bridge.send("prefer", ids);
        if (focusIndex >= 0)
            order.reveal(focusIndex);
    }

    function toggle(cid: int) {
        const ids = preferred.slice();
        const index = ids.indexOf(cid);
        if (index < 0)
            ids.push(cid);
        else
            ids.splice(index, 1);
        save(ids, index < 0 ? ids.length - 1 : -1);
    }

    function undo() {
        if (!revisions.length)
            return;
        const last = revisions[revisions.length - 1];
        revisions = revisions.slice(0, -1);
        bridge.send("prefer", last);
    }

    Shortcut {
        sequences: [StandardKey.Find]
        enabled: root.visible && !root.waiting
        onActivated: {
            search.forceActiveFocus();
            search.selectAll();
        }
    }
    Shortcut {
        sequences: [StandardKey.Undo]
        enabled: root.visible && !root.waiting && !search.activeFocus && root.revisions.length > 0
        onActivated: root.undo()
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            spacing: 14
            Txt {
                text: qsTr("英雄库")
                font.pixelSize: T.title
                font.weight: Font.DemiBold
            }
            Txt {
                Layout.fillWidth: true
                visible: !root.waiting
                text: {
                    const count = qsTr("%1 位英雄").arg(root.results.length);
                    if (root.sync.state === "fetching" && root.sync.total > 0)
                        return count + qsTr("   ·   正在更新头像 %1/%2").arg(root.sync.done).arg(root.sync.total);
                    if (root.retry)
                        return count + qsTr("   ·   部分头像未更新");
                    return count;
                }
                color: T.sub
                font.pixelSize: T.control
            }
            Item { Layout.fillWidth: true; visible: root.waiting }
            Btn {
                visible: !root.waiting && root.retry
                text: qsTr("重试")
                glyph: "refresh"
                tone: "quiet"
                onClicked: bridge.send("refreshHeroes", 0)
            }
            TextField {
                id: search
                objectName: "heroSearch"
                visible: !root.waiting
                Layout.preferredWidth: order.width
                Layout.preferredHeight: 38
                placeholderText: qsTr("搜索英雄、别名或拼音")
                Accessible.name: placeholderText
                font.family: T.font
                font.pixelSize: T.control
                color: T.text
                placeholderTextColor: T.sub
                selectionColor: T.accent
                selectedTextColor: T.accentInk
                leftPadding: 38
                rightPadding: 34
                selectByMouse: true
                onTextChanged: {
                    const value = text.toLowerCase().replace(/\s+/g, "");
                    if (value && !root.pendingQuery)
                        root.lane = 0;
                    root.pendingQuery = value;
                    debounce.restart();
                }
                onAccepted: {
                    debounce.stop();
                    debounce.apply();
                    if (grid.count > 0) {
                        grid.currentIndex = 0;
                        grid.forceActiveFocus(Qt.TabFocusReason);
                    }
                }
                Keys.onEscapePressed: clear()
                Timer {
                    id: debounce
                    interval: 100
                    function apply() {
                        root.query = root.pendingQuery;
                    }
                    onTriggered: apply()
                }
                background: Rectangle {
                    radius: 11
                    color: T.surface
                    border.color: search.activeFocus ? T.accent : T.line
                }
                Glyph {
                    x: 12
                    anchors.verticalCenter: parent.verticalCenter
                    name: "search"
                    color: search.activeFocus ? T.accent : T.sub
                }
                HeroesAction {
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    visible: search.length > 0
                    glyph: "close"
                    text: qsTr("清除搜索")
                    onClicked: {
                        search.clear();
                        search.forceActiveFocus();
                    }
                }
            }
        }
        Glass {
            objectName: "heroConnectionPanel"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.waiting
            Column {
                anchors.centerIn: parent
                spacing: 12
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 68
                    height: width
                    radius: 22
                    color: T.tint(T.accent, 0.10)
                    Glyph {
                        anchors.centerIn: parent
                        name: root.retry ? "refresh" : "heroes"
                        color: T.accent
                        size: 36
                    }
                }
                Txt {
                    objectName: "heroConnectionTitle"
                    anchors.horizontalCenter: parent.horizontalCenter
                    font.pixelSize: T.dialogTitle
                    font.weight: Font.DemiBold
                    text: {
                        if (root.sync.state === "reading") return qsTr("正在读取英雄头像…");
                        if (!root.connected) return qsTr("请先连接客户端");
                        if (root.sync.state === "cleared") return qsTr("英雄头像缓存已清理");
                        if (root.retry) return qsTr("暂时无法获取英雄头像");
                        return qsTr("正在获取英雄头像…");
                    }
                }
                Txt {
                    objectName: "heroConnectionHint"
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: text.length > 0
                    color: T.sub
                    font.pixelSize: T.control
                    text: {
                        if (root.sync.state === "reading") return "";
                        if (!root.connected) return qsTr("登录英雄联盟后，助手会自动获取并缓存英雄头像。");
                        if (root.sync.state === "cleared") return qsTr("下次连接时会自动获取，也可以现在重新获取。");
                        if (root.retry) return qsTr("稍后会自动重试，你也可以先按名称选择英雄。");
                        return qsTr("头像会保存在本机，下次离线也能查看。");
                    }
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: root.retry
                    spacing: 8
                    Btn {
                        objectName: "heroRefresh"
                        text: root.sync.state === "cleared" ? qsTr("重新获取") : qsTr("重试")
                        tone: "primary"
                        glyph: "refresh"
                        onClicked: bridge.send("refreshHeroes", 0)
                    }
                    Btn {
                        text: qsTr("按名称查看")
                        tone: "quiet"
                        onClicked: root.namesOnly = true
                    }
                }
            }
        }
        RowLayout {
            objectName: "heroLibrary"
            visible: !root.waiting
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 16
            Glass {
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.margins: 2
                        spacing: 2
                        Repeater {
                            model: [qsTr("全部"), qsTr("上单"), qsTr("打野"), qsTr("中单"), qsTr("下路"), qsTr("辅助")]
                            delegate: Btn {
                                required property int index
                                required property string modelData
                                objectName: "heroLane" + index
                                Layout.fillWidth: true
                                Layout.preferredHeight: 36
                                text: modelData
                                Accessible.selected: root.lane === index
                                tone: root.lane === index ? "primary" : "quiet"
                                onClicked: root.lane = index
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: T.line
                    }
                    GridView {
                        id: grid
                        Layout.fillHeight: true
                        Layout.fillWidth: true
                        Layout.minimumHeight: 0
                        activeFocusOnTab: true
                        Accessible.name: qsTr("英雄列表")
                        readonly property int columns: Math.max(1, Math.floor((width - 8) / 88))
                        cellWidth: Math.max(1, Math.floor((width - 8) / columns))
                        cellHeight: root.height < 510 ? 98 : 112
                        clip: true
                        reuseItems: true
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        model: root.waiting ? [] : root.results
                        onModelChanged: positionViewAtBeginning()
                        Keys.onSpacePressed: if (currentIndex >= 0)
                            root.toggle(root.results[currentIndex].id)
                        Keys.onReturnPressed: if (currentIndex >= 0)
                            root.toggle(root.results[currentIndex].id)
                        delegate: HeroesTile {
                            width: grid.cellWidth
                            height: grid.cellHeight
                            rank: root.preferred.indexOf(modelData.id) + 1
                            focused: grid.activeFocus && GridView.isCurrentItem
                            onClicked: root.toggle(modelData.id)
                        }
                        Column {
                            anchors.centerIn: parent
                            visible: grid.count === 0
                            spacing: 12
                            Txt {
                                text: root.catalogue.length === 0 ? qsTr("英雄资料暂不可用") : qsTr("没有符合条件的英雄")
                                color: T.sub
                            }
                            Btn {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: root.catalogue.length > 0
                                text: qsTr("重置筛选")
                                onClicked: {
                                    search.clear();
                                    root.lane = 0;
                                }
                            }
                        }
                    }
                }
            }
            HeroesOrder {
                id: order
                Layout.preferredWidth: Math.max(282, Math.min(340, Math.round(root.width * 0.32)))
                Layout.fillHeight: true
                ids: root.waiting ? [] : root.preferred
                canUndo: root.revisions.length > 0
                onUndoRequested: root.undo()
                onSaveRequested: (updated, target) => root.save(updated, target)
            }
        }
    }
}
