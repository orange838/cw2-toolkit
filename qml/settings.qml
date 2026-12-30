import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import RinUI
import ClassWidgets.Plugins

/*!
    橙子工具箱 —— 设置页。

    布局：左侧是功能列表，右侧是当前功能的面板。
    面板 QML 由后端给出绝对文件 URL（modules/<id>.qml）动态加载。

    注意：列表项不用 ItemDelegate.highlighted（不受 RinUI 主题控制，
    深色模式下会渲染成白底白字），选中态由自己画一层主题色背景。

    新增功能不需要改这个文件：列表与面板全部由 backend.modulesJson() 驱动。
*/
PluginPage {
    id: page
    pluginId: "com.orange838.toolkit"
    title: qsTr("橙子工具箱")

    // 卡片圆角取主题窗口圆角的两倍，与其它设置页保持一致
    readonly property int cardRadius: {
        var t = Theme.currentTheme
        if (t && t.appearance && t.appearance.windowRadius)
            return t.appearance.windowRadius * 2
        return 12
    }

    property var modules: []          // 后端模块列表
    property string currentId: ""     // 当前选中的模块
    property string currentName: ""
    property string panelUrl: ""      // 当前模块面板的绝对 URL

    Component.onCompleted: page.reload()

    Connections {
        target: backend
        function onModulesChanged() { page.reload() }
    }

    // ── 数据 ───────────────────────────────────────────────
    function findModule(moduleId) {
        var list = page.modules || []
        for (var i = 0; i < list.length; i++) {
            if (list[i].id === moduleId)
                return list[i]
        }
        return null
    }

    function reload() {
        if (!backend)
            return
        var list = []
        try {
            list = JSON.parse(backend.modulesJson() || "[]")
        } catch (e) {
            list = []
        }
        // 先清空再赋新数组：Repeater 在模型变化时才会重建委托，
        // 保证开关被点击后自动失效的 checked 绑定能按最新 enabled 重新生效。
        page.modules = []
        page.modules = list

        if (list.length === 0) {
            page.currentId = ""
        } else if (page.currentId === "" || !page.findModule(page.currentId)) {
            var remembered = backend.lastModule || ""
            page.currentId = page.findModule(remembered) ? remembered : list[0].id
        }
        page.syncCurrent()
    }

    function select(moduleId) {
        if (page.currentId === moduleId)
            return
        page.currentId = moduleId
        page.syncCurrent()
        if (backend && backend.setLastModule)
            backend.setLastModule(moduleId)
    }

    // 切换模块开关：交给后端启停并写配置；后端返回失败时重载列表回滚开关状态
    function toggleModule(moduleId, enabled) {
        if (!backend || !backend.setModuleEnabled)
            return
        var ok = false
        try {
            ok = !!backend.setModuleEnabled(moduleId, enabled)
        } catch (e) {
            ok = false
        }
        if (!ok)
            page.reload()
    }

    function syncCurrent() {
        var m = page.findModule(page.currentId)
        page.currentName = m ? m.name : ""
        var url = (m && backend) ? (backend.modulePanelUrl(page.currentId) || "") : ""
        if (url !== page.panelUrl) {
            page.panelUrl = url
        } else if (url !== "" && panelLoader.item) {
            // URL 没变但数据可能已过期（重新进入页面）：重取一次
            if (panelLoader.item.host !== undefined)
                panelLoader.item.moduleId = page.currentId
        }
    }

    // ── 布局 ───────────────────────────────────────────────
    RowLayout {
        Layout.fillWidth: true
        spacing: 12

        // ============ 左侧：功能列表 ============
        Frame {
            Layout.preferredWidth: 240
            Layout.alignment: Qt.AlignTop
            radius: page.cardRadius
            padding: 8

            ColumnLayout {
                width: parent.width
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    Layout.leftMargin: 8
                    Layout.bottomMargin: 4
                    text: qsTr("功能")
                    typography: Typography.BodyStrong
                }

                Repeater {
                    model: page.modules

                    delegate: Item {
                        width: ListView.view ? ListView.view.width : parent.width
                        height: itemContent.implicitHeight + 12

                        // 选中 / 悬停背景（自绘，跟随主题；不用 highlighted）
                        Rectangle {
                            anchors.fill: parent
                            radius: 6
                            color: modelData.id === page.currentId
                                   ? Theme.currentTheme.colors.subtleSecondaryColor
                                   : (itemMouse.containsMouse
                                      ? Theme.currentTheme.colors.subtleTertiaryColor
                                      : "transparent")
                        }

                        MouseArea {
                            id: itemMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: page.select(modelData.id)
                        }

                        RowLayout {
                            id: itemContent
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 6
                            spacing: 10
                            opacity: (modelData.switchable && !modelData.enabled) ? 0.55 : 1.0

                            Icon {
                                name: modelData.icon || ""
                                size: 18
                                color: modelData.id === page.currentId
                                       ? Theme.currentTheme.colors.primaryColor
                                       : Theme.currentTheme.colors.textColor
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0

                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    typography: Typography.Body
                                    color: modelData.id === page.currentId
                                           ? Theme.currentTheme.colors.textColor
                                           : Theme.currentTheme.colors.textSecondaryColor
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.description || ""
                                    typography: Typography.Caption
                                    color: Theme.currentTheme.colors.textTertialyColor
                                    elide: Text.ElideRight
                                    visible: text.length > 0
                                }
                            }

                            // 每个可开关功能都有独立开关（关于是固定页，不显示开关）
                            Switch {
                                visible: !!modelData.switchable
                                enabled: !!modelData.switchable
                                checked: !!modelData.enabled
                                Layout.alignment: Qt.AlignVCenter
                                onToggled: page.toggleModule(modelData.id, checked)
                            }
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.margins: 8
                    visible: (page.modules || []).length === 0
                    text: qsTr("还没有注册任何功能模块。")
                    typography: Typography.Caption
                    color: Theme.currentTheme.colors.textSecondaryColor
                    wrapMode: Text.Wrap
                }
            }
        }

        // ============ 右侧：当前功能面板 ============
        Frame {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            radius: page.cardRadius
            padding: 16

            ColumnLayout {
                width: parent.width
                spacing: 12

                Loader {
                    id: panelLoader
                    Layout.fillWidth: true
                    height: item ? item.implicitHeight : 0
                    source: page.panelUrl

                    onLoaded: {
                        // host 必须是插件壳（backend），不是页面本身；
                        // 先赋 moduleId 再赋 host：host 赋值触发面板的 onHostChanged 刷新，
                        // 那时数据必须已经就绪（反过来会拿空）。
                        item.moduleId = page.currentId
                        item.host = page.backend
                    }
                }
            }
        }
    }
}
