# 更新日志

## 0.3.0

### 新增

- **插件广场下载加速**（模块 `plaza_accel`，可开关，默认开启）：
  - 插件广场的 release 链接会 302 到 `github.com`；本模块在下载前解析跳转，把 GitHub 链接改写成镜像地址
    （候选顺序：自定义镜像 → CW2 自带网络镜像 → 内置公共镜像 → 直连），所有候选并发测速挑最快的一个；
    CW2 的「网络 → 镜像」关闭时不会使用 CW2 里的镜像，面板也有独立开关。
  - 支持 HTTP Range 时按 512 KB 分块、多连接（默认 4，可在面板调 1~8）并行下载；暂停 / 取消 / 断点续传
    （`.<名字>.part.state` 记录已完成分块）照常可用。
  - 任何一步失败都会清理临时文件并回退到 CW2 原生下载，不影响正常安装；面板显示当前挂钩状态、上次加速的来源 / 方式 / 速度 / 连接数。
- 新增配置项：`plaza_connections`（并发连接数）、`plaza_use_mirrors`（是否用镜像）、`plaza_custom_mirrors`（自定义镜像，每行一个）。

### 调整

- 设置页模块列表把固定页「关于」移到最后，功能模块排在前面。

### 变更

- 许可证由 PolyForm Noncommercial 1.0.0 改为 **MIT**。

## 0.2.0

### 新增

- **浮窗固定右上角**（模块 `pin_top_right`，可开关，默认开启）：把 CW2 的「浮窗」钉在屏幕右上角。
  - 灵动通知把浮窗撑宽导致被推走、或手动拖动之后，位置稳定（默认 500ms）即自动拉回右上角；
    通知显示期间不打扰，通知结束、位置稳定后再拉回；手动拖动松手后也会被强制拉回。
  - 只作用于浮窗；普通小组件 / 迷你模式由 CW2 自带锚点定位，本模块不改它们的配置。
  - 归位后把坐标写回 CW2 的 `preferences.floating_widget_x/y`，重启后浮窗仍在右上角。
  - 面板可调「离屏幕边缘距离」（默认 24px，与浮窗自带边距一致）与「稳定等待时间」，并提供「立即归位」与状态显示。
- 插件壳新增 `toolkit_config` / `save_toolkit_config()`，供模块读写插件级配置。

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
