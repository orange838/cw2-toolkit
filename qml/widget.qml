import QtQuick
import QtQuick.Layouts
import RinUI
import ClassWidgets.Theme

/*!
    橙子工具箱小组件（骨架）。

    只显示插件名、版本与已启用功能数，用来验证「小组件」这条链路是通的；
    以后要做真正常驻的信息展示再放这里。

    触发时机：用户把「橙子工具箱」加到组件布局里时由主程序创建；
    副作用：每 10 秒向插件壳取一次只读状态（不写配置、不占设备）。
*/
Widget {
    id: root
    text: qsTr("橙子工具箱")

    property var status: ({ "name": "橙子工具箱", "version": "0.0.0", "modules": [] })

    function refresh() {
        if (!backend || !backend.statusJson)
            return
        try {
            root.status = JSON.parse(backend.statusJson() || "{}")
        } catch (e) {
            // 插件壳未就绪时保持上一次的值
        }
    }

    Component.onCompleted: refresh()

    // 模块开关变化频率极低，10 秒刷一次足够
    Timer {
        interval: 10000
        repeat: true
        running: true
        onTriggered: root.refresh()
    }

    RowLayout {
        anchors.centerIn: parent
        spacing: 8

        Icon {
            name: "ic_fluent_toolbox_20_regular"
            size: 18
        }

        ColumnLayout {
            spacing: 0

            Text {
                text: root.status.name || qsTr("橙子工具箱")
                typography: Typography.BodyStrong
            }

            Text {
                text: "v" + (root.status.version || "0.0.0")
                      + " · " + qsTr("已启用 %1 个功能").arg((root.status.modules || []).length)
                typography: Typography.Caption
                opacity: 0.7
            }
        }
    }
}
