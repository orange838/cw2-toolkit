import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RinUI

/*!
    浮窗固定右上角 —— 设置面板。

    契约（由 qml/settings.qml 的 Loader 注入）：
    - host:     插件壳（main.Plugin），通过 host.moduleDataJson / moduleCallJson 通信；
    - moduleId: 本模块 id。

    副作用：只读面板（每秒 refresh 一次显示状态）；点「保存设置」写插件配置，
    点「立即归位」让模块马上把浮窗挪回右上角。面板关闭后随 Loader 一起销毁。
*/
ColumnLayout {
    id: panel
    implicitWidth: 560
    spacing: 12

    property var host: null
    property string moduleId: ""
    property var st: ({})
    property string statusText: ""

    readonly property int cardRadius: 12
    readonly property color secondaryColor: Theme.currentTheme.colors.textSecondaryColor

    // host / moduleId 由 settings.qml 的 Loader 依次注入
    onHostChanged: panel.refresh()
    onModuleIdChanged: if (panel.host) panel.refresh()
    Component.onCompleted: panel.refresh()

    Timer {
        id: statusTimer
        interval: 1000
        repeat: true
        running: true
        onTriggered: panel.call("refresh")
    }

    function applyState(data) {
        if (!data)
            return
        panel.st = data
        if (!marginSpin.activeFocus)
            marginSpin.value = data.margin
        if (!settleSpin.activeFocus)
            settleSpin.value = data.settleMs
    }

    function call(method, args) {
        if (!panel.host || !panel.moduleId)
            return
        var raw = "{}"
        try {
            raw = panel.host.moduleCallJson(panel.moduleId, method, JSON.stringify(args || {})) || "{}"
        } catch (e) {
            raw = "{}"
        }
        var res = ({})
        try {
            res = JSON.parse(raw)
        } catch (e) {
            res = ({})
        }
        if (res.ok) {
            panel.statusText = ""
            panel.applyState(res.data)
        } else {
            panel.statusText = (res.error || qsTr("操作失败"))
        }
    }

    function refresh() {
        panel.call("refresh")
    }

    function saveOptions() {
        panel.call("setOptions", {
            "margin": marginSpin.value,
            "settleMs": settleSpin.value
        })
    }

    // ── 说明 ───────────────────────────────────────────────
    Frame {
        Layout.fillWidth: true
        radius: panel.cardRadius
        padding: 16

        ColumnLayout {
            width: parent.width
            spacing: 6

            RowLayout {
                spacing: 10

                Icon {
                    name: "ic_fluent_location_20_regular"
                    size: 24
                }

                Text {
                    text: qsTr("把浮窗钉在屏幕右上角")
                    typography: Typography.BodyStrong
                }
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("本功能只管「浮窗」：通知把浮窗撑宽、或手动拖动之后，等位置稳定下来就会自动拉回右上角（通知显示期间不动，通知结束后再拉回）。普通模式和迷你模式由 CW2 自带锚点定位，不受影响。")
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }
        }
    }

    // ── 边距 ───────────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_resize_20_regular"
        title: qsTr("离屏幕边缘的距离")

        RowLayout {
            spacing: 6

            SpinBox {
                id: marginSpin
                objectName: "marginSpin"
                from: 0
                to: 400
                editable: true
                Layout.preferredWidth: 110
            }

            Text {
                text: qsTr("像素（默认 24，和浮窗自带的边距一致）")
                typography: Typography.Caption
                color: panel.secondaryColor
            }
        }
    }

    // ── 稳定等待时间 ───────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_timer_20_regular"
        title: qsTr("拉回前的稳定等待")

        RowLayout {
            spacing: 6

            SpinBox {
                id: settleSpin
                objectName: "settleSpin"
                from: 100
                to: 5000
                stepSize: 50
                editable: true
                Layout.preferredWidth: 130
            }

            Text {
                text: qsTr("毫秒（位置停止变化这么久之后才拉回，避免和动画打架）")
                typography: Typography.Caption
                color: panel.secondaryColor
            }
        }
    }

    // ── 操作按钮 ───────────────────────────────────────────
    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Button {
            text: qsTr("保存设置")
            highlighted: true
            onClicked: panel.saveOptions()
        }

        Button {
            text: qsTr("立即归位")
            onClicked: panel.call("snapNow")
        }

        Text {
            Layout.fillWidth: true
            text: panel.statusText
            typography: Typography.Caption
            color: Theme.currentTheme.colors.textColor
            elide: Text.ElideRight
        }
    }

    // ── 状态 ───────────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_settings_20_regular"
        title: qsTr("当前状态")

        ColumnLayout {
            spacing: 2

            Text {
                text: panel.st.found
                      ? (panel.st.visible
                         ? qsTr("浮窗可见，位置 (%1, %2) → 目标 (%3, %4)%5")
                             .arg(Math.round(panel.st.x || 0))
                             .arg(Math.round(panel.st.y || 0))
                             .arg(Math.round(panel.st.targetX || 0))
                             .arg(Math.round(panel.st.targetY || 0))
                             .arg(panel.st.onTarget ? qsTr(" · 已就位") : "")
                         : qsTr("浮窗容器已找到，但当前未显示（不在浮窗模式或已隐藏）"))
                      : qsTr("未找到浮窗容器（CW2 未进入浮窗模式，或版本不含浮窗）")
                typography: Typography.Body
                wrapMode: Text.Wrap
            }

            Text {
                visible: !!panel.st.notificationActive
                text: qsTr("正在显示灵动通知：通知期间不会拉回位置")
                typography: Typography.Caption
                color: panel.secondaryColor
            }

            Text {
                text: qsTr("上次归位：%1 · 共 %2 次")
                      .arg(panel.st.lastSnapAt || qsTr("暂无"))
                      .arg(panel.st.snapCount || 0)
                typography: Typography.Caption
                color: panel.secondaryColor
            }
        }
    }
}
