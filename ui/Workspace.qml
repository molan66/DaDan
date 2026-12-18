import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: desk
    required property var host
    // Labels and empty space do not receive focus in Qt Quick. Commit before
    // delivering the same press to its destination (including the +/- buttons).
    MouseArea {
        anchors.fill: parent
        z: 10
        enabled: desk.host.activeFocusItem?.parent instanceof SettingsNumber
        onPressed: mouse => {
            mouse.accepted = false
            const field = desk.host.activeFocusItem
            if (!field.contains(field.mapFromItem(desk, mouse.x, mouse.y)))
                field.parent.focus = false
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: T.dark ? '#152841' : '#daeaf8' }
            GradientStop { position: .75; color: T.bg }
        }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Navigation { host: desk.host; Layout.fillWidth: true; Layout.preferredHeight: 70 }
        StackLayout {
            id: pages
            currentIndex: bridge.page
            Layout.fillHeight: true; Layout.fillWidth: true
            Layout.leftMargin: 28; Layout.rightMargin: 28
            Layout.topMargin: 19; Layout.bottomMargin: 15
            Home {}
            Loader { id: heroesPage; active: false; source: 'Heroes.qml' }
            Loader { id: historyPage; active: false; source: 'History.qml' }
            Loader {
                id: settings
                active: false
                source: 'Settings.qml'
                onLoaded: if (desk.target >= 0) item.section = desk.target
            }
            Loader { active: bridge.page === 4; source: 'Logs.qml' }
        }
        Footer { Layout.fillWidth: true; Layout.preferredHeight: 42 }
    }
    property int target: -1
    Connections {
        target: bridge
        function onPageChanged() {
            if (bridge.page === 1) heroesPage.active = true
            if (bridge.page === 2) historyPage.active = true
            if (bridge.page === 3) settings.active = true
        }
        function onSectionRequested(index) {
            desk.target = index
            if (settings.status === Loader.Ready) settings.item.section = index
        }
        function onToast(message) { toastText.text = message; toast.open(); dismiss.restart() }
        function onConfirmStop() { confirm.open() }
    }
    Popup {
        id: toast
        anchors.centerIn: Overlay.overlay
        width: Math.min(desk.width-64, Math.max(230,toastText.implicitWidth+48))
        padding: 17
        focus: false
        background: Rectangle { radius: 13; color: T.surface; border.color: T.line }
        contentItem: Txt { id: toastText; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
        Timer { id: dismiss; interval: 2900; onTriggered: toast.close() }
    }
    Popup {
        id: confirm
        anchors.centerIn: Overlay.overlay
        width: 410; padding: 24; modal: true; focus: true
        background: Glass { strong: true }
        contentItem: ColumnLayout {
            spacing: 16
            Txt { text: qsTr('关闭英雄联盟并停止脚本？'); font.pixelSize: T.dialogTitle; font.bold: true }
            Txt { text: qsTr('将请求客户端退出。你的偏好和自动化设置会保留。'); color: T.sub; Layout.fillWidth: true; wrapMode: Text.Wrap }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                Btn { text: qsTr('取消'); onClicked: confirm.close() }
                Btn { text: qsTr('全部停止'); tone: 'danger'; onClicked: { confirm.close(); bridge.send('stopAll',0) } }
            }
        }
    }
    Loader { active: !bridge.settings.agreement_accepted; source: 'Agreement.qml' }
    Repeater {
        model: [Qt.LeftEdge,Qt.RightEdge,Qt.TopEdge,Qt.BottomEdge,Qt.BottomEdge|Qt.RightEdge,Qt.BottomEdge|Qt.LeftEdge,Qt.TopEdge|Qt.LeftEdge,Qt.TopEdge|Qt.RightEdge]
        delegate: MouseArea {
            required property int modelData
            required property int index
            enabled: desk.host.visibility !== Window.Maximized
            x: modelData & Qt.RightEdge ? desk.width-width : 0
            y: modelData & Qt.BottomEdge ? desk.height-height : 0
            width: index >= 4 ? 9 : index < 2 ? 5 : desk.width
            height: index >= 4 ? 9 : index < 2 ? desk.height : 5
            cursorShape: index < 2 ? Qt.SizeHorCursor : index < 4 ? Qt.SizeVerCursor : index === 4 || index === 6 ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor
            onPressed: desk.host.startSystemResize(modelData)
        }
    }
}
