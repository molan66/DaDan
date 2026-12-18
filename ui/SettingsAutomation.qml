import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 0

    Repeater {
        model: [
            {key: "auto_queue", label: qsTr("自动匹配"), hint: qsTr("准备就绪后开始寻找对局"), limit: 30},
            {key: "auto_accept", label: qsTr("自动接受"), hint: qsTr("找到对局后确认进入"), limit: 15},
            {key: "auto_play_again", label: qsTr("自动返回房间"), hint: qsTr("结算后选择再来一局"), limit: 30},
            {key: "auto_start_on_connect", label: qsTr("连接后自动启动"), hint: qsTr("连接到客户端后启动自动化"), limit: 120}
        ]
        delegate: SettingsRow {
            id: row
            required property var modelData
            label: modelData.label
            hint: modelData.hint
            setting: modelData.key

            Txt {
                text: qsTr("延时")
                font.pixelSize: T.caption
                color: T.sub
            }
            SettingsNumber {
                setting: row.setting + "_delay"
                to: row.modelData.limit
                Accessible.name: qsTr("%1延时（秒）").arg(row.label)
            }
            Txt {
                text: qsTr("秒")
                font.pixelSize: T.caption
                color: T.sub
            }
        }
    }
    SettingsRow {
        label: qsTr("自动点赞")
        hint: qsTr("对局结束后为队友点赞")
        setting: "auto_honor"
        separator: false
    }
}
