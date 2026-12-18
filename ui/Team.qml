// THESIS: Align each result to its player slot, preserving space between slots.
// OWN-WORLD: Smoke glass and celadon for the local player.
// STORY: Locate the player, read the rating and check the sample or failure.
// FIRST VIEWPORT: Title and score above win rate and KDA, centered at each anchor.
// FORM: Externally positioned, click-through strip fixed by the desktop contract.
// FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, and DESIGN.md
import QtQuick

Window {
    id: team

    property real step: 80

    objectName: "team"
    transientParent: null
    title: qsTr("队友战力")
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    color: "transparent"
    width: 240
    height: Math.ceil(68 + Math.max(0, players.count - 1) * step)

    Repeater {
        id: players

        model: bridge.team
        delegate: TeamRow {
            required property int index
            required property var modelData

            player: modelData
            width: team.width
            height: Math.min(64, Math.max(38, team.step - 3))
            y: 34 + index * team.step - height / 2
        }
    }
}
