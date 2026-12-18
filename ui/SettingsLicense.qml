import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    readonly property var info: bridge.licenseInfo
    readonly property string machine: info.machine ?? ""
    readonly property string expiry: info.expiry ?? ""
    readonly property string code: activation.text.trim()
    readonly property bool canActivate: !bridge.demo && !bridge.licenseBusy && !!machine && !!code
    property string error: ""
    spacing: 12

    Connections {
        target: bridge
        function onActivationFinished(ok, message) {
            root.error = ok ? "" : message
            if (ok) {
                activation.clear()
                activation.focus = false
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 6
        spacing: 10
        Glyph {
            name: "shield"
            size: 23
            color: root.info.trial ? T.blue : root.info.ok ? T.positive : T.warning
        }
        Txt {
            objectName: "licenseStatus"
            Layout.fillWidth: true
            text: root.info.trial ? qsTr("试用中 · 剩余 %1 天").arg(root.info.days) : root.info.status || qsTr("未激活")
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
            elide: Text.ElideNone
        }
        Txt {
            visible: root.expiry.length > 0
            text: root.expiry === "永久" ? qsTr("永久有效")
                  : root.info.trial ? qsTr("%1 试用到期").arg(root.expiry) : qsTr("有效期至 %1").arg(root.expiry)
            color: T.sub
            font.pixelSize: T.caption
        }
        Btn {
            visible: !bridge.demo && !root.info.ok
            text: bridge.licenseBusy ? qsTr("检查中…") : qsTr("重新检查")
            tone: "quiet"
            enabled: !bridge.licenseBusy
            implicitHeight: 32
            onClicked: bridge.send("recheck", 0)
        }
    }
    Txt {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        font.pixelSize: T.caption
        color: T.sub
        visible: !root.info.ok || root.info.trial
        text: bridge.demo ? qsTr("演示模式使用临时数据，不读取或写入设备授权。")
              : !root.machine ? (bridge.licenseBusy ? qsTr("正在读取本机信息…") : qsTr("设备信息不足，请确认系统管理服务可用后重新检查。"))
              : root.info.trial ? qsTr("首次使用可体验 7 天。到期后需激活才能启动脚本，设置和战绩仍可查看。")
              : qsTr("请把机器码发给授权方，收到激活码后在下方粘贴并确认。")
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        Layout.topMargin: 4
        Layout.bottomMargin: 4
        color: T.line
    }
    Txt { text: qsTr("本机机器码") }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        SettingsField {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            objectName: "machineId"
            readOnly: true
            text: root.machine
            font.family: root.machine ? "Consolas" : T.font
            font.pixelSize: root.machine && width < 480 ? Math.min(13, T.control) : T.control
            cursorPosition: 0
            placeholderText: qsTr("未获取到机器码")
            Accessible.name: qsTr("本机机器码")
        }
        Btn {
            text: qsTr("复制机器码")
            enabled: root.machine.length > 0
            onClicked: bridge.send("copy", root.machine)
        }
    }
    Txt {
        Layout.topMargin: 8
        text: qsTr("离线激活码")
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        SettingsField {
            id: activation
            objectName: "activationCode"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            readOnly: bridge.demo || bridge.licenseBusy
            placeholderText: qsTr("粘贴与本机机器码对应的激活码，按回车确认")
            Accessible.name: qsTr("离线激活码")
            onTextEdited: root.error = ""
            onAccepted: if (root.canActivate) bridge.send("activate", root.code)
        }
        Btn {
            objectName: "activateDevice"
            text: qsTr("激活此设备")
            tone: "primary"
            enabled: root.canActivate
            onClicked: bridge.send("activate", root.code)
        }
    }
    Txt {
        objectName: "activationError"
        Layout.fillWidth: true
        visible: !!root.error
        text: root.error
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        font.pixelSize: T.caption
        color: T.danger
    }
}
