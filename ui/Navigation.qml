import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: nav
    required property var host
    function maximize() { if (host.visibility === Window.Maximized) host.showNormal(); else host.showMaximized() }
    MouseArea { anchors.fill: parent; onPressed: nav.host.startSystemMove(); onDoubleClicked: nav.maximize() }
    Rectangle { width: parent.width; height: 1; anchors.bottom: parent.bottom; color: T.tint(T.line,.7) }
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 25; anchors.rightMargin: 12
        spacing: 5
        Image { source: 'art/brand.png'; sourceSize: Qt.size(76,76); Layout.preferredWidth: 38; Layout.preferredHeight: 38; Accessible.ignored: true }
        Txt { text: qsTr('大蛋小助手'); font.pixelSize: T.section; font.weight: Font.DemiBold; Layout.leftMargin: 3; Layout.rightMargin: nav.width > 970 ? 44 : 18 }
        Repeater {
            model: [qsTr('控制台'), qsTr('英雄'), qsTr('战绩'), qsTr('设置'), qsTr('日志')]
            delegate: Button {
                id: tab
                required property string modelData
                required property int index
                readonly property bool selected: bridge.page === index
                objectName: 'nav' + index
                Layout.preferredHeight: 39; Layout.preferredWidth: (index ? 78 : 92) + (nav.width>970 ? 10 : 0)
                text: modelData
                icon.source: 'art/' + ['home','heroes','history','settings','logs'][index] + '.svg'
                icon.width: 17; icon.height: 17; icon.color: selected ? T.accent : hovered ? T.text : T.sub
                spacing: 7
                palette.buttonText: selected ? T.accent : hovered ? T.text : T.sub
                font.pixelSize: T.body
                font.weight: selected ? Font.DemiBold : Font.Normal
                background: Rectangle {
                    radius: 11
                    color: tab.selected ? T.tint(T.accent, .115) : tab.hovered ? T.surface : 'transparent'
                    border.color: tab.visualFocus ? T.blue : tab.selected ? T.tint(T.accent,.22) : 'transparent'
                }
                onClicked: bridge.send('page',index)
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
        Item { Layout.fillWidth: true }
        Txt { text: qsTr('离线演示'); visible: bridge.demo; color: T.warning; font.pixelSize: T.caption; Layout.rightMargin: 8 }
        Repeater {
            model: ['minus','maximize','close']
            delegate: Btn {
                required property int index
                required property string modelData
                Layout.preferredWidth: 36; Layout.preferredHeight: 34; padding: 0; leftPadding: 0; rightPadding: 0
                glyph: modelData; tone: index === 2 && hovered ? 'danger' : 'quiet'
                Accessible.name: [qsTr('最小化'),qsTr('最大化或还原'),qsTr('收起到托盘')][index]
                ToolTip.visible: hovered; ToolTip.text: Accessible.name; ToolTip.delay: 600
                onClicked: index === 0 ? nav.host.showMinimized() : index === 1 ? nav.maximize() : bridge.send('tray',0)
            }
        }
    }
}
