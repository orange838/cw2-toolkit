import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RinUI

/*!
    关于模块面板 —— 插件名称 / 版本 / 作者、当前 CW2 版本、更新日志与一行说明。

    契约（由 qml/settings.qml 的 Loader 注入）：
    - host:     插件壳（main.Plugin），通过 host.moduleDataJson(moduleId) 取数据；
    - moduleId: 本模块 id。

    副作用：只在面板打开时（Component.onCompleted）取一次数据，不创建定时器、
    不写任何配置；面板关闭后随 Loader 一起销毁。
*/
ColumnLayout {
    id: panel
    implicitWidth: 560
    spacing: 12

    property var host: null
    property string moduleId: ""
    property var info: ({})
    property var releases: []

    readonly property int cardRadius: 12
    readonly property color secondaryColor: Theme.currentTheme.colors.textSecondaryColor

    // host / moduleId 由 settings.qml 的 Loader 依次注入：
    // host 变化或 moduleId 变化都可能意味着数据该刷新了，两个都监听。
    onHostChanged: panel.refresh()
    onModuleIdChanged: if (panel.host) panel.refresh()
    Component.onCompleted: panel.refresh()

    function refresh() {
        if (!panel.host || !panel.moduleId)
            return
        var raw = "{}"
        try {
            raw = panel.host.moduleDataJson(panel.moduleId) || "{}"
        } catch (e) {
            raw = "{}"
        }
        try {
            panel.info = JSON.parse(raw)
        } catch (e) {
            panel.info = ({})
        }
        panel.releases = panel.info.changelog || []
    }

    // ── 插件身份 ───────────────────────────────────────────
    Frame {
        Layout.fillWidth: true
        radius: panel.cardRadius
        padding: 16

        RowLayout {
            width: parent.width
            spacing: 14

            Icon {
                name: "ic_fluent_toolbox_20_regular"
                size: 40
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    text: panel.info.name || qsTr("橙子工具箱")
                    typography: Typography.Title
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("版本 %1 · 作者 %2")
                          .arg(panel.info.version || "-")
                          .arg(panel.info.author || "-")
                    typography: Typography.Caption
                    color: panel.secondaryColor
                    wrapMode: Text.Wrap
                }
            }
        }
    }

    // ── 环境信息 ───────────────────────────────────────────
    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_plug_connected_20_regular"
        title: qsTr("当前 Class Widgets 2 版本")

        Text {
            text: panel.info.cw2Version || qsTr("未知")
            typography: Typography.BodyStrong
        }
    }

    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_code_20_regular"
        title: qsTr("插件 API 版本")

        Text {
            text: panel.info.apiVersion || "-"
            typography: Typography.BodyStrong
        }
    }

    SettingCard {
        Layout.fillWidth: true
        icon.name: "ic_fluent_document_text_20_regular"
        title: qsTr("开源许可")

        Text {
            text: panel.info.license || "-"
            typography: Typography.Caption
            color: panel.secondaryColor
            wrapMode: Text.Wrap
        }
    }

    // ── 更新日志 ───────────────────────────────────────────
    Text {
        Layout.fillWidth: true
        Layout.topMargin: 4
        text: qsTr("更新日志")
        typography: Typography.BodyStrong
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 10
        visible: panel.releases.length > 0

        Repeater {
            model: panel.releases

            delegate: ColumnLayout {
                id: releaseBlock
                property var entry: modelData
                Layout.fillWidth: true
                spacing: 4

                Text {
                    Layout.fillWidth: true
                    text: "v" + (releaseBlock.entry.version || "")
                    typography: Typography.BodyStrong
                }

                Repeater {
                    model: releaseBlock.entry.sections || []

                    delegate: ColumnLayout {
                        id: sectionBlock
                        property var section: modelData
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        spacing: 2

                        Text {
                            Layout.fillWidth: true
                            visible: (sectionBlock.section.title || "").length > 0
                            text: sectionBlock.section.title || ""
                            typography: Typography.Caption
                            color: panel.secondaryColor
                        }

                        Repeater {
                            model: sectionBlock.section.items || []

                            delegate: Text {
                                Layout.fillWidth: true
                                text: "· " + modelData
                                typography: Typography.Caption
                                wrapMode: Text.Wrap
                            }
                        }
                    }
                }
            }
        }
    }

    // 解析失败时的兜底：直接把 Markdown 原文摊开
    Text {
        Layout.fillWidth: true
        visible: panel.releases.length === 0
        text: panel.info.changelogRaw || qsTr("（暂无更新日志）")
        typography: Typography.Caption
        color: panel.secondaryColor
        wrapMode: Text.Wrap
    }

    // ── 一行说明 ───────────────────────────────────────────
    InfoBar {
        Layout.fillWidth: true
        severity: Severity.Info
        title: qsTr("说明")
        text: panel.info.note || qsTr("本插件为个人使用，功能持续增加中")
        closable: false
    }
}
