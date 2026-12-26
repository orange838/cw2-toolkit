# 橙子工具箱

个人使用的 [Class Widgets 2](https://github.com/Class-Widgets/Class-Widgets) 功能合集：
一部分是 CW2 的优化 / 增强，一部分是自己顺手的小工具。

第一版（0.1.0）只做骨架 + 「关于」页，用来验证整套架构跑得通；之后每个功能都是一个独立模块，
在设置页里有自己的开关，关掉即不加载、不占资源。

> 许可证：**PolyForm Noncommercial 1.0.0**（个人非商业使用，详见 [LICENSE](LICENSE)）

## 功能

| 功能 | 状态 | 说明 |
|---|---|---|
| 关于 | ✅ 0.1.0 | 插件名称 / 版本 / 作者、当前 CW2 版本、更新日志、一行说明 |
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
│   └── about.qml          # 关于模块（面板）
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

# 打包（需要 pip install class-widgets-sdk）
python scripts/pack.py
```

产物在 `dist/`：`.cwplugin`（导入用）与 `.zip`（解压放 `plugins/` 用）。
`_dev/`、`scripts/`、`__pycache__/` 不会进包。
