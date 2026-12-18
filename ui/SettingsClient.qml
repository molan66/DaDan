import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 0
    SettingsRow {
        label: qsTr("本机连接")
        hint: bridge.live.connected ? qsTr("已连接客户端") : bridge.live.notice
        Btn {
            text: qsTr("查看日志")
            onClicked: bridge.send("page", 4)
        }
    }
    SettingsRow {
        label: qsTr("连接后隐藏主界面并显示小窗")
        hint: qsTr("确认连接客户端后等待设定秒数，再切换到小窗；不影响自动化启动")
        setting: "lol_launch_to_overlay"
        Txt { text: qsTr("延时"); font.pixelSize: T.caption; color: T.sub }
        SettingsNumber {
            setting: "lol_launch_to_overlay_delay"
            to: 120
            Accessible.name: qsTr("连接后切换小窗延时（秒）")
        }
        Txt { text: qsTr("秒"); font.pixelSize: T.caption; color: T.sub }
    }
    SettingsRow {
        label: qsTr("游戏目录")
        hint: bridge.settings.game_dir || qsTr("自动识别当前客户端安装目录")
        Btn {
            visible: !!bridge.settings.game_dir
            text: qsTr("恢复自动")
            onClicked: bridge.send("set", {key: "game_dir", value: ""})
        }
        Btn {
            text: qsTr("浏览目录")
            onClicked: bridge.send("chooseDir", 0)
        }
    }
    SettingsRow {
        label: qsTr("启动程序")
        hint: bridge.settings.launcher || qsTr("自动查找登录器")
        separator: false
        Btn {
            visible: !!bridge.settings.launcher
            text: qsTr("恢复自动")
            onClicked: bridge.send("set", {key: "launcher", value: ""})
        }
        Btn {
            text: qsTr("浏览文件")
            onClicked: bridge.send("chooseLauncher", 0)
        }
    }
}
