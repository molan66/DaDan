pragma Singleton
import QtQuick

QtObject {
    readonly property bool dark: bridge.settings.theme === 'system' ? Qt.styleHints.colorScheme !== Qt.Light : bridge.settings.theme !== 'light'
    readonly property bool motion: !bridge.settings.reduced_motion
    readonly property bool glass: bridge.settings.glass !== false
    readonly property color bg: dark ? '#0c1421' : '#e9f0f7'
    readonly property color panel: dark ? '#142131' : '#f9fcff'
    readonly property color surface: dark ? '#203348' : '#e5edf6'
    readonly property color hover: dark ? '#29445a' : '#d5e6f3'
    readonly property color line: dark ? '#304259' : '#c7d7e5'
    readonly property color text: dark ? '#eff7ff' : '#12233a'
    readonly property color sub: dark ? '#bdd0e3' : '#3c546c'
    readonly property color muted: dark ? '#98b0c6' : '#4d657e'
    readonly property color accent: dark ? '#79e3ef' : '#006c80'
    readonly property color accentInk: dark ? '#052935' : '#ffffff'
    readonly property color danger: dark ? '#ff929a' : '#b6253d'
    readonly property color warning: dark ? '#f4c477' : '#8c5000'
    readonly property color blue: dark ? '#83baff' : '#135abd'
    readonly property color positive: dark ? '#68e1b1' : '#096d52'
    readonly property string font: 'Microsoft YaHei UI'
    // Logical pixels. Leave small metadata at 12 px even in compact mode.
    readonly property bool compact: bridge.settings.text_size === 'compact'
    readonly property bool original: bridge.settings.text_size === 'original'
    readonly property int caption: compact ? 12 : 13
    readonly property int control: compact ? 13 : 14
    readonly property int body: original ? 15 : control
    readonly property int emphasis: original ? 16 : compact ? 14 : 15
    readonly property int cardTitle: original ? 17 : compact ? 15 : 16
    readonly property int section: original ? 18 : compact ? 15 : 16
    readonly property int dialogTitle: original ? 21 : compact ? 18 : 20
    readonly property int title: original ? 24 : compact ? 20 : 22
    readonly property int headline: original ? 32 : compact ? 26 : 28
    function tint(c: color, a: real): color { return Qt.rgba(c.r, c.g, c.b, a) }
}
