import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Glass {
    id: recent
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 17; spacing: 4
        RowLayout {
            Layout.fillWidth: true
            Txt { text: qsTr('近期战绩'); font.pixelSize: T.cardTitle; font.weight: Font.DemiBold }
            Txt { text: bridge.record; color: T.muted; font.pixelSize: T.caption; Layout.fillWidth:true; Layout.leftMargin:8 }
            Btn { text:qsTr('查看全部'); tone:'quiet'; implicitHeight:30; font.pixelSize: T.caption; rightPadding:6; onClicked:bridge.send('page',2) }
        }
        ListView {
            id: history
            Layout.fillWidth:true; Layout.fillHeight:true; clip:true
            model: bridge.matches
            readonly property int rows: Math.max(2,Math.floor(height/54))
            delegate: Button {
                id: match
                required property var modelData
                width: history.width; height: history.height/history.rows; padding: 0
                Accessible.name: qsTr('查看 %1 的对局').arg(bridge.hero(modelData.champion).name)
                background: Rectangle {
                    color: match.hovered || match.visualFocus ? T.surface : 'transparent'; radius: 9
                    Rectangle { anchors.top:parent.top; width: parent.width; height: 1; color:T.tint(T.line,.65) }
                }
                contentItem: RowLayout {
                    spacing: 11
                    Item { implicitWidth: 1 }
                    Portrait { cid:match.modelData.champion; size:38 }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Txt { text: bridge.hero(match.modelData.champion).name; font.weight: Font.Medium; Layout.fillWidth: true }
                        Txt { text: match.modelData.mode; font.pixelSize: 12; color: T.muted; Layout.fillWidth:true }
                    }
                    Txt { text: [match.modelData.k,match.modelData.d,match.modelData.a].join(' / '); Layout.preferredWidth:100; font.family:'Segoe UI'; font.weight: Font.DemiBold }
                    Txt { text: match.modelData.duration; Layout.preferredWidth: 56; color: T.muted; font.pixelSize: T.caption }
                    Txt { text: match.modelData.win ? qsTr('胜利') : qsTr('失败'); color: match.modelData.win ? T.positive : T.danger; font.pixelSize: T.control }
                    Glyph { name:'next'; size:16; color:T.muted }
                }
                onClicked: { bridge.send('page',2); bridge.send('detail',modelData.id) }
            }
            ColumnLayout {
                visible: history.count===0; anchors.centerIn: parent; spacing: 12
                Glyph { name:'history'; size: 35; Layout.alignment:Qt.AlignHCenter; color:T.muted }
                Txt { text: bridge.busy ? qsTr('正在读取近期对局…') : !bridge.live.connected ? qsTr('登录后可查看近期对局') : bridge.historyHint; color:T.sub; font.pixelSize: T.control; Layout.alignment:Qt.AlignHCenter }
                Btn { visible: bridge.live.connected && !bridge.busy; text: qsTr('刷新战绩'); glyph:'refresh'; Layout.alignment:Qt.AlignHCenter; onClicked: bridge.send('refresh',0) }
            }
        }
    }
}
