import QtQuick

Rectangle {
    id: material
    property bool strong: false
    radius: 18
    color: T.panel
    gradient: Gradient {
        GradientStop { position: 0; color: !T.glass ? T.panel : material.strong ? (T.dark ? '#ec1d3348' : '#faffffff') : (T.dark ? '#ed18283b' : '#edffffff') }
        GradientStop { position: 1; color: !T.glass ? T.panel : (T.dark ? '#ee101d2d' : '#eaf4f9ff') }
    }
    border.color: T.glass ? T.tint(T.dark ? '#c2edff' : '#7198b8', strong ? .27 : .14) : T.line
    Rectangle {
        x: material.radius
        width: Math.max(0,material.width - material.radius*2)
        height: 1
        visible: T.glass
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: 'transparent' }
            GradientStop { position: .25; color: T.tint('white', material.strong ? .44 : .2) }
            GradientStop { position: 1; color: 'transparent' }
        }
    }
}
