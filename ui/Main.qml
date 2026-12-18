// THESIS: current operation, controls and quiet data share one desktop.
// OWN-WORLD: optical lens, navy ceramic surfaces, aligned tables and cyan controls.
// STORY: check connection, choose preferences, run and monitor in the compact window.
// FIRST VIEWPORT: status left, account and switches right, recent matches below.
// FORM: instrument panel 3, dd151269. FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, and DESIGN.md
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {
    id: main
    objectName: 'main'
    visible: true
    title: qsTr('大蛋小助手')
    width: 1060; height: 718
    minimumWidth: 860; minimumHeight: 590
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint | Qt.WindowSystemMenuHint
    color: T.bg
    font.family: T.font
    font.pixelSize: T.body
    onClosing: (ev) => { ev.accepted = false; bridge.send('tray', 0) }
    Workspace { anchors.fill: parent; host: main }
    Mini { visible: false }
    Team { visible: false }
}
