import QtQuick
import QtQuick.Layouts

ColumnLayout {
    spacing: 0
    SettingsRow {
        label: qsTr("主题")
        Repeater {
            model: [
                {key: "system", label: qsTr("跟随系统")},
                {key: "light", label: qsTr("浅色")},
                {key: "dark", label: qsTr("深色")}
            ]
            delegate: Btn {
                required property var modelData
                text: modelData.label
                Accessible.selected: bridge.settings.theme === modelData.key
                tone: bridge.settings.theme === modelData.key ? "primary" : "quiet"
                onClicked: bridge.send("set", {key: "theme", value: modelData.key})
            }
        }
    }
    SettingsRow {
        label: qsTr("文字大小")
        hint: qsTr("正文 %1 像素，按系统缩放显示").arg(T.body)
        Repeater {
            model: [
                {key: "compact", label: qsTr("紧凑")},
                {key: "standard", label: qsTr("标准")},
                {key: "original", label: qsTr("原版")}
            ]
            delegate: Btn {
                required property var modelData
                objectName: "textSize_" + modelData.key
                text: modelData.label
                Accessible.selected: bridge.settings.text_size === modelData.key
                tone: bridge.settings.text_size === modelData.key ? "primary" : "quiet"
                onClicked: bridge.send("set", {key: "text_size", value: modelData.key})
            }
        }
    }
    SettingsRow {
        label: qsTr("液态玻璃")
        hint: qsTr("为面板和控件添加半透明质感")
        setting: "glass"
    }
    SettingsRow {
        label: qsTr("减少动态效果")
        hint: qsTr("减少界面过渡和背景动效")
        setting: "reduced_motion"
        separator: false
    }
}
