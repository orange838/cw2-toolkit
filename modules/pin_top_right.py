"""浮窗固定右上角模块 —— 让 CW2 的「浮窗」始终吸附在屏幕右上角。

触发时机
    插件加载时若本模块开关为开，``main.Plugin`` 实例化并 ``load()``；
    ``load()`` 启动一个 100ms 的 QTimer，轮询 CW2 主窗口 QML 里的浮窗容器
    （objectName = ``floatingWidgetContainer``）的坐标、尺寸、可见性与通知状态。
    设置页面板打开时可调 ``snapshot()`` 与 ``call("setOptions"|"snapNow"|"refresh")``。

副作用
    - 直接移动浮窗 QML 容器的 ``x`` / ``y``（本模块的本职行为；浮窗的 x/y 本来就是
      命令式赋值，不涉及破坏 QML 绑定）；
    - 写 CW2 全局配置 ``preferences.floating_widget_x/y`` 并调用主程序保存接口落盘，
      让浮窗下次启动也在右上角；不改其它配置项、不 lock 任何键；
    - 不创建窗口、不装系统钩子，``unload()`` 停掉定时器即完全停止。

行为（为什么这样做）
    CW2 普通/迷你模式的小组件由 ``widgets_anchor`` 绑定定位，不会漂；
    只有「浮窗」（FloatingWidgetContainer）的位置是独立存的绝对坐标：默认在屏幕
    右侧垂直居中；灵动通知出现时浮窗切换为通知布局、宽度变了，容器只做「不出屏」
    夹取（``clampToBounds``），x 被往左压；通知结束后宽度缩回、x 不会自己回去。
    本模块因此：
    - 目标位置：``x = 屏宽 - 浮窗宽 - 边距``、``y = 边距``（默认 24，与浮窗自带
      ``edgeMargin`` 一致）；
    - 防抖：任何几何变化（拖动、惯性、动画、通知撑大/缩回）都重置稳定计时，连续
      ``settle_ms``（默认 500ms）不变后才拉回，避免跟 CW2 自己的动画抢；
    - 通知期间（``notificationActive`` 为真）绝不拉回，通知结束、几何稳定后再拉回；
    - 浮窗不可见（非浮窗模式 / 完全隐藏）时不动作；
    - 手动拖动也会在松手稳定后被拉回（强制吸附，不允许拖走）。
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication
from shiboken6 import isValid

from .base import ModuleSpec, ToolkitModule

MODULE_ID = "pin_top_right"
OBJECT_NAME = "floatingWidgetContainer"
LOADER_NAME = "floatingWidgetLoader"
TICK_MS = 100                 # 轮询间隔：足够跟手，开销可忽略
TOLERANCE = 1.0               # 与目标位置相差超过该像素数才算“没贴边”
MARGIN_MIN, MARGIN_MAX = 0, 400
SETTLE_MIN, SETTLE_MAX = 100, 5000
DEFAULT_MARGIN = 24
DEFAULT_SETTLE_MS = 500


class PinTopRightModule(ToolkitModule):
    """把 CW2 的浮窗钉在屏幕右上角，位置一有变化（通知/拖动）就在稳定后拉回。"""

    def __init__(self, plugin: Any, spec: ModuleSpec) -> None:
        super().__init__(plugin, spec)
        self._timer: QTimer | None = None
        self._container: QObject | None = None
        self._last_geom: tuple | None = None
        self._stable_since: float = 0.0
        self._on_target: bool = False
        self._notification_active: bool = False
        self._last_snap_at: str = ""
        self._snap_count: int = 0
        self._logged_missing: bool = False

    # ── 生命周期 ───────────────────────────────────────────
    def load(self) -> None:
        if QGuiApplication.instance() is None:
            self.log.warning("没有 QApplication 实例（非 CW2 环境），跳过浮窗监视")
            return
        if self._timer is None:
            self._timer = QTimer()
            self._timer.setInterval(TICK_MS)
            self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._reset_state()
        margin, settle = self._options()
        self.log.info("浮窗右上角固定已启动（边距 {} px，稳定 {} ms）", margin, settle)

    def unload(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._container = None
        self._reset_state()
        self.log.info("浮窗右上角固定已停止")

    # ── 与 QML 面板的契约 ──────────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        """面板状态：配置 + 当前找到的浮窗几何/通知状态/目标位置。"""
        margin, settle = self._options()
        state: dict[str, Any] = {
            "margin": margin,
            "settleMs": settle,
            "found": False,
            "visible": False,
            "notificationActive": False,
            "onTarget": False,
            "x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0,
            "screenWidth": 0.0, "screenHeight": 0.0,
            "targetX": 0.0, "targetY": float(margin),
            "lastSnapAt": self._last_snap_at,
            "snapCount": self._snap_count,
        }
        container = self._find_container()
        if container is None:
            return state
        try:
            visible = bool(container.property("visible"))
            x, y = self._num(container, "x"), self._num(container, "y")
            w, h = self._num(container, "width"), self._num(container, "height")
            sw, sh = self._num(container, "screenWidth"), self._num(container, "screenHeight")
            notif = self._is_notification_active(container) if visible else False
        except Exception:  # noqa: BLE001  —— QML 对象被销毁的瞬间读属性会抛错
            return state
        tx = max(float(margin), sw - w - margin) if sw > 0 and w > 0 else 0.0
        ty = float(margin)
        state.update({
            "found": True,
            "visible": visible,
            "notificationActive": bool(notif),
            "x": round(x, 1), "y": round(y, 1),
            "width": round(w, 1), "height": round(h, 1),
            "screenWidth": round(sw, 1), "screenHeight": round(sh, 1),
            "targetX": round(tx, 1), "targetY": ty,
            "onTarget": bool(visible and abs(x - tx) <= TOLERANCE and abs(y - ty) <= TOLERANCE),
        })
        return state

    def call(self, method: str, args: dict[str, Any]) -> Any:
        if method == "refresh":
            return self.snapshot()
        if method == "setOptions":
            return self._apply_options(args)
        if method == "snapNow":
            self._snap_now()
            return self.snapshot()
        return super().call(method, args)

    # ── 面板操作 ───────────────────────────────────────────
    def _apply_options(self, args: dict[str, Any]) -> dict[str, Any]:
        cur_margin, cur_settle = self._options()
        try:
            margin = int(args.get("margin", cur_margin))
            settle = int(args.get("settleMs", cur_settle))
        except (TypeError, ValueError) as exc:
            raise ValueError("边距与稳定等待时间必须是整数") from exc
        margin = max(MARGIN_MIN, min(MARGIN_MAX, margin))
        settle = max(SETTLE_MIN, min(SETTLE_MAX, settle))
        cfg = getattr(self.plugin, "toolkit_config", None)
        if cfg is None:
            raise RuntimeError("插件配置不可用")
        cfg.pin_margin = margin
        cfg.pin_settle_ms = settle
        save = getattr(self.plugin, "save_toolkit_config", None)
        if callable(save):
            save()
        self._reset_state()
        self.log.info("设置已更新：边距 {} px，稳定 {} ms", margin, settle)
        return self.snapshot()

    def _snap_now(self) -> None:
        container = self._find_container()
        if container is None:
            return
        margin, _ = self._options()
        w, h = self._num(container, "width"), self._num(container, "height")
        sw, sh = self._num(container, "screenWidth"), self._num(container, "screenHeight")
        if w <= 0 or h <= 0 or sw <= 0 or sh <= 0:
            return
        tx = max(float(margin), sw - w - margin)
        ty = float(margin)
        self._snap(container, tx, ty, self._num(container, "x"), self._num(container, "y"))

    # ── 核心循环 ───────────────────────────────────────────
    def _tick(self) -> None:
        container = self._find_container()
        if container is None:
            self._reset_state()
            return
        try:
            visible = bool(container.property("visible"))
        except Exception:  # noqa: BLE001
            self._container = None
            self._reset_state()
            return
        if not visible:
            self._reset_state()
            return

        x, y = self._num(container, "x"), self._num(container, "y")
        w, h = self._num(container, "width"), self._num(container, "height")
        sw, sh = self._num(container, "screenWidth"), self._num(container, "screenHeight")
        if w <= 0 or h <= 0 or sw <= 0 or sh <= 0:
            self._reset_state()
            return

        notif = self._is_notification_active(container)
        margin, settle = self._options()
        target_x = max(float(margin), sw - w - margin)
        target_y = float(margin)

        geom = (round(x, 1), round(y, 1), round(w, 1), round(h, 1),
                round(sw, 1), round(sh, 1), notif)
        now = time.monotonic()
        if geom != self._last_geom:
            # 正在动（拖动/惯性/动画/通知切换）：重新开始计稳定时间
            self._last_geom = geom
            self._stable_since = now
            self._notification_active = notif
            self._on_target = (abs(x - target_x) <= TOLERANCE
                               and abs(y - target_y) <= TOLERANCE)
            return

        self._on_target = (abs(x - target_x) <= TOLERANCE
                           and abs(y - target_y) <= TOLERANCE)
        if notif or self._on_target:
            return
        if (now - self._stable_since) * 1000.0 < settle:
            return
        self._snap(container, target_x, target_y, x, y)

    def _snap(self, container: QObject, tx: float, ty: float, x: float, y: float) -> None:
        try:
            container.setProperty("x", float(tx))
            container.setProperty("y", float(ty))
        except Exception:  # noqa: BLE001  —— 对象被销毁等极端情况，下轮重找
            self.log.exception("移动浮窗失败")
            self._container = None
            self._reset_state()
            return
        self._persist(tx, ty)
        self._last_snap_at = datetime.now().strftime("%H:%M:%S")
        self._snap_count += 1
        self._stable_since = time.monotonic()
        self._last_geom = None      # 下一轮重新读取新几何
        self._on_target = True
        self.log.info("浮窗已拉回右上角：({:.0f}, {:.0f}) → ({:.0f}, {:.0f})", x, y, tx, ty)

    # ── 找浮窗容器 / 读属性 ────────────────────────────────
    def _find_container(self) -> QObject | None:
        """在 CW2 进程的所有顶层窗口里找 objectName 为 floatingWidgetContainer 的 QML 项。"""
        if QGuiApplication.instance() is None:
            return None
        if self._container is not None:
            try:
                if isValid(self._container):
                    return self._container
            except Exception:  # noqa: BLE001
                pass
            self._container = None
        try:
            windows = QGuiApplication.allWindows()
        except Exception:  # noqa: BLE001
            return None
        for window in windows:
            try:
                if window is None or not isValid(window):
                    continue
                obj = window.findChild(QObject, OBJECT_NAME)
            except Exception:  # noqa: BLE001
                obj = None
            if obj is not None:
                self._container = obj
                self._logged_missing = False
                return obj
        if not self._logged_missing:
            self._logged_missing = True
            self.log.debug("未找到浮窗容器 {}（可能还没进浮窗模式，或 CW2 版本不含浮窗）", OBJECT_NAME)
        return None

    @staticmethod
    def _num(obj: QObject, name: str, default: float = 0.0) -> float:
        try:
            value = obj.property(name)
            return float(value) if value is not None else float(default)
        except Exception:  # noqa: BLE001
            return float(default)

    def _is_notification_active(self, container: QObject) -> bool:
        """浮窗当前是否正在显示灵动通知（读 Loader 内 FloatingWidget 的 notificationActive）。"""
        try:
            loader = container.findChild(QObject, LOADER_NAME)
            if loader is None:
                return False
            item = loader.property("item")
            if item is None:
                return False
            return bool(item.property("notificationActive"))
        except Exception:  # noqa: BLE001
            return False

    # ── 配置与持久化 ───────────────────────────────────────
    def _options(self) -> tuple[int, int]:
        cfg = getattr(self.plugin, "toolkit_config", None)
        try:
            margin = int(getattr(cfg, "pin_margin", DEFAULT_MARGIN))
        except (TypeError, ValueError):
            margin = DEFAULT_MARGIN
        try:
            settle = int(getattr(cfg, "pin_settle_ms", DEFAULT_SETTLE_MS))
        except (TypeError, ValueError):
            settle = DEFAULT_SETTLE_MS
        return (max(MARGIN_MIN, min(MARGIN_MAX, margin)),
                max(SETTLE_MIN, min(SETTLE_MAX, settle)))

    def _persist(self, tx: float, ty: float) -> bool:
        """把归位后的坐标写回 CW2 全局配置并保存，重启后浮窗仍在右上角。"""
        api = self.api
        gc = getattr(api, "globalconfig", None)
        configs = getattr(gc, "configs", None) if gc is not None else None
        prefs = getattr(configs, "preferences", None) if configs is not None else None
        if prefs is None:
            return False
        ix, iy = int(round(tx)), int(round(ty))
        changed = False
        try:
            if getattr(prefs, "floating_widget_x", None) != ix:
                prefs.floating_widget_x = ix
                changed = True
            if getattr(prefs, "floating_widget_y", None) != iy:
                prefs.floating_widget_y = iy
                changed = True
        except Exception as exc:  # noqa: BLE001  —— 配置被锁/字段不存在都不影响窗口已归位
            self.log.warning("写入浮窗坐标配置失败: {}", exc)
            return False
        if not changed:
            return True
        for holder in (gc, getattr(api, "config", None)):
            save = getattr(holder, "save", None)
            if callable(save):
                try:
                    save()
                    return True
                except Exception as exc:  # noqa: BLE001
                    self.log.warning("保存 CW2 配置失败: {}", exc)
        return False

    def _reset_state(self) -> None:
        self._last_geom = None
        self._stable_since = 0.0
        self._on_target = False
        self._notification_active = False
