import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 0
    SettingsRow {
        label: qsTr("显示战力浮层")
        hint: qsTr("在独立浮层中查看队友战力")
        setting: "team_power_panel"
    }
    SettingsRow {
        label: qsTr("自动发送至聊天框")
        hint: qsTr("将本局队友战力合并为一条消息，每局发送一次")
        setting: "team_power_post_chat"
    }
    SettingsRow {
        label: qsTr("查询场次")
        hint: qsTr("每人查询最近 5 到 50 场对局，每次调整 5 场")
        separator: false
        SettingsNumber {
            setting: "team_power_fetch_count"
            from: 5
            to: 50
            stepSize: 5
            value: bridge.settings.team_power_fetch_count ?? 20
            Accessible.name: qsTr("战力查询场次")
        }
        Txt {
            text: qsTr("场")
            color: T.sub
        }
    }
}
