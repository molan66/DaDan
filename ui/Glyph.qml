import QtQuick
import QtQuick.Controls.Basic

Item {
    id: root
    property string name: 'info'
    property int size: 18
    implicitWidth: size
    implicitHeight: size
    property color color: T.sub
    Accessible.ignored: true
    Button {
        anchors.fill: parent
        padding: 0
        background: null
        enabled: false
        focusPolicy: Qt.NoFocus
        Accessible.ignored: true
        icon.source: 'art/' + root.name + '.svg'
        icon.color: root.color
        icon.width: root.size
        icon.height: root.size
    }
}
