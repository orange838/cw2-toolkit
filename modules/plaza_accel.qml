import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RinUI

/*!
    插件广场下载加速 —— 设置面板。

    契约（由 qml/settings.qml 的 Loader 注入）：
    - host:     插件壳（main.Plugin），通过 host.moduleDataJson / moduleCallJson 通信；
    - moduleId: 本模块 id。

    副作用：每秒 refresh 一次状态；点「保存设置」写插件配置；点「清空统计」清掉计数。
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
        if (!connectionsSpin.activeFocus)
            connectionsSpin.value = data.connections || 4
        mirrorCheck.checked = !!data.useMirrors
        if (!mirrorsField.activeFocus)
            mirrorsField.text = data.customMirrors || ""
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
            "connections": connectionsSpin.value,
            "useMirrors": mirrorCheck.checked,
            "customMirrors": mirrorsField.text
        })
    }

    function formatBytes(n) {
        var v = Number(n || 0)
        if (v >= 1024 * 1024)
            return (v / 1024 / 1024).toFixed(2) + " MB"
        if (v >= 1024)
            return (v / 1024).toFixed(1) + " KB"
        return v + " B"
    }

    function formatSpeed(n) {
        return panel.formatBytes(n) + "/s"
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
                    name: "ic_fluent_cloud_download_20_regular"
                    size: 24
                }

                Text {
                    text: qsTr("给插件广场的下载插上翅膀")
                    typography: Typography.BodyStrong
                }
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("插件广场的下载链接会跳转到 GitHub，国内经常很慢甚至失败。本功能会在下载时把链接改写成镜像地址（多个候选同时测速，自动挑最快的），再按 512 KB 分块、多连接并行下载；走不通时会自动回退到 CW2 原来的下载方式，不影响正常安装。")
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }
        }
    }

    // ── 并发连接数 ─────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_cloud_download_20_regular"
        title: qsTr("并行连接数")

        RowLayout {
            spacing: 6

            SpinBox {
                id: connectionsSpin
                objectName: "connectionsSpin"
                from: 1
                to: 8
                editable: true
                Layout.preferredWidth: 110
            }

            Text {
                text: qsTr("路（默认 4；1 = 不分块。文件支持 HTTP Range 时生效）")
                typography: Typography.Caption
                color: panel.secondaryColor
            }
        }
    }

    // ── 镜像开关 ───────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_cloud_20_regular"
        title: qsTr("使用 GitHub 镜像加速")

        ColumnLayout {
            spacing: 4

            CheckBox {
                id: mirrorCheck
                objectName: "mirrorCheck"
                text: qsTr("下载时自动尝试 CW2 网络镜像与内置公共镜像")
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("会尊重 CW2 自带的「网络 → 镜像」设置：那边关闭镜像时，不会使用 CW2 里的镜像；内置镜像仅在此开关打开时尝试。")
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }
        }
    }

    // ── 自定义镜像 ─────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_settings_20_regular"
        title: qsTr("自定义镜像（可选）")

        ColumnLayout {
            spacing: 4

            TextArea {
                id: mirrorsField
                objectName: "customMirrorsField"
                Layout.fillWidth: true
                Layout.preferredHeight: 64
                placeholderText: qsTr("每行一个，如 https://gh-proxy.com/ 或 https://kkgithub.com/")
                wrapMode: TextEdit.Wrap
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("前缀型镜像（https://xxx/）直接拼在原链接前；域名替换型（主机名含 github，如 kkgithub.com）替换掉 github.com。")
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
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
            text: qsTr("清空统计")
            onClicked: panel.call("clearStats")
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
                text: panel.st.hooked
                      ? qsTr("已接入 CW2 下载器（插件广场下载会走加速）")
                      : qsTr("尚未接入（找不到 CW2 下载模块，或模块未启用）")
                typography: Typography.Body
                wrapMode: Text.Wrap
            }

            Text {
                visible: !!(panel.st.stats && panel.st.stats.count > 0)
                text: {
                    var s = panel.st.stats || ({})
                    return qsTr("上次加速：%1 · %2 · %3 · %4 · %5 连接")
                        .arg(s.lastAt || qsTr("暂无"))
                        .arg(s.source || qsTr("未知来源"))
                        .arg(s.mode || qsTr("未知方式"))
                        .arg(panel.formatBytes(s.bytes || 0))
                        .arg(s.connections || 0)
                }
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }

            Text {
                visible: !!(panel.st.stats && panel.st.stats.count > 0)
                text: {
                    var s = panel.st.stats || ({})
                    return qsTr("耗时 %1 ms · 平均 %2 · 累计已加速 %3 次")
                        .arg(s.durationMs || 0)
                        .arg(panel.formatSpeed(s.speed || 0))
                        .arg(s.count || 0)
                }
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }

            Text {
                visible: !!(panel.st.lastError && panel.st.lastError.length > 0)
                text: qsTr("上次加速失败（已回退原生下载）：%1").arg(panel.st.lastError || "")
                typography: Typography.Caption
                color: Theme.currentTheme.colors.textSecondaryColor
                wrapMode: Text.Wrap
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("当前会尝试的镜像：\n%1").arg((panel.st.mirrorsPreview || []).join("\n") || qsTr("（未启用镜像，仅直连）"))
                typography: Typography.Caption
                color: panel.secondaryColor
                wrapMode: Text.Wrap
            }
        }
    }
}
