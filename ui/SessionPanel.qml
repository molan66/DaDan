import QtQuick
import QtQuick.Layouts

Glass {
    id: panel
    readonly property var state: bridge.live
    readonly property bool locked: !bridge.demo && !bridge.licenseInfo.ok && !state.running
    readonly property bool showActivation: locked && bridge.settings.agreement_accepted && !bridge.licenseBusy
    readonly property bool gpu: GraphicsInfo.api !== GraphicsInfo.Software
    strong: true
    radius: 22
    Image {
        id: art
        visible: !panel.gpu
        anchors.fill: parent
        source: T.dark ? 'art/abyss.webp' : 'art/polar.webp'
        sourceSize: Qt.size(1460,660)
        fillMode: Image.Stretch
    }
    ShaderEffect {
        anchors.fill: parent
        visible: panel.gpu
        property variant source: art
        property vector2d dimensions: Qt.vector2d(width,height)
        property real radius: panel.radius
        property real shift: T.motion && hover.hovered ? hover.point.position.x / width * 2 - 1 : 0
        property real amount: T.glass ? 1 : 0
        fragmentShader: 'art/lens.frag.qsb'
        Behavior on shift { NumberAnimation { duration: 230; easing.type: Easing.OutCubic } }
    }
    HoverHandler { id: hover }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: panel.height > 211 ? 27 : 20; spacing: 5
        RowLayout {
            Portrait { visible: panel.state.current>0; size: 43; cid: panel.state.current || 0 }
            Txt {
                text: panel.state.paused ? qsTr('匹配已暂停') : panel.state.phaseName
                font.pixelSize: panel.width > 550 ? T.headline : (T.original ? 27 : T.title + 2); font.weight: Font.Bold
                Layout.maximumWidth: panel.width*.57
            }
        }
        Txt {
            text: panel.showActivation ? bridge.licenseInfo.status
                  : panel.state.connectionIssue ? panel.state.notice : panel.state.countdown || (panel.state.running ? qsTr('运行中   %1').arg(panel.state.elapsed) : panel.state.connected ? qsTr('脚本未启动') : qsTr('登录客户端后自动连接'))
            font.pixelSize: T.body; color: panel.showActivation ? T.warning : T.sub; Layout.maximumWidth: panel.width*.72
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            spacing: 10
            Btn {
                objectName:'mainStart'
                text: panel.state.paused ? qsTr('继续匹配') : panel.state.running ? qsTr('停止脚本') : qsTr('启动脚本')
                glyph: panel.state.running && !panel.state.paused ? 'stop' : 'play'
                tone: panel.locked ? 'normal' : 'primary'; implicitHeight: 43; leftPadding: 21; rightPadding: 21
                enabled: !panel.state.stopping && !panel.locked
                onClicked: bridge.send(panel.state.paused ? 'resume' : panel.state.running ? 'stop' : 'start',0)
            }
            Btn {
                objectName: 'openActivation'
                visible: panel.showActivation
                text: qsTr('去激活')
                glyph: 'shield'; tone: 'primary'; implicitHeight: 43
                onClicked: bridge.send('license',0)
            }
            Btn {
                objectName: 'clientAction'
                text: panel.state.connected ? qsTr('查看小窗') : panel.state.connectionIssue ? qsTr('连接设置') : qsTr('启动 LOL'); implicitHeight: 43
                glyph: panel.state.connected ? 'window' : panel.state.connectionIssue ? 'settings' : 'arrow'
                onClicked: panel.state.connectionIssue ? bridge.send('section',6) : bridge.send(panel.state.connected ? 'mini' : 'launch',0)
            }
        }
        Txt { text: panel.state.mode || qsTr('英雄联盟 · 国服'); color: T.sub; font.pixelSize: T.caption; Layout.topMargin:7; Layout.maximumWidth: panel.width*.6 }
    }
}
