import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: home
    readonly property var defaultShortcuts: ['auto_queue', 'auto_accept', 'auto_select_champion',
                                             'auto_pick_champion', 'auto_preinput_champion', 'team_power_panel']
    readonly property var shortcutCatalog: [
        { key: 'auto_queue', label: qsTr('自动匹配') },
        { key: 'auto_accept', label: qsTr('自动接受') },
        { key: 'auto_play_again', label: qsTr('自动返回房间') },
        { key: 'auto_start_on_connect', label: qsTr('连接后自动启动') },
        { key: 'auto_select_champion', label: qsTr('自动选英雄') },
        { key: 'auto_pick_champion', label: qsTr('自动换英雄') },
        { key: 'auto_preinput_champion', label: qsTr('预输入选英雄') },
        { key: 'auto_pick_click_fallback', label: qsTr('无偏好时选第一张卡') },
        { key: 'foreground_card_click', label: qsTr('前台点卡兜底') },
        { key: 'auto_honor', label: qsTr('自动点赞') },
        { key: 'lol_launch_to_overlay', label: qsTr('连接后隐藏主界面并打开小窗') },
        { key: 'team_power_panel', label: qsTr('显示战力浮层') },
        { key: 'team_power_post_chat', label: qsTr('自动发送战力到聊天框') }
    ]
    readonly property var selectedShortcuts: {
        const keys = bridge.settings.home_shortcuts ?? defaultShortcuts;
        return keys.map(key => shortcutCatalog.find(entry => entry.key === key)).filter(entry => entry)
    }

    function setShortcut(key: string, included: bool) {
        const keys = (bridge.settings.home_shortcuts ?? defaultShortcuts).slice();
        const index = keys.indexOf(key);
        if (included && index < 0)
            keys.push(key);
        else if (!included && index >= 0)
            keys.splice(index, 1);
        bridge.send('set', { key: 'home_shortcuts', value: keys });
    }

    ColumnLayout {
        anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.left: parent.left
        anchors.right: side.left; anchors.rightMargin: 20
        spacing: 16
        SessionPanel { Layout.fillWidth: true; Layout.preferredHeight: Math.min(260,home.height*.449) }
        Recent { Layout.fillHeight: true; Layout.fillWidth: true }
    }
    ColumnLayout {
        id: side
        anchors.top:parent.top; anchors.bottom:parent.bottom; anchors.right:parent.right
        width: Math.max(278, home.width*.31); spacing: 16
        AccountPanel { Layout.fillWidth: true; Layout.preferredHeight: Math.min(198, Math.max(135,home.height-317)) }
        Glass {
            Layout.fillHeight: true; Layout.fillWidth: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: home.height<510 ? 12 : 18; spacing: 1
                RowLayout {
                    Layout.fillWidth: true
                    Txt { text: qsTr('首页快捷功能'); font.weight: Font.DemiBold; font.pixelSize: T.cardTitle; Layout.fillWidth: true }
                    Btn {
                        objectName: 'editHomeShortcuts'
                        text: qsTr('编辑'); implicitHeight: 30; font.pixelSize: T.caption; tone:'quiet'; leftPadding:8; rightPadding:8
                        onClicked: shortcutEditor.open()
                    }
                    Btn { text: qsTr('全部设置'); implicitHeight: 30; font.pixelSize: T.caption; tone:'quiet'; leftPadding:6; rightPadding:6; onClicked: bridge.send('page',3) }
                }
                ScrollView {
                    id: shortcutList
                    objectName: 'homeShortcuts'
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                    clip: true; contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    ColumnLayout {
                        // ScrollBar 在窄窗口中会覆盖内容区，给开关预留独立的右侧空间。
                        width: Math.max(0, shortcutList.availableWidth - 18); spacing: 0
                        Repeater {
                            model: home.selectedShortcuts
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true; Layout.minimumHeight: 34
                                Txt { text: modelData.label; Layout.fillWidth: true; font.pixelSize: T.control; color: T.sub }
                                Txt {
                                    visible: modelData.key + '_delay' in bridge.settings
                                    text: qsTr('%1 秒').arg(bridge.settings[modelData.key + '_delay'] || 0)
                                    font.pixelSize: T.caption; color:T.muted
                                }
                                Toggle {
                                    objectName: 'home_' + modelData.key; Accessible.name: modelData.label
                                    checked: !!bridge.settings[modelData.key]
                                    onClicked: bridge.send('set', { key: modelData.key, value: checked })
                                }
                            }
                        }
                        Txt {
                            objectName: 'emptyHomeShortcuts'
                            visible: home.selectedShortcuts.length === 0
                            Layout.fillWidth: true; Layout.preferredHeight: 48
                            text: qsTr('这里还没有快捷功能，点击“编辑”添加。')
                            color: T.muted; font.pixelSize: T.caption; wrapMode: Text.Wrap
                        }
                    }
                }
                Rectangle { Layout.fillWidth:true; implicitHeight:1; color:T.line }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: 5
                    Item { Layout.fillWidth: true }
                    Btn { glyph:'exit'; text:qsTr('全部停止'); tone:'danger'; implicitHeight:32; onClicked:bridge.send('confirmStop',0) }
                }
            }
        }
    }
    Popup {
        id: shortcutEditor
        objectName: 'homeShortcutEditor'
        anchors.centerIn: Overlay.overlay
        width: Math.min(440, home.width - 48)
        height: Math.min(530, home.height - 36)
        padding: 18
        modal: true; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Glass { strong: true }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Txt { text: qsTr('自定义首页快捷功能'); font.pixelSize: T.section + 1; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Btn { glyph:'close'; tone:'quiet'; Accessible.name:qsTr('关闭'); onClicked:shortcutEditor.close() }
            }
            Txt {
                Layout.fillWidth: true
                text: qsTr('勾选要显示在首页的功能。修改只影响快捷入口，不会改变对应设置。')
                color: T.sub; font.pixelSize: T.caption; wrapMode: Text.Wrap
            }
            Rectangle { Layout.fillWidth:true; implicitHeight:1; color:T.line }
            ScrollView {
                id: optionsScroll
                objectName: 'homeShortcutOptions'
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                clip: true; contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ScrollBar.vertical.policy: ScrollBar.AsNeeded
                ColumnLayout {
                    // 右侧滚动条使用覆盖式布局，避免最后一列开关被遮住。
                    width: Math.max(0, optionsScroll.availableWidth - 18); spacing: 0
                    Repeater {
                        model: home.shortcutCatalog
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true; Layout.minimumHeight: 39
                            Txt { text: modelData.label; Layout.fillWidth: true; font.pixelSize: T.control }
                            Toggle {
                                objectName: 'shortcutOption_' + modelData.key
                                Accessible.name: qsTr('在首页显示：%1').arg(modelData.label)
                                checked: (bridge.settings.home_shortcuts ?? home.defaultShortcuts).includes(modelData.key)
                                onClicked: home.setShortcut(modelData.key, checked)
                            }
                        }
                    }
                }
            }
            Rectangle { Layout.fillWidth:true; implicitHeight:1; color:T.line }
            RowLayout {
                Layout.fillWidth: true
                Btn {
                    text: qsTr('恢复默认'); tone:'quiet'
                    onClicked: bridge.send('set', { key: 'home_shortcuts', value: home.defaultShortcuts })
                }
                Item { Layout.fillWidth: true }
                Btn { text: qsTr('完成'); tone:'primary'; onClicked:shortcutEditor.close() }
            }
        }
    }
}
