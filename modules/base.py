"""模块基类与模块契约。

每个功能 = 一个独立「模块」：

    modules/<id>.py    业务逻辑（继承 ToolkitModule）
    modules/<id>.qml   设置页里的面板（纯 QML，通过 host 的 RPC 与 .py 通信）
    modules/__init__.py 注册表（唯一需要手改的注册点）

约定：
- 模块之间互不感知，**不允许**互相 import；
- 模块对外的入口只有两个：snapshot() 取初始数据、call(method, args) 处理交互，
  参数与返回值都必须是可 JSON 序列化的，因为 QML 侧只有字符串 RPC；
- 模块实例只在「启用」时创建，「停用」即销毁，不要假设自己一直活着，
  也不要假设 load() 只会被调用一次。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from loguru import logger

if TYPE_CHECKING:  # 仅用于类型提示，避免与 main.py 循环导入
    from main import Plugin

# 插件根目录（modules/base.py 的上一级）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent


class ModuleLog:
    """带 ``[toolkit][<模块>]`` 前缀的 loguru 包装。

    统一前缀，方便在 CW2 日志里按模块 grep；用法与 loguru 一致（支持 {} 占位）。
    """

    def __init__(self, module_id: str) -> None:
        self._prefix = f"[toolkit][{module_id}] "

    def debug(self, message: str, *args: Any, **kwargs: Any) -> None:
        logger.debug(self._prefix + message, *args, **kwargs)

    def info(self, message: str, *args: Any, **kwargs: Any) -> None:
        logger.info(self._prefix + message, *args, **kwargs)

    def warning(self, message: str, *args: Any, **kwargs: Any) -> None:
        logger.warning(self._prefix + message, *args, **kwargs)

    def error(self, message: str, *args: Any, **kwargs: Any) -> None:
        logger.error(self._prefix + message, *args, **kwargs)

    def exception(self, message: str, *args: Any, **kwargs: Any) -> None:
        logger.exception(self._prefix + message, *args, **kwargs)


@dataclass(frozen=True)
class ModuleSpec:
    """一个模块的「身份证」，由 modules/__init__.py 声明。

    :param id: 模块唯一标识，同时是配置键、日志前缀与面板文件名（如 "about"）
    :param name: 设置页左侧列表显示的名称
    :param description: 列表里的副标题（一句话说明这个功能做什么）
    :param icon: RinUI Fluent 图标名，如 "ic_fluent_info_20_regular"
    :param default_enabled: 配置里还没有这个模块时的默认开关（fixed 模块忽略）
    :param fixed: 固定模块（如「关于」）：不出现在开关列表里、永远加载；
                  需要一个“纯展示页”时用这个，而不是开关
    :param panel: 面板 QML 路径，相对插件根目录，如 "modules/about.qml"
    :param factory: 模块类（接收 plugin 与 spec 两个参数）
    """

    id: str
    name: str
    description: str
    icon: str
    default_enabled: bool = True
    fixed: bool = False
    panel: str = ""
    factory: Callable[["Plugin", "ModuleSpec"], "ToolkitModule"] | None = None


class ToolkitModule:
    """所有功能模块的基类。

    子类的类 docstring **必须**写清两件事：
    1. 触发时机（什么时候被实例化 / 什么信号驱动它）；
    2. 副作用（写了什么配置、注册了什么全局资源、占用了什么设备），
       没有副作用也要明确写「只读」。

    生命周期：``__init__`` → ``load()`` →（QML 反复调用 snapshot() / call()）
    → ``unload()``。``unload()`` 必须能安全重复调用。
    """

    def __init__(self, plugin: "Plugin", spec: ModuleSpec) -> None:
        self.plugin = plugin
        self.api = plugin.api
        self.spec = spec
        self.log = ModuleLog(spec.id)
        self.root = PLUGIN_ROOT

    # ── 生命周期 ────────────────────────────────────────────
    def load(self) -> None:
        """模块启用时调用（只会在这里申请资源，不要写在 __init__ 里）。"""

    def unload(self) -> None:
        """模块停用 / 插件卸载时调用，必须能安全重复调用。"""

    # ── 与 QML 的契约 ───────────────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        """面板首次打开时拉取的初始数据（必须可 JSON 序列化）。"""
        return {}

    def call(self, method: str, args: dict[str, Any]) -> Any:
        """处理来自面板的 RPC 调用；返回值必须可 JSON 序列化。

        未实现的方法直接抛异常即可，插件壳会把它转成 ``{"ok": false, "error": ...}``
        并记一条带堆栈的日志。
        """
        raise NotImplementedError(f"模块 {self.spec.id} 未实现方法: {method}")

    def __repr__(self) -> str:  # 日志里好认
        return f"<{type(self).__name__} id={self.spec.id}>"
