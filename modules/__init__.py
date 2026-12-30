"""模块注册表 —— 新增功能只需改这一个文件。

新增一个功能模块的步骤：
    1. 写 ``modules/<id>.py``：继承 ``ToolkitModule``，实现 ``snapshot()`` / ``call()``；
    2. 写 ``modules/<id>.qml``：面板根元素声明 ``host`` / ``moduleId`` 两个属性；
    3. 在下方 ``MODULE_SPECS`` 追加一条 —— **全项目唯一的注册点**；
       - 普通功能（可开关）：传 ``default_enabled`` 与 ``factory``；
       - 固定页面（如「关于」，永远在、不该被关）：传 ``fixed=True``，不传工厂也不加载逻辑；
    4. 需要新配置项时，在 ``main.py`` 的 ``ToolkitConfig`` 里加字段（QML 不写死任何值）；
    5. 更新 ``CHANGELOG.md`` 与 ``cwplugin.json`` 版本号，再 ``python scripts/pack.py``。

注意：
- 列表顺序 = 设置页左侧列表的显示顺序；
- 模块之间不要互相 import；
- 删掉某个模块时，把它从 ``MODULE_SPECS`` 里去掉即可，残留的配置键会被
  ``main.Plugin._sync_defaults()`` 自动清掉。
"""

from __future__ import annotations

from .about import AboutModule
from .base import ModuleSpec, ToolkitModule
from .pin_top_right import PinTopRightModule
from .plaza_accel import PlazaAccelModule

MODULE_SPECS: list[ModuleSpec] = [
    # 可开关功能：浮窗固定右上角（只作用于浮窗，普通/迷你模式不受影响）
    ModuleSpec(
        id="pin_top_right",
        name="浮窗固定右上角",
        description="浮窗被通知推走或拖走后，自动拉回屏幕右上角",
        icon="ic_fluent_location_20_regular",
        default_enabled=True,
        panel="modules/pin_top_right.qml",
        factory=PinTopRightModule,
    ),
    # 可开关功能：插件广场下载加速（镜像 + 多连接分块）
    ModuleSpec(
        id="plaza_accel",
        name="插件广场下载加速",
        description="插件广场下载走 GitHub 镜像加速，并支持多连接分块下载",
        icon="ic_fluent_cloud_download_20_regular",
        default_enabled=True,
        panel="modules/plaza_accel.qml",
        factory=PlazaAccelModule,
    ),
    # 固定页面：关于（放最下面；不出现在开关列表里，永远加载）
    ModuleSpec(
        id="about",
        name="关于",
        description="插件信息、当前 CW2 版本与更新日志",
        icon="ic_fluent_info_20_regular",
        fixed=True,
        panel="modules/about.qml",
        factory=AboutModule,
    ),
]


def get_spec(module_id: str) -> ModuleSpec | None:
    """按 id 找模块定义；找不到返回 None（调用方负责记日志）。"""
    for spec in MODULE_SPECS:
        if spec.id == module_id:
            return spec
    return None


__all__ = ["MODULE_SPECS", "ModuleSpec", "ToolkitModule", "get_spec"]
