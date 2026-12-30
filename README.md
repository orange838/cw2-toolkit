# 橙子工具箱

个人使用的 [Class Widgets 2](https://github.com/Class-Widgets/Class-Widgets) 功能合集：
一部分是 CW2 的优化 / 增强，一部分是自己顺手的小工具。

每个功能都是一个独立模块，在设置页里有自己的开关，关掉即不加载、不占资源。
0.1.0 做了骨架 +「关于」页；0.2.0 加入「浮窗固定右上角」与「插件广场下载加速」。

> 许可证：**MIT**（详见 [LICENSE](LICENSE)）。改编后再发布时，希望你也继续开源（见文末「开源约定」）。

## 功能

| 功能 | 状态 | 说明 |
|---|---|---|
| 关于 | ✅ 0.1.0 | 插件名称 / 版本 / 作者、当前 CW2 版本、更新日志、一行说明（固定页，无开关） |
| 浮窗固定右上角 | ✅ 0.2.0 | 把 CW2 浮窗钉在屏幕右上角：通知撑宽或手动拖动后，位置稳定即自动拉回；只作用于浮窗 |
| 插件广场下载加速 | ✅ 0.2.0 | 插件广场下载自动走 GitHub 镜像（多候选测速选最快）+ 多连接分块下载，失败回退原生下载 |
| 更多功能 | 🚧 计划中 | 每个新功能都会以独立模块的形式加进来 |

## 截图

> 截图占位：设置页左侧功能列表 + 右侧「关于」面板。

| 关于页 | 小组件 |
|---|---|
| _（待补）_ | _（待补）_ |

## 架构

```
cw2-toolkit/
├── main.py                # 插件壳：配置模型、设置页/小组件注册、模块启停、RPC 转发
├── cwplugin.json          # 插件清单
├── icon.png
├── LICENSE
├── CHANGELOG.md
├── qml/
│   ├── settings.qml       # 设置页：左侧功能列表 + 右侧面板（Loader 动态加载）
│   └── widget.qml         # 小组件骨架
├── modules/
│   ├── __init__.py        # ★ 模块注册表（新增功能只改这里）
│   ├── base.py            # ModuleSpec / ToolkitModule 基类 / 日志包装
│   ├── about.py           # 关于模块（逻辑）
│   ├── about.qml          # 关于模块（面板）
│   ├── pin_top_right.py   # 浮窗固定右上角（逻辑：监视浮窗几何并在稳定后拉回右上角）
│   ├── pin_top_right.qml  # 浮窗固定右上角（面板）
│   ├── plaza_accel.py     # 插件广场下载加速（逻辑：镜像选源 + 多连接 Range 分块下载）
│   └── plaza_accel.qml    # 插件广场下载加速（面板）
└── scripts/pack.py        # 打包成 .cwplugin / .zip
```

三条约定：

1. **模块化**：每个功能 = `modules/<id>.py` + `modules/<id>.qml`，在 `modules/__init__.py` 注册；
   模块之间互不感知，也不允许互相 import。
2. **开关即加载**：模块只在启用时创建实例，关掉后 QML 面板也不加载（不是隐藏）。
   开关状态通过 CW2 的 `ConfigAPI` 持久化在 `plugins.configs["com.orange838.toolkit"]`。
3. **统一 RPC**：面板通过 `host.moduleDataJson(id)` 取初始数据、`host.moduleCallJson(id, method, argsJson)` 交互；
   某个模块抛异常只会让它自己的面板报错，不影响设置页其它部分。

### 新增一个功能（5 步）

1. 写 `modules/xxx.py`：继承 `ToolkitModule`，docstring 写清「触发时机 + 副作用」，实现 `snapshot()` / `call()`。
2. 写 `modules/xxx.qml`：根元素声明 `property var host` 与 `property string moduleId`，交互走 `host.moduleCallJson(...)`。
3. 在 `modules/__init__.py` 的 `MODULE_SPECS` 追加一条（id、名称、描述、RinUI 图标名、默认开关、面板路径、工厂）。
4. 需要新配置项就在 `main.py` 的 `ToolkitConfig` 里加字段（QML 不写死任何值）。
5. 更新 `CHANGELOG.md` 与 `cwplugin.json` 版本号，`python scripts/pack.py` 出包。

## 安装

从插件广场安装，或把 `dist/com.orange838.toolkit.cwplugin` 手动导入：
Class Widgets 2 → **设置 → 插件 → + 导入**，然后在列表里启用「橙子工具箱」。

## 开发

```bash
# 语法检查
python -m compileall main.py modules scripts

# 本地测试（不启动 CW2；需要 PySide6 / pydantic / loguru）
python _dev/test_plugin_shell.py     # 插件壳：启停、配置、RPC 兜底
python _dev/test_settings_switch.py  # 设置页：模块列表顺序 + 独立开关启停/失败回滚 离屏测试
python _dev/test_about.py            # about 模块数据路径
python _dev/test_pin_top_right.py    # 浮窗固定：离屏 QML 端到端（通知/拖动/隐藏/配置写回）
python _dev/test_pin_panel.py        # 浮窗固定：设置面板离屏 QML 端到端
python _dev/test_plaza_accel.py      # 插件广场下载加速：本地 HTTP 服务器端到端（分块/续传/暂停/取消/回退）
python _dev/test_plaza_accel_panel.py  # 插件广场下载加速：设置面板离屏 QML 端到端

# 打包（需要 pip install class-widgets-sdk）
python scripts/pack.py
```

产物在 `dist/`：`.cwplugin`（导入用）与 `.zip`（解压放 `plugins/` 用）。
`_dev/`、`scripts/`、`__pycache__/` 不会进包。

## 开源约定

本项目以 [MIT](LICENSE) 协议开源。

**请求**：如果你把本项目拿去修改、改编后再发布（比如发到插件广场或别处），希望你也继续开源，把改后的版本也用开源协议公开出来。这是作者的一项善意请求，不构成 MIT 协议之外的额外法律义务；具体授权以 [LICENSE](LICENSE) 为准。
