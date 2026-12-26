"""关于模块 —— 展示插件身份信息、当前 CW2 版本与更新日志。

触发时机
    插件加载时若「关于」开关为开，由 ``main.Plugin`` 实例化并 ``load()``（空实现）；
    设置页打开该模块面板时，面板 ``Component.onCompleted`` 调一次 ``snapshot()`` 取数据。

副作用
    **只读**：读 ``cwplugin.json`` / ``CHANGELOG.md``（均为普通文件读），
    向主程序 ``api.application.get_info()`` 询问版本号。
    不写配置、不注册任何全局资源、不创建定时器、不连信号；
    因此 ``unload()`` 无需清理，重复调用也安全。

数据来源
    名称 / 版本 / 作者 / 许可证 ← ``cwplugin.json``（优先用主程序已解析好的 ``plugin.meta``）；
    当前 CW2 版本 ← ``api.application.get_info()["version"]``，取不到时降级为「未知」；
    更新日志 ← ``CHANGELOG.md``，解析成 ``[{version, sections:[{title, items}]}]`` 供 QML 渲染，
    同时附上原文 ``changelogRaw`` 作为解析失败时的兜底。
"""

from __future__ import annotations

import json
from typing import Any

from .base import ModuleSpec, ToolkitModule

MODULE_ID = "about"
NOTE = "本插件为个人使用，功能持续增加中"
UNKNOWN = "未知"
EMPTY_CHANGELOG = "（暂无更新日志）"


class AboutModule(ToolkitModule):
    """「关于」页：插件信息 + CW2 版本 + 更新日志。"""

    def __init__(self, plugin: Any, spec: ModuleSpec) -> None:
        super().__init__(plugin, spec)
        self._manifest_cache: dict[str, Any] | None = None

    # ── 契约实现 ───────────────────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        """返回面板需要的全部数据；任何一项读失败都只降级、不抛异常。"""
        meta = self._manifest()
        changelog_text = self._read_changelog()
        releases = self._parse_changelog(changelog_text)
        return {
            "id": meta.get("id") or "com.orange838.toolkit",
            "name": meta.get("name") or "橙子工具箱",
            "version": meta.get("version") or "0.0.0",
            "author": meta.get("author") or "orange838",
            "license": meta.get("license") or "PolyForm Noncommercial 1.0.0",
            "description": meta.get("description") or "",
            "apiVersion": meta.get("api_version") or UNKNOWN,
            "cw2Version": self._cw2_version(),
            "changelog": releases,
            "changelogRaw": changelog_text,
            "note": NOTE,
        }

    def call(self, method: str, args: dict[str, Any]) -> Any:
        """目前只支持 ``refresh``（面板手动刷新用），其余方法交给基类报错。"""
        if method == "refresh":
            return self.snapshot()
        return super().call(method, args)

    # ── 数据来源 ───────────────────────────────────────────
    def _manifest(self) -> dict[str, Any]:
        """插件元信息：优先用主程序解析好的 ``plugin.meta``，没有再读文件。"""
        meta = getattr(self.plugin, "meta", None)
        if isinstance(meta, dict) and meta.get("id"):
            return meta
        if self._manifest_cache is not None:
            return self._manifest_cache
        self._manifest_cache = self._read_manifest_file()
        return self._manifest_cache

    def _read_manifest_file(self) -> dict[str, Any]:
        path = self.root / "cwplugin.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001  —— 读不到就用代码里的默认值
            self.log.warning("读取 cwplugin.json 失败，使用内置默认值: {}", path)
            return {}

    def _cw2_version(self) -> str:
        """当前 Class Widgets 2 版本；主程序接口不可用时降级为「未知」。"""
        try:
            info = self.api.application.get_info()
        except Exception as exc:  # noqa: BLE001  —— 老版本主程序可能没有这个接口
            self.log.warning("读取 CW2 版本失败: {}", exc)
            return UNKNOWN
        if isinstance(info, dict):
            version = info.get("version")
            if version:
                return str(version)
        return UNKNOWN

    def _read_changelog(self) -> str:
        path = self.root / "CHANGELOG.md"
        try:
            return path.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001  —— 缺失/编码异常都不该让面板打不开
            self.log.warning("读取 CHANGELOG.md 失败: {}", path)
            return EMPTY_CHANGELOG

    # ── Markdown 解析 ──────────────────────────────────────
    @staticmethod
    def _parse_changelog(text: str) -> list[dict[str, Any]]:
        """把 CHANGELOG.md 解析成「版本 → 分类 → 条目」。

        只认这三种行：``## 版本``、``### 分类``、``- 条目``；
        其它行如果是紧接着条目的续行，就并进上一条（避免一条长句被截断）。
        """
        releases: list[dict[str, Any]] = []
        current_release: dict[str, Any] | None = None
        current_section: dict[str, Any] | None = None

        for raw_line in text.splitlines():
            line = raw_line.rstrip()
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("## "):
                current_release = {"version": stripped[3:].strip(), "sections": []}
                releases.append(current_release)
                current_section = None
            elif stripped.startswith("### "):
                if current_release is None:
                    continue
                current_section = {"title": stripped[4:].strip(), "items": []}
                current_release["sections"].append(current_section)
            elif stripped.startswith(("- ", "* ")):
                if current_release is None:
                    continue
                if current_section is None:
                    current_section = {"title": "", "items": []}
                    current_release["sections"].append(current_section)
                current_section["items"].append(stripped[2:].strip())
            elif current_section is not None and current_section["items"]:
                current_section["items"][-1] += " " + stripped

        return releases
