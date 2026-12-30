"""橙子工具箱 —— Class Widgets 2 插件入口（壳）。

本文件只做四件事，**不承载任何业务逻辑**：

1. 声明并注册配置模型（模块开关统一走 CW2 的 ``ConfigAPI``）；
2. ``on_load`` 按开关实例化各功能模块，``on_unload`` 逆序销毁；
3. 注册设置页与小组件；
4. 把 QML 的 RPC 调用转发给对应模块 —— 模块未启用、方法不存在、模块内部抛异常
   都在这里兜底，保证一个模块出问题不会让整个设置页白屏。

具体功能一律写在 ``modules/`` 下，新增功能只改 ``modules/__init__.py``。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loguru import logger
from PySide6.QtCore import Property, QObject, Signal, Slot

from ClassWidgets.SDK import CW2Plugin, ConfigBaseModel, PluginAPI

import modules as _modules_pkg

from modules import MODULE_SPECS, get_spec
from modules.base import ModuleSpec, ToolkitModule

PLUGIN_ID = "com.orange838.toolkit"
ROOT = Path(__file__).resolve().parent
LOG_PREFIX = "[toolkit][core] "

# 插件目录在 sys.path 里，包名 `modules` 偏通用：万一被别的插件抢先注册，
# 这里会立刻暴露出来，而不是等到模块行为诡异才查。
if Path(getattr(_modules_pkg, "__file__", "") or "").resolve().parent.parent != ROOT:
    logger.warning(
        LOG_PREFIX + "modules 包被其它插件占用（{}），本插件功能可能异常",
        getattr(_modules_pkg, "__file__", "?"),
    )


class ToolkitConfig(ConfigBaseModel):
    """插件配置（落盘在 ``plugins.configs["com.orange838.toolkit"]``）。

    :param modules: 可关模块的 id → 是否启用；配置里缺失的 id 首次加载时按模块默认值补齐
    :param last_module: 设置页上次停留的模块 id，下次打开直接定位
    """

    modules: dict[str, bool] = {}
    last_module: str = ""

    # 「浮窗固定右上角」模块（pin_top_right）自己的设置项；模块通过
    # plugin.toolkit_config 读取、plugin.save_toolkit_config() 保存。
    pin_margin: int = 24          # 距离屏幕上/右边缘的像素
    pin_settle_ms: int = 500      # 浮窗位置停止变化多久后才拉回（毫秒）


    # 「插件广场下载加速」模块（plaza_accel）自己的设置项
    plaza_connections: int = 4        # 并行分块下载的并发连接数（1~8）
    plaza_use_mirrors: bool = True    # 是否把 github.com 下载链接改写为镜像
    plaza_custom_mirrors: str = ""    # 自定义镜像，每行一个（前缀型或域名替换型）


class WidgetBackend(QObject):
    """小组件的只读后端（QML 侧通过 ``backend`` 访问）。"""

    def __init__(self, plugin: "Plugin") -> None:
        super().__init__()
        self._plugin = plugin

    @Slot(result=str)
    def statusJson(self) -> str:
        """插件名 / 版本 / 已启用模块名列表，供小组件显示。"""
        try:
            return json.dumps(self._plugin.status_snapshot(), ensure_ascii=False)
        except Exception:  # noqa: BLE001  —— 小组件不能因为取状态失败而崩
            logger.exception(LOG_PREFIX + "读取小组件状态失败")
            return "{}"


class Plugin(CW2Plugin):
    """插件壳：模块的创建/销毁、配置、设置页与 RPC 转发。

    触发时机：由主程序在插件启用时构造，并在 ``on_load`` / ``on_unload`` 里接管生命周期。
    副作用：注册一个设置页、一个小组件与一份配置模型；模块资源由各模块自己申请和释放。
    """

    modulesChanged = Signal()           # 模块列表或开关状态变化（设置页据此重绘）
    moduleStateChanged = Signal(str, bool)  # 单个模块启停：id, enabled
    lastModuleChanged = Signal()

    def __init__(self, api: PluginAPI) -> None:
        super().__init__(api)
        self._config = ToolkitConfig()
        self._modules: dict[str, ToolkitModule] = {}
        self._widget_backend: WidgetBackend | None = None

    # ================================================================ 生命周期
    def on_load(self) -> None:
        super().on_load()
        self._register_config()
        self._register_settings_page()
        self._register_widget()
        self._load_enabled_modules()
        logger.info(
            LOG_PREFIX + "插件已加载，模块: {}（已启用 {}）",
            [spec.id for spec in MODULE_SPECS],
            sorted(self._modules),
        )

    def on_unload(self) -> None:
        super().on_unload()
        # 逆序销毁：后启用的先停，避免依赖方先被拆掉
        for module_id in list(self._modules)[::-1]:
            self._stop_module(module_id)
        self._widget_backend = None
        logger.info(LOG_PREFIX + "插件已卸载")

    # ================================================================ 配置
    def _register_config(self) -> None:
        """注册配置模型并补全默认开关（配置里没有的模块按 default_enabled 落盘）。"""
        try:
            self.api.config.register_plugin_model(self.pid, self._config)
            model = self.api.config.get_plugin_model(self.pid)
            if model is not None:
                self._config = model
        except Exception:  # noqa: BLE001  —— 配置不可用时退回内存默认值，功能仍可用
            logger.exception(LOG_PREFIX + "注册配置模型失败，本次使用内存默认值")
        self._sync_defaults()

    def _sync_defaults(self) -> None:
        """补齐新模块的默认开关、清掉已删除/已固定模块的残留配置。"""
        switchable = {spec.id for spec in MODULE_SPECS if not spec.fixed}
        changed = False
        for spec in MODULE_SPECS:
            if spec.fixed:
                continue  # 固定模块永远加载，不出现在开关配置里
            if spec.id not in self._config.modules:
                self._config.modules[spec.id] = spec.default_enabled
                changed = True
                logger.debug(LOG_PREFIX + "模块 {} 首次出现，默认开关: {}", spec.id, spec.default_enabled)
        for stale in [key for key in self._config.modules if key not in switchable]:
            self._config.modules.pop(stale, None)
            changed = True
            logger.info(LOG_PREFIX + "清理已移除/固定模块的残留配置: {}", stale)
        if changed:
            self._save_config()

    def _save_config(self) -> None:
        try:
            self.api.config.save()
        except Exception:  # noqa: BLE001  —— 保存失败不该影响当前会话
            logger.exception(LOG_PREFIX + "保存配置失败")

    # ================================================================ 模块管理
    def _load_enabled_modules(self) -> None:
        for spec in MODULE_SPECS:
            if spec.fixed or self._config.modules.get(spec.id, spec.default_enabled):
                self._start_module(spec)

    def _start_module(self, spec: ModuleSpec) -> bool:
        """实例化并 ``load()`` 一个模块；失败时回滚，返回是否成功。"""
        if spec.id in self._modules:
            return True
        try:
            module = spec.factory(self, spec)
        except Exception:  # noqa: BLE001
            logger.exception(LOG_PREFIX + "模块 {} 实例化失败", spec.id)
            return False
        try:
            module.load()
        except Exception:  # noqa: BLE001
            logger.exception(LOG_PREFIX + "模块 {} 加载失败，已回滚", spec.id)
            try:
                module.unload()
            except Exception:  # noqa: BLE001
                logger.exception(LOG_PREFIX + "模块 {} 回滚失败", spec.id)
            return False
        self._modules[spec.id] = module
        logger.info(LOG_PREFIX + "模块 {} 已启用", spec.id)
        return True

    def _stop_module(self, module_id: str) -> None:
        module = self._modules.pop(module_id, None)
        if module is None:
            return
        try:
            module.unload()
        except Exception:  # noqa: BLE001
            logger.exception(LOG_PREFIX + "模块 {} 卸载异常", module_id)
        logger.info(LOG_PREFIX + "模块 {} 已停用", module_id)

    # ================================================================ 注册项
    def _register_settings_page(self) -> None:
        try:
            self.api.ui.register_settings_page(
                qml_path=str(ROOT / "qml" / "settings.qml"),
                title="橙子工具箱",
                icon="ic_fluent_toolbox_20_regular",
            )
            logger.info(LOG_PREFIX + "设置页注册成功")
        except Exception:  # noqa: BLE001
            logger.exception(LOG_PREFIX + "注册设置页失败")

    def _register_widget(self) -> None:
        """注册小组件骨架（用户没把它加到布局里时不产生任何开销）。"""
        try:
            self._widget_backend = WidgetBackend(self)
            self.api.widgets.register(
                widget_id=f"{PLUGIN_ID}.status",
                name="橙子工具箱",
                qml_path=str(ROOT / "qml" / "widget.qml"),
                backend_obj=self._widget_backend,
                default_settings={},
            )
            logger.info(LOG_PREFIX + "小组件注册成功")
        except Exception:  # noqa: BLE001
            logger.exception(LOG_PREFIX + "注册小组件失败")

    # ================================================================ QML 接口
    @Slot(result=str)
    def modulesJson(self) -> str:
        """模块列表（设置页左侧导航用）。"""
        items: list[dict[str, Any]] = []
        for spec in MODULE_SPECS:
            items.append({
                "id": spec.id,
                "name": spec.name,
                "description": spec.description,
                "icon": spec.icon,
                "enabled": True if spec.fixed else bool(self._config.modules.get(spec.id, spec.default_enabled)),
                "switchable": not spec.fixed,
                "loaded": spec.id in self._modules,
            })
        return json.dumps(items, ensure_ascii=False)

    @Slot(str, result=str)
    def modulePanelUrl(self, module_id: str) -> str:
        """面板 QML 的绝对文件 URL；模块不存在或文件缺失时返回空串（面板不加载）。"""
        spec = get_spec(module_id)
        if spec is None:
            logger.warning(LOG_PREFIX + "请求了不存在的模块面板: {}", module_id)
            return ""
        path = (ROOT / spec.panel).resolve()
        if not path.is_file():
            logger.warning(LOG_PREFIX + "模块 {} 的面板文件不存在: {}", module_id, path)
            return ""
        return path.as_uri()

    @Slot(str, result=str)
    def moduleDataJson(self, module_id: str) -> str:
        """转发 ``module.snapshot()``；模块未启用时返回空对象。"""
        module = self._modules.get(module_id)
        if module is None:
            logger.debug(LOG_PREFIX + "模块 {} 未启用，返回空面板数据", module_id)
            return "{}"
        try:
            return json.dumps(module.snapshot(), ensure_ascii=False)
        except Exception:  # noqa: BLE001  —— 面板里显示「暂无数据」而不是白屏
            logger.exception(LOG_PREFIX + "模块 {} 的 snapshot() 抛异常", module_id)
            return "{}"

    @Slot(str, str, str, result=str)
    def moduleCallJson(self, module_id: str, method: str, args_json: str) -> str:
        """统一 RPC：QML → 模块方法。返回值固定为 ``{"ok": bool, ...}``。"""
        module = self._modules.get(module_id)
        if module is None:
            logger.warning(LOG_PREFIX + "模块 {} 未启用，拒绝调用 {}", module_id, method)
            return json.dumps({"ok": False, "error": f"模块 {module_id} 未启用"}, ensure_ascii=False)
        try:
            args = json.loads(args_json) if args_json else {}
        except Exception:  # noqa: BLE001
            logger.warning(LOG_PREFIX + "模块 {} 的调用参数不是合法 JSON: {}", module_id, args_json)
            args = {}
        if not isinstance(args, dict):
            args = {"value": args}
        try:
            data = module.call(str(method or ""), args)
        except Exception as exc:  # noqa: BLE001  —— 模块异常只影响它自己
            logger.exception(LOG_PREFIX + "模块 {} 调用 {} 失败", module_id, method)
            return json.dumps({"ok": False, "error": str(exc) or type(exc).__name__}, ensure_ascii=False)
        return json.dumps({"ok": True, "data": data}, ensure_ascii=False)

    @Slot(str, bool, result=bool)
    def setModuleEnabled(self, module_id: str, enabled: bool) -> bool:
        """切换模块开关：写配置 → 启停实例 → 通知界面。失败返回 False（界面回滚）。"""
        spec = get_spec(module_id)
        if spec is None:
            logger.warning(LOG_PREFIX + "尝试切换不存在的模块: {}", module_id)
            return False
        if spec.fixed:
            logger.warning(LOG_PREFIX + "模块 {} 是固定模块，不支持开关", module_id)
            return False
        enabled = bool(enabled)
        if enabled:
            if not self._start_module(spec):
                return False
        else:
            self._stop_module(spec.id)
        self._config.modules[spec.id] = enabled
        self._save_config()
        logger.info(LOG_PREFIX + "模块 {} 开关 → {}", spec.id, enabled)
        self.moduleStateChanged.emit(spec.id, enabled)
        self.modulesChanged.emit()
        return True

    # ── 设置页记住上次停留的模块 ────────────────────────────
    @Property(str, notify=lastModuleChanged)
    def lastModule(self) -> str:
        return self._config.last_module

    @Slot(str)
    def setLastModule(self, module_id: str) -> None:
        module_id = str(module_id or "")
        if module_id == self._config.last_module:
            return
        self._config.last_module = module_id
        self._save_config()
        self.lastModuleChanged.emit()

    # ================================================================ 模块读写插件配置
    @property
    def toolkit_config(self) -> ToolkitConfig:
        """模块读取/修改插件级配置的入口（不经过 QML）。"""
        return self._config

    def save_toolkit_config(self) -> None:
        """模块改完配置后调用，统一走插件壳的保存入口。"""
        self._save_config()

    # ================================================================ 小组件数据
    def status_snapshot(self) -> dict[str, Any]:
        """小组件显示的内容：插件名、版本、已启用模块名。"""
        meta = getattr(self, "meta", None)
        meta = meta if isinstance(meta, dict) else {}
        enabled = [
            spec.name
            for spec in MODULE_SPECS
            if self._config.modules.get(spec.id, spec.default_enabled)
        ]
        return {
            "name": meta.get("name") or "橙子工具箱",
            "version": meta.get("version") or "0.0.0",
            "modules": enabled,
        }
