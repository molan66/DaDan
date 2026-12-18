import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    id: card
    readonly property var info: bridge.profile
    ColumnLayout {
        anchors.fill: parent; anchors.margins: card.height < 156 ? 13 : 19; spacing: 7
        Item {
            id: profileAction
            objectName: 'accountProfileAction'
            Layout.fillWidth: true; Layout.preferredHeight: 48
            activeFocusOnTab: !!card.info.name
            Accessible.role: Accessible.Button
            Accessible.name: card.info.name ? qsTr('%1，打开召唤师详情').arg(card.info.name) : qsTr('等待召唤师登录')
            Accessible.description: qsTr('点击头像或召唤师名称查看详情')
            Accessible.onPressAction: if (card.info.name) details.open()
            RowLayout {
                anchors.fill: parent; spacing: 12
                Portrait { size: 48; radius: 24; url:card.info.avatar || '' }
                ColumnLayout {
                    spacing: 2; Layout.fillWidth:true
                    Txt { text: card.info.name || qsTr('等待登录'); font.weight:Font.DemiBold; font.pixelSize: T.cardTitle; Layout.fillWidth:true }
                    Txt { text: card.info.name ? qsTr('等级 %1   ·   荣誉 %2').arg(card.info.level).arg(card.info.honor) : qsTr('账号信息将在连接后同步'); font.pixelSize:12; color:T.muted; Layout.fillWidth:true }
                }
            }
            Rectangle {
                anchors.fill: parent; z: -1; radius: 10
                color: pointer.containsMouse ? T.hover : 'transparent'
                border.width: profileAction.activeFocus ? 1 : 0
                border.color: T.accent
            }
            MouseArea {
                id: pointer
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton
                enabled: !!card.info.name
                hoverEnabled: true
                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: details.open()
            }
            Keys.onReturnPressed: if (card.info.name) details.open()
            Keys.onSpacePressed: if (card.info.name) details.open()
        }
        Rectangle { Layout.fillWidth:true; implicitHeight:1; color:T.line }
        RowLayout {
            Layout.fillWidth:true
            Repeater {
                model: [qsTr('单双排'),qsTr('灵活组排')]
                delegate: ColumnLayout {
                    required property int index
                    required property string modelData
                    Layout.fillWidth:true; Layout.preferredWidth:1; spacing:3
                    Txt { text:modelData; font.pixelSize: T.caption; color:T.muted }
                    Txt { text:(index ? card.info.flex : card.info.solo) || '—'; Layout.fillWidth:true; font.weight:Font.DemiBold }
                }
            }
        }
        RowLayout {
            visible:card.height>170; Layout.fillWidth:true
            Txt { text:qsTr('本次运行'); color:T.muted; font.pixelSize: T.caption }
            Item { Layout.fillWidth:true }
            Txt { text:bridge.live.elapsed; font.family:'Segoe UI'; color:T.sub; font.pixelSize: T.control }
            Txt { text:qsTr('%1 胜 %2 负').arg(bridge.live.wins).arg(bridge.live.losses); font.pixelSize: T.caption; color:T.sub; Layout.leftMargin:6 }
        }
    }
    Popup {
        id: details
        objectName: 'accountDetails'
        anchors.centerIn: Overlay.overlay; padding:25; width:430; focus:true; modal:true
        background: Glass { strong:true; opacity:T.glass ? .90 : 1 }
        contentItem: ColumnLayout {
            spacing:15
            RowLayout {
                Portrait { url:card.info.avatar || ''; size:50; radius:25 }
                Txt { text:card.info.name || ''; font.bold:true; font.pixelSize: T.dialogTitle - 1; Layout.fillWidth:true }
                Btn { glyph:'close'; tone:'quiet'; Accessible.name:qsTr('关闭'); onClicked:details.close() }
            }
            Repeater {
                model:card.info.rows || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth:true
                    Txt { text:modelData.label; color:T.muted; Layout.fillWidth:true }
                    Txt { text:modelData.value }
                }
            }
            Txt { text:qsTr('熟练度最高的英雄'); color:T.sub }
            RowLayout {
                Repeater {
                    model:card.info.mastery || []
                    delegate: RowLayout {
                        required property var modelData
                        Portrait { cid:modelData.champion_id; size:36 }
                        Txt { text:qsTr('等级 %1').arg(modelData.level); font.pixelSize: T.caption; Layout.rightMargin:16 }
                    }
                }
            }
        }
    }
}
