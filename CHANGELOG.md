# 更新日志

## 0.1.0

### 新增

- 首次发布：插件骨架（`main.py` 壳 + `modules/` 模块注册表 + `qml/settings.qml` 设置页）。
- **模块化架构**：每个功能是一个独立模块（`modules/<id>.py` + `modules/<id>.qml`），
  新增功能只需在 `modules/__init__.py` 的 `MODULE_SPECS` 里注册一条。
- **独立功能开关**：每个模块在设置页左侧列表里带独立开关，关掉后不创建实例、不加载 QML、不占资源；
  开关状态通过 CW2 的 `ConfigAPI` 持久化到 `plugins.configs["com.orange838.toolkit"]`。
- **统一 RPC 契约**：QML 面板通过 `host.moduleCallJson(moduleId, method, argsJson)` 与自己的模块通信，
  单个模块抛异常只影响它自己，不会拖垮设置页。
- **「关于」页**：插件名称 / 版本 / 作者、当前 Class Widgets 2 版本、插件 API 版本、
  更新日志（解析 `CHANGELOG.md` 渲染）与一行说明。
- **小组件骨架**：`qml/widget.qml` 显示插件名、版本与已启用模块数。
- `scripts/pack.py`：一条命令打出 `.cwplugin` 与 `.zip`（自动剔除 `_dev/`、`scripts/`、`__pycache__`）。
