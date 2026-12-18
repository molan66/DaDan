import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 0
    SettingsRow {
        label: qsTr("自动选英雄")
        hint: qsTr("首次选人时尝试锁定偏好英雄；若当前不是管理员，开启后会提示并请求 UAC 重启")
        setting: "auto_select_champion"
    }
    SettingsRow {
        label: qsTr("自动换英雄")
        hint: qsTr("备选池中有偏好排名更高的英雄时自动更换")
        setting: "auto_pick_champion"
    }
    SettingsRow {
        label: qsTr("预输入选英雄")
        hint: qsTr("单击指定本局英雄，再次单击取消。关闭后单击直接换英雄。")
        setting: "auto_preinput_champion"
    }
    SettingsRow {
        label: qsTr("无偏好时选第一张卡")
        hint: qsTr("自动选英雄时，若偏好均不可用，仅从客户端明确提供的本轮卡片中选择")
        setting: "auto_pick_click_fallback"
    }
    SettingsRow {
        label: qsTr("前台点卡兜底")
        hint: qsTr("需同时开启自动选英雄；仅在支持的海克斯/大乱斗队列和本人未完成的选人回合尝试。客户端须在前台并符合 16:9 布局；会移动鼠标。")
        setting: "foreground_card_click"
    }
    SettingsRow {
        label: qsTr("英雄偏好")
        hint: qsTr("已设置 %1 位英雄").arg(bridge.settings.preferred_champions?.length ?? 0)
        separator: false
        Btn {
            text: qsTr("调整优先级")
            glyph: "heroes"
            onClicked: bridge.send("page", 1)
        }
    }
}
