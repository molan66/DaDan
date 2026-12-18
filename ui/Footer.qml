import QtQuick
import QtQuick.Layouts

Item {
    Rectangle { height: 1; width: parent.width; color: T.line; opacity: .65 }
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 28; anchors.rightMargin: 20; spacing: 9
        Rectangle { width: 8; height: 8; radius: 4; color: bridge.live.connected ? T.positive : T.muted }
        Txt { text: bridge.live.connected ? qsTr('已连接') : qsTr('未连接'); color: T.sub; font.pixelSize: T.caption }
        Rectangle { width: 1; height: 14; color: T.line; Layout.leftMargin: 6; Layout.rightMargin: 6 }
        Txt { Layout.fillWidth: true; text: bridge.live.notice || bridge.live.phaseName; color: T.muted; font.pixelSize: T.caption }
        Btn {
            readonly property var info: bridge.licenseInfo
            text: !bridge.settings.agreement_accepted ? qsTr('首次使用')
                  : info.trial ? qsTr('试用剩余 %1 天').arg(info.days)
                  : info.ok || bridge.demo ? info.status
                  : bridge.licenseBusy ? qsTr('授权检查中') : qsTr('需要激活')
            glyph: 'shield'; tone: 'quiet'; font.pixelSize: T.caption; implicitHeight: 29
            onClicked: bridge.send('section',4)
        }
        Txt { text: qsTr('v%1').arg(bridge.appVersion); color: T.muted; font.pixelSize: 12 }
    }
}
