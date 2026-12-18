pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    property int section: 0
    readonly property var groups: [
        { name: qsTr("自动化"), icon: "play", page: automation },
        { name: qsTr("英雄选择"), icon: "heroes", page: champions },
        { name: qsTr("战力分析"), icon: "history", page: power },
        { name: qsTr("外观"), icon: "sun", page: appearance },
        { name: qsTr("设备授权"), icon: "shield", page: license },
        { name: qsTr("缓存管理"), icon: "trash", page: cache },
        { name: qsTr("客户端"), icon: "window", page: client }
    ]
    readonly property var currentGroup: groups[section] ?? groups[0]

    ColumnLayout {
        anchors.fill: parent
        spacing: 16

        Txt {
            text: qsTr("设置")
            font.pixelSize: T.title
            font.weight: Font.DemiBold
            Layout.preferredHeight: 38
        }

        Glass {
            Layout.fillWidth: true
            Layout.fillHeight: true

            RowLayout {
                anchors.fill: parent
                spacing: 0

                Column {
                    id: nav
                    Layout.alignment: Qt.AlignTop
                    Layout.margins: 14
                    Layout.preferredWidth: root.width < 900 ? 164 : 176
                    spacing: 4

                    Repeater {
                        model: root.groups
                        delegate: Button {
                            id: entry
                            required property int index
                            required property var modelData
                            readonly property bool selected: root.section === index

                            width: nav.width
                            height: 46
                            horizontalPadding: 14
                            text: modelData.name
                            Accessible.selected: selected
                            onClicked: root.section = index
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            background: Rectangle {
                                radius: 11
                                color: entry.selected ? T.tint(T.accent, entry.down ? 0.25 : 0.14)
                                                      : entry.hovered || entry.down ? T.hover : "transparent"
                                border.width: entry.visualFocus ? 1 : 0
                                border.color: T.accent
                            }
                            contentItem: RowLayout {
                                spacing: 12
                                Glyph {
                                    name: entry.modelData.icon
                                    color: entry.selected ? T.accent : T.sub
                                }
                                Txt {
                                    Layout.fillWidth: true
                                    text: entry.text
                                    font.weight: entry.selected ? Font.DemiBold : Font.Normal
                                    color: entry.selected ? T.accent : T.text
                                }
                                Glyph {
                                    visible: entry.selected
                                    name: "chevron"
                                    size: 14
                                    color: T.accent
                                }
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    color: T.line
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: 22
                    Layout.bottomMargin: 16
                    Layout.leftMargin: root.width < 900 ? 20 : 28
                    Layout.rightMargin: 12
                    spacing: 14
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.rightMargin: 16
                        Txt {
                            text: root.currentGroup.name
                            font.pixelSize: T.section
                            font.weight: Font.DemiBold
                            Layout.fillWidth: true
                        }
                        Txt {
                            objectName: "saveStatus"
                            visible: saved.running && root.section !== 4
                            text: bridge.demo ? qsTr("已应用到演示") : qsTr("已保存")
                            font.pixelSize: T.caption
                            color: T.positive
                            Timer { id: saved; interval: 1600 }
                            Connections {
                                target: bridge
                                function onSettingsSaved() { if (root.visible) saved.restart() }
                                function onSettingsChanged() { saved.stop() }
                            }
                        }
                    }
                    ScrollView {
                        id: scroll
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth
                        contentHeight: pane.implicitHeight
                        rightPadding: 16
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        ScrollBar.vertical.palette.mid: T.muted
                        Loader {
                            id: pane
                            width: scroll.availableWidth
                            sourceComponent: root.currentGroup.page
                            onLoaded: scroll.ScrollBar.vertical.position = 0
                        }
                    }
                }
            }
        }
    }

    Component { id: automation; SettingsAutomation {} }
    Component { id: champions; SettingsChampions {} }
    Component { id: power; SettingsPower {} }
    Component { id: appearance; SettingsAppearance {} }
    Component { id: license; SettingsLicense {} }
    Component { id: cache; SettingsCache {} }
    Component { id: client; SettingsClient {} }
}
