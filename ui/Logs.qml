pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: root

    readonly property var labels: ({"": qsTr("全部"), info: qsTr("信息"), warn: qsTr("警告"), error: qsTr("错误")})
    property string severity: ""
    readonly property string query: search.text.trim().toLowerCase()
    readonly property var records: bridge.logs
    readonly property var results: records.filter(item => (!severity || severity === item.level)
        && (!query || item.text.toLowerCase().includes(query) || item.time.includes(query)))

    function copyVisible() {
        const lines = results.map(item => `${item.time} [${labels[item.level]}] ${item.text}`)
        bridge.send("copy", lines.join("\n"))
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Txt {
                text: qsTr("运行日志")
                font.pixelSize: T.title
                font.weight: Font.DemiBold
            }
            Txt {
                Layout.fillWidth: true
                text: root.query || root.severity ? qsTr("%1 / %2 条").arg(root.results.length).arg(root.records.length)
                                                 : qsTr("%1 条").arg(root.records.length)
                color: T.sub
                font.pixelSize: T.control
            }
            Btn {
                text: root.query || root.severity ? qsTr("复制筛选结果") : qsTr("复制全部")
                glyph: "copy"
                enabled: root.results.length > 0
                onClicked: root.copyVisible()
            }
            SettingsConfirm {
                label: qsTr("清空全部")
                confirmLabel: qsTr("确认清空全部日志")
                enabled: root.records.length > 0
                onConfirmed: bridge.send("clearLogs", 0)
            }
        }
        Glass {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Repeater {
                        model: ["", "info", "warn", "error"]
                        delegate: Btn {
                            required property string modelData
                            text: root.labels[modelData]
                            tone: root.severity === modelData ? "primary" : "quiet"
                            Accessible.selected: root.severity === modelData
                            onClicked: root.severity = modelData
                        }
                    }
                    Item { Layout.fillWidth: true }
                    SettingsField {
                        id: search
                        Layout.preferredWidth: Math.min(320, root.width * 0.32)
                        leftPadding: 38
                        rightPadding: 38
                        placeholderText: qsTr("搜索时间或日志内容")
                        Accessible.name: placeholderText
                        Keys.onEscapePressed: clear()
                        Glyph {
                            name: "search"
                            size: 16
                            anchors.left: parent.left
                            anchors.leftMargin: 12
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Btn {
                            visible: search.text.length > 0
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            width: 36
                            leftPadding: 0
                            rightPadding: 0
                            glyph: "close"
                            tone: "quiet"
                            Accessible.name: qsTr("清除搜索")
                            onClicked: search.clear()
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: T.line
                }
                ListView {
                    id: logList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: root.results
                    clip: true
                    reuseItems: true
                    boundsBehavior: Flickable.StopAtBounds
                    activeFocusOnTab: true
                    ScrollBar.vertical: ScrollBar {
                        palette.mid: T.muted
                        onPressedChanged: if (!pressed) logList.rememberPosition()
                    }
                    delegate: LogsEntry {
                        width: logList.width - 12
                        levelLabel: root.labels[modelData.level]
                    }
                    property real readingPosition: 0
                    property bool following: true
                    function rememberPosition() {
                        following = atYEnd
                        readingPosition = contentY - originY
                    }
                    onMovementEnded: rememberPosition()
                    function restorePosition() {
                        if (following)
                            positionViewAtEnd()
                        else
                            contentY = originY + Math.min(readingPosition, Math.max(0, contentHeight - height))
                    }
                    onModelChanged: Qt.callLater(restorePosition)
                    onHeightChanged: if (following) Qt.callLater(restorePosition)
                    Keys.onPressed: event => {
                        if (event.key === Qt.Key_End) {
                            following = true
                            positionViewAtEnd()
                            event.accepted = true
                        } else if (event.key === Qt.Key_Home) {
                            positionViewAtBeginning()
                            rememberPosition()
                            event.accepted = true
                        }
                    }
                    ColumnLayout {
                        visible: logList.count === 0
                        anchors.centerIn: parent
                        spacing: 10
                        Glyph {
                            Layout.alignment: Qt.AlignHCenter
                            name: root.records.length ? "search" : "logs"
                            size: 30
                            color: T.muted
                        }
                        Txt {
                            Layout.alignment: Qt.AlignHCenter
                            text: root.records.length ? qsTr("没有匹配的日志") : qsTr("暂无运行日志")
                            color: T.sub
                        }
                        Btn {
                            Layout.alignment: Qt.AlignHCenter
                            visible: root.query.length > 0 || root.severity.length > 0
                            text: qsTr("重置筛选")
                            onClicked: {
                                root.severity = ""
                                search.clear()
                            }
                        }
                    }
                }
            }
        }
    }
}
