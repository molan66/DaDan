import QtQuick

Rectangle {
    id: frame
    property int cid: 0
    property string url: ''
    property int size: 40
    readonly property bool loaded: photo.status === Image.Ready
    readonly property string imageSource: frame.url ||
                                         (frame.cid > 0 ? bridge.heroIcons[frame.cid] || '' : '')
    objectName: 'portrait'
    implicitWidth: size
    implicitHeight: size
    color: T.surface
    radius: 9
    clip: true
    Image {
        id: photo
        anchors.fill: parent
        asynchronous: !frame.imageSource.startsWith('file:')
        sourceSize: Qt.size(frame.size*2, frame.size*2)
        fillMode: Image.PreserveAspectCrop
        source: frame.imageSource
        layer.enabled: frame.radius > 0 && status === Image.Ready && GraphicsInfo.api !== GraphicsInfo.Software
        layer.effect: ShaderEffect {
            property variant source
            property real corner: frame.radius / Math.max(1,frame.size)
            fragmentShader: 'art/round.frag.qsb'
        }
    }
    Glyph { anchors.centerIn: parent; visible: photo.status !== Image.Ready; name: 'heroes'; size: Math.round(frame.size*.54) }
    Rectangle { anchors.fill: parent; radius: frame.radius; color: 'transparent'; border.color: '#33ffffff' }
}
