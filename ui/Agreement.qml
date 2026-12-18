import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Popup {
    id: agreement
    objectName: "firstAgreement"
    width: 534; padding: 30; anchors.centerIn: Overlay.overlay
    modal: true; focus: true; closePolicy: Popup.NoAutoClose
    Component.onCompleted: open()
    property int seconds: 30
    Timer { interval: 1000; running: agreement.seconds > 0 && agreement.visible; repeat: true; onTriggered: agreement.seconds-- }
    background: Glass { strong: true }
    contentItem: ColumnLayout {
        spacing: 18
        Txt { text: qsTr('使用大蛋小助手之前'); font.bold: true; font.pixelSize: T.title }
        Txt {
            Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.55; color: T.sub
            text: qsTr('大蛋小助手是第三方工具，与游戏运营方无隶属关系。使用自动化可能导致账号受限或封禁。请先确认游戏服务条款允许使用。\n\n同意后，助手会连接本机已登录的客户端，读取阶段、资料和战绩。脚本会按开关执行匹配、确认和选人等操作，可随时停止。请检查自动启动和聊天开关。\n\n新用户首次同意后可试用 7 天，到期需激活才能启动脚本。设备信息仅用于本机离线校验。试用和激活状态保存在本地文件与当前用户注册表中。')
        }
        RowLayout {
            Layout.fillWidth: true
            Btn { text: qsTr('退出'); tone: 'quiet'; onClicked: bridge.send('exit',0) }
            Item { Layout.fillWidth: true }
            Btn {
                objectName: "acceptAgreement"
                enabled: agreement.seconds <= 0; tone: enabled ? 'primary' : 'normal'
                opacity: enabled ? 1 : 0.85
                text: enabled ? qsTr('我已阅读并同意') : qsTr('请阅读 %1 秒').arg(agreement.seconds)
                onClicked: bridge.send('set',{key:'agreement_accepted',value:true})
            }
        }
    }
}
