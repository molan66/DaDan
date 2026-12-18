pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Item {
    id: strip
    required property string title
    required property int size
    required property int slots
    required property var dataSet
    required property bool header
    property bool augment: false
    implicitWidth: (size + 3) * slots - 3
    implicitHeight: Math.max(size, 20)
    Txt {
        anchors.fill: parent
        visible: strip.header
        text: strip.title
        font.pixelSize: T.caption
        color: T.muted
        horizontalAlignment: Text.AlignHCenter
    }
    Row {
        anchors.centerIn: parent
        spacing: 3
        Repeater {
            model: strip.header || !strip.visible ? 0 : strip.slots
            delegate: Rectangle {
                id: cell
                required property int index
                readonly property var entry: strip.dataSet[index]
                readonly property string rarity: String(entry?.rarity ?? "").toLowerCase()
                readonly property bool occupied: !!entry?.id
                readonly property string name: !occupied ? "" : entry.name || qsTr("%1 %2").arg(strip.title).arg(entry.id)
                readonly property color rarityColor: /gold|金/.test(rarity) ? T.warning : /prism|彩|棱/.test(rarity) ? T.accent : T.sub
                width: strip.size
                height: width
                radius: strip.augment ? 6 : 4
                color: !occupied ? T.tint(T.line, 0.5) : strip.augment ? Qt.darker(T.surface, T.dark ? 1.1 : 2.7) : T.surface
                border.width: occupied && strip.augment ? 1 : 0
                border.color: rarityColor
                Accessible.role: Accessible.Graphic
                Accessible.ignored: !occupied
                Accessible.name: name
                Image {
                    id: image
                    anchors.fill: parent
                    anchors.margins: strip.augment ? 2 : 0
                    source: cell.entry?.icon || ""
                    asynchronous: true
                    sourceSize: Qt.size(strip.size * 2, strip.size * 2)
                    fillMode: Image.PreserveAspectFit
                }
                Txt {
                    anchors.centerIn: parent
                    visible: cell.occupied && image.status !== Image.Ready
                    text: cell.name.slice(0, 1)
                    font.pixelSize: T.caption
                    color: strip.augment && !T.dark ? T.panel : T.sub
                }
                HoverHandler {
                    id: hover
                }
                ToolTip.visible: hover.hovered && occupied
                ToolTip.delay: 200
                ToolTip.text: strip.augment && rarity ? qsTr("%1 · %2").arg(name).arg(entry.rarity) : name
            }
        }
    }
}
