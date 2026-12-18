import QtQuick

Text {
    color: T.text
    font.family: T.font
    font.pixelSize: T.body
    elide: Text.ElideRight
    textFormat: Text.PlainText
    verticalAlignment: Text.AlignVCenter
    renderType: Text.NativeRendering
}
