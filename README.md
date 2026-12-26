# 洛天依主题美化回收站

> 🤖 **AI 辅助开发声明**：本项目主要由 AI 辅助开发（AI-Assisted Development）。需求定义、行为验证、测试与发布决策由人工完成；代码结构设计、功能实现、打包/安装脚本与文档由 AI 编程助手在人工指导下生成。上传 GitHub 时建议在仓库 About / 描述中注明 "AI-assisted"。详见下方 [AI 辅助开发声明](#-ai-辅助开发声明) 一节。

Windows / Linux 桌面回收站宠物（Linux 移植版）：右侧为洛天依主题回收站形象，左侧为随回收站文件数量变化的叠放长条。支持自定义叠放分组、整体等比缩放、置顶/置底与全局快捷键、拖拽移动、半透明背景板开关，并自带系统托盘、开机自启动与清空回收站能力。

> 产品名「洛天依主题美化回收站」与图标 `resources/bao.ico` 是固定需求，贯穿托盘、窗口、设置页、快捷方式、卸载条目、开机自启动条目、用户配置目录与可执行文件属性。

## 主要功能

### 桌面表现

- **叠放长条**：随回收站文件数量自动分层（每层最多 4 个方块，层数 = ceil(文件数/4)），长条、方块与层级构成与原版效果一致
- **整体等比缩放 0.5×–2.0×**：半透明背景板（含圆角）、右侧大图（含动画帧）、左侧叠放、层间距、裁剪边界全部同步缩放；以桌宠中心为锚点，不跳位；超出屏幕时自动限幅
- **窗口层级**：置顶 / 置底（默认置底），切换立即生效、互斥不残留、不抢焦点、不移位
- **直接拖动**：普通模式下左键按住桌宠、移动超过系统拖动阈值即可移动，松开自动保存位置；原「桌面调整模式」继续保留，用于滚轮/浮层缩放与重置
- **拖拽文件移入回收站**：拖入文件时新方块以半透明效果实时预览
- **右键清空回收站**（动画 + 确认框），**双击打开回收站**

### 设置页

- **叠放分组编辑**：动态增删组，每组只填"层数 + 锚点坐标"，起止层按组顺序自动派生并只读展示；总层数超限仅提示、不修正用户输入
- **满载实时预览**：展示半透明背景板、右侧大图、全部叠放层（满载）与"超出边界被裁剪"效果；锚点可直接在预览中拖拽调整；旁附图例（组编号 / 派生层范围 / 锚点坐标 / 裁剪状态）
- **窗口层级单选**：置顶 / 置底，修改立即生效并持久化
- **全局快捷键录入**：点击进入捕获状态、Esc 取消、支持清空；仅接受"至少一个修饰键 + 主键"组合（Ctrl/Alt/Shift/Win + 字母/数字/F1~F24）；注册冲突时明确提示并保留原快捷键
- **半透明背景板开关**、**位置与缩放只读显示**、**进入桌面调整模式**入口

### 桌面调整模式

- 拖拽移动桌宠（普通模式也可直接左键拖动并保存位置）；滚轮或浮层 −/＋ 对桌宠整体等比缩放
- 浮层实时显示位置与缩放百分比，提供 确认 / 取消 / 重置（确认后持久化，取消恢复原状，重置回默认）

### 系统集成

- **系统级全局快捷键**：Windows 基于 Win32 `RegisterHotKey`，Linux X11 基于 `libX11` 的 `XGrabKey`（均无第三方依赖），桌宠无焦点、正在操作其他程序时按下也能在置顶/置底之间切换；退出程序自动注销。Wayland 下由桌面自定义快捷键执行 `--toggle-z` 替代，详见 [Linux 移植版](#linux-移植版)
- **系统托盘**：设置 / 调整位置·缩放… / 显示隐藏 / 窗口置顶（勾选，与设置页、快捷键共用同一状态）/ 关于 / 退出，开机自启动（打包后指向可执行文件本身，条目名称 = 产品名）；单击或双击托盘图标也可直接打开设置页
- **配置持久化**：全部可调参数写入 `%APPDATA%\洛天依主题美化回收站\pet_config.json`，重启保持；旧版配置文件自动迁移；安装目录只放只读文件
- **产品化**：PyInstaller 打包（图标/版本信息/资源内置）+ Inno Setup 安装程序（开始菜单/桌面快捷方式/卸载条目图标均为 bao.ico）

### 操作速查

- **打开设置**：在系统托盘中找到本程序图标（可能收在隐藏图标/展开箭头里），左键单击即可打开设置页（右键仍弹出完整菜单）；也可运行 `python3 回收站.py --show-settings`（已有实例时把请求转交给它，没有实例时启动程序并直接打开设置页）。
- **移动桌宠**：普通模式下按住左键直接拖动（超过系统拖动阈值后生效），松开即保存位置；设置页的「桌面调整模式」仍可用于移动与整体缩放。
- **整体缩放/重置**：设置 → 进入桌面调整模式，或托盘菜单 → 调整位置/缩放…；在调整模式中用滚轮、浮层 −/＋ 缩放，确认/取消/重置。
- **回收站操作**：右键桌宠清空回收站；双击桌宠打开回收站；把文件拖到桌宠上移入回收站。

### 技术要点

- 设置页预览与桌面渲染**共用同一套布局、裁剪与绘制函数**（`layout.py`），仅整体等比缩放适配，保证"预览与实物一致"
- 内部布局采用 **1.0× 基准坐标系 + 整体变换**：用户缩放只作用于一次 `painter.scale`，所有元素天然同步
- 全部 Win32 调用（层级、热键）为**类型安全声明**（64 位下避免 HWND 截断），不依赖任何第三方全局热键库

## Linux 移植版

本仓库同时提供 Linux 支持（Windows 实现保留，按平台分派，行为尽量与原版一致）：

| 能力 | Windows | Linux |
|---|---|---|
| 回收站读取/计数/清空 | Shell API（`$Recycle.Bin` 的 `$R`/`$I`） | freedesktop.org Trash 规范：`$XDG_DATA_HOME/Trash`（默认 `~/.local/share/Trash`）及各挂载点 `$topdir/.Trash-$uid` |
| 拖入文件移入回收站 | `SHFileOperationW`（可撤销） | 写 `info/<名字>.trashinfo`（Path/DeletionDate）再移入 `files/`；同挂载点用 `rename`，跨设备回退复制+删除；同名自动追加 `.1`、`.2`… |
| 双击打开回收站 | `explorer shell:RecycleBinFolder` | `gio open trash:///` → `xdg-open trash:///` → 打开 `files/` 目录 |
| 开机自启动 | HKCU Run 注册表项 | XDG autostart：`$XDG_CONFIG_HOME/autostart/luotianyi-recycle-bin-pet.desktop` |
| 全局快捷键 | `RegisterHotKey` | X11：`libX11` `XGrabKey`（含 NumLock/CapsLock/ScrollLock 组合与防自动重复）；Wayland 回退到桌面自定义快捷键，见下 |
| 窗口置顶/置底 | `SetWindowPos` | Qt `WindowStaysOnTopHint` / `WindowStaysOnBottomHint`；X11 及支持 `_NET_WM_STATE_ABOVE/BELOW` 的合成器（含 KDE Plasma 的 XWayland）有效 |
| 配置文件 | `%APPDATA%\洛天依主题美化回收站\pet_config.json` | `$XDG_CONFIG_HOME/洛天依主题美化回收站/pet_config.json`（默认 `~/.config/...`） |
| 打包 | PyInstaller + Inno Setup | PyInstaller onedir/onefile；`--install` 生成用户级 `.desktop` 启动器 |

### 运行

```bash
python3 -m pip install -r requirements.txt   # 仅需要 PyQt5
python3 回收站.py
```

系统依赖：X11 会话需要 `libX11`（桌面发行版通常自带）才能使用应用内全局快捷键；打开回收站优先使用 `gio`（glib2）或 `xdg-utils` 的 `xdg-open`。缺少这些命令时程序仍可运行，只是双击打开回收站会失败并在终端打印提示。

### Wayland 说明（默认使用 XWayland）

本应用的“拖动/定位/置底”依赖窗口绝对坐标，而原生 Wayland 的 xdg_toplevel 协议不允许客户端自行定位窗口。因此：

- 在 Wayland 会话且存在 XWayland（`WAYLAND_DISPLAY` 与 `DISPLAY` 均存在）时，程序启动时自动设置 `QT_QPA_PLATFORM=xcb`，默认通过 XWayland 运行：窗口定位、直接拖动和置底恢复可用（已实测 KDE Plasma 6 的 XWayland 下窗口进入 `_NET_WM_STATE_BELOW`）。终端启动时会打印一行提示；从应用菜单启动时该提示不可见，但行为相同。
- 显式设置 `QT_QPA_PLATFORM=wayland` 会强制原生 Wayland。此时无法移动/拖动窗口，置顶/置底请求也可能被合成器忽略（拖入文件、计数、清空、动画、缩放显示仍可用）。
- 全局快捷键：在 Wayland 登录会话下，`XGrabKey` 只在该会话的 X11 窗口获得焦点时有效（XWayland 下也一样），不能真正全局生效。因此无论原生 Wayland 还是自动 xcb，设置页都会说明并禁用快捷键录入，请改用桌面自定义快捷键，命令填：

```bash
python3 /path/to/luotianyi-recycle-bin-pet/回收站.py --toggle-z
```

（打包/安装版则填 `<安装目录>/洛天依主题美化回收站 --toggle-z`）。程序为单实例：第二次启动会把命令通过本机 IPC 转交给已运行的实例，不会出现第二个桌宠；该命令同样支持 `--show-settings`（打开设置页；没有运行实例时会启动程序并直接打开设置页）。
- 如果系统没有安装 xcb 平台插件或 XWayland，程序会自动回退到原生 Wayland，并打印提示；也可用 `QT_QPA_PLATFORM=xcb python3 回收站.py` 手动测试 XWayland 模式。

### Linux 打包

```bash
python3 -m pip install -r requirements-dev.txt   # 含 PyInstaller >= 6
python3 scripts/build_linux.py                   # dist/洛天依主题美化回收站/洛天依主题美化回收站（onedir）
python3 scripts/build_linux.py --onefile         # dist/洛天依主题美化回收站（单文件）
python3 scripts/build_linux.py --install         # 额外安装到 ~/.local 并写应用菜单 .desktop
```

`--install` 只写用户主目录（`~/.local/opt/luotianyi-recycle-bin-pet/`、`~/.local/share/applications/luotianyi-recycle-bin-pet.desktop`、`~/.local/share/icons/luotianyi-recycle-bin-pet.png`），无需 root；重复安装会覆盖旧安装目录（配置在 `~/.config/`，不受影响）。

### 测试

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
# 在可访问的 X11/XWayland 显示上额外验证全局快捷键抓取与冲突检测：
PET_X11_TESTS=1 QT_QPA_PLATFORM=xcb DISPLAY=:0 python3 -m unittest tests.test_hotkey_x11 -v
```

> 说明：Wayland 会话下并不可用 X11 抓键；`PET_X11_TESTS` 需要在真实 X11 或 XWayland 显示上运行。部分 XWayland 会话忽略 XTEST 合成输入，此时测试只验证注册与冲突检测并跳过按键回调验证。

## 目录结构

```
├── src/luotianyi_pet/     # 源码包
│   ├── appinfo.py         #   产品名/版本/发布者单一来源
│   ├── paths.py           #   资源路径解析 + 用户配置目录 + 图标加载
│   ├── config.py          #   可调参数与持久化（含旧配置迁移）
│   ├── layout.py          #   叠放布局、边界裁剪、共享绘制（桌面/预览共用）
│   ├── hotkey.py          #   系统级全局快捷键（Windows RegisterHotKey / Linux X11 XGrabKey / Wayland 回退）
│   ├── trash.py           #   回收站操作（Windows Shell API / Linux freedesktop.org Trash 规范）
│   ├── autostart.py       #   开机自启动（Windows 注册表 / Linux XDG autostart）
│   ├── settings_ui.py     #   设置页、实时预览、桌面调整浮层
│   ├── main_window.py     #   主窗口、托盘、层级管理、单实例 IPC、命令行入口
│   └── __main__.py        #   python -m src.luotianyi_pet 入口
├── resources/             # 全部图片与 bao.ico（打包统一打入）
├── config/config.example.json  # 只读的默认配置示例（不含用户数据）
├── scripts/build_exe.py        # Windows PyInstaller 打包脚本（图标/资源强制校验）
├── scripts/build_linux.py      # Linux PyInstaller 打包脚本（onedir/onefile + 用户级 .desktop 安装）
├── scripts/build_installer.py  # Inno Setup 编译脚本（ISCC 自动定位）
├── installer/setup.iss         # 安装程序脚本（AppId 固定、LZMA2、卸载信息）
├── tests/                 # Linux 后端与快捷键解析测试（unittest）
├── build/ dist/           # 构建产物（.gitignore 排除）
└── 回收站.py              # 开发入口（保持原启动方式）
```

## 开发环境运行

Windows：

```bat
pip install -r requirements.txt
python 回收站.py
:: 或包方式
python -m src.luotianyi_pet
```

Linux：

```bash
python3 -m pip install -r requirements.txt
python3 回收站.py
# 或
python3 -m src.luotianyi_pet
```

开发环境同样把用户配置写入 `%APPDATA%\洛天依主题美化回收站\`（Linux 为 `$XDG_CONFIG_HOME/洛天依主题美化回收站/`，默认 `~/.config/`）；旧版脚本目录下的 `pet_config.json` 会在首次运行时自动迁移。

## 打包成 .exe

```bat
pip install -r requirements-dev.txt
python scripts/build_exe.py            :: onedir 文件夹模式（默认，推荐）
python scripts/build_exe.py --onefile  :: 单文件模式
```

- 默认 **onedir**：产物为 `dist\洛天依主题美化回收站\洛天依主题美化回收站.exe`，启动快、资源路径稳定；
- `--onefile`：产物为单个 `dist\洛天依主题美化回收站.exe`，首次启动解压到临时目录、启动稍慢；
- 脚本会校验 `resources/bao.ico`（缺失/非法直接报错，不使用默认图标）与全部运行资源；
- exe 图标、窗口图标、托盘图标、设置窗口图标统一使用 `bao.ico`；
- 产品名称/文件描述写入 exe 属性（版本信息由 `src/luotianyi_pet/appinfo.py` 自动生成）；
- 打包后开机自启动指向 .exe 本身；用户配置写入 `%APPDATA%`，安装目录只放只读文件；
- 可选优化：安装 [UPX](https://upx.github.io/) 并加入 PATH 可进一步压缩（不内置；UPX 压缩可能引起个别杀软误报）。

## 制作安装程序

前提：安装 [Inno Setup 6+](https://jrsoftware.org/isinfo.php)（仅 Windows 可编译）。

```bat
python scripts/build_exe.py            :: 先产出 exe（onedir 模式）
python scripts/build_installer.py      :: 产出 dist\installer\洛天依主题美化回收站_Setup_0.1.0.exe
```

安装程序要点：

- AppName = 产品名；AppId 为固定 GUID（覆盖升级）；
- 默认安装到 `{autopf}\洛天依主题美化回收站`（当前用户安装，无需管理员；如需全局安装请将 `PrivilegesRequired` 改为 `admin`）；
- 开始菜单项名称为产品名；可选创建桌面快捷方式（勾选框）；两者图标均为 `bao.ico`；
- 卸载条目名称/版本/发布者/图标（`bao.ico`）写入标准卸载信息，支持"设置 → 应用"卸载；
- LZMA2 压缩；向导图标使用项目自有 `bao.ico`；
- 安装目录只复制只读文件；用户配置由程序运行时写入 `%APPDATA%`；
- 安装向导语言默认英文；如需中文请在 Inno Setup 的 Languages 目录放置 `ChineseSimplified.isl` 并在 `setup.iss` 中启用。

## 截图

（占位，待补充）

- `docs/screenshots/desktop.png` —— 桌面效果
- `docs/screenshots/settings.png` —— 设置页与实时预览
- `docs/screenshots/adjust.png` —— 桌面调整模式浮层

## 🤖 AI 辅助开发声明

- 本项目代码、打包/安装脚本与文档**主要由 AI 辅助生成**，经人工逐轮验证与修订（需求澄清、参数提取、自测、打包产物校验均由人工把关）。
- 建议在 GitHub 仓库 About 栏或简介中注明 "AI-assisted"；若仓库面向公众发布，也建议按 [GitHub 社区行为准则](https://docs.github.com/zh/site-policy) 与所在地法规要求酌情补充 AI 生成内容说明。
- 所有由 AI 完成的修改均经过可重复验证：语法编译、无窗口自测、Win32 调用实测（置顶/置底、热键解析）、PyInstaller/Inno Setup 实机打包与产物属性校验。

## 上传 GitHub 前检查清单

- [ ] `pet_config.json`（本地用户数据，含个人屏幕坐标与自定义设置）已在 `.gitignore` 中排除——请勿手动 `git add`；如需干净仓库可先删除该文件
- [ ] `build/`、`dist/`、`*.spec`、`__pycache__/` 均已忽略，不会进入提交
- [ ] 补充截图至 `docs/screenshots/`
- [ ] 建议在仓库 About 中注明 "AI-assisted"

## 项目信息（已填写）

| 位置 | 当前值 | 来源 |
|---|---|---|
| 版本号 | `0.1.0` | `src/luotianyi_pet/appinfo.py` 的 `VERSION`（打包/安装程序自动跟随） |
| 发布者 | `_自由的山猫_` | `src/luotianyi_pet/appinfo.py` 的 `PUBLISHER`、`installer/setup.iss` 的 `AppPublisher`、exe 属性 CompanyName |
| 项目链接 | `https://github.com/Damon666666/luotianyi-recycle-bin-pet` | `src/luotianyi_pet/appinfo.py` 的 `PROJECT_URL`、`installer/setup.iss` 的 `AppPublisherURL/AppSupportURL` |
| LICENSE 署名 | `<_自由的山猫_>` | `LICENSE` 的 Copyright 行 |

## 许可证

[MIT](./LICENSE)（由_自由的山猫_最终确认）。

## 已知限制

- `--onefile` 首次启动需解压到临时目录、启动稍慢；onedir 为默认推荐模式；
- UPX 压缩属可选，可能触发个别杀软误报；
- Inno Setup 编译仅支持 Windows；ISCC 需手动安装（脚本会给出明确提示与下载地址）；
- `bao.ico` 必须是合法 ICO 格式，打包脚本会强制校验；
- 未引用的历史图片（`image0-1.png`、`long.png`、`long_back - 副本.png`）保留在 `resources/` 中随包分发；动画帧磁盘文件名为 `Image1.png`~`Image6.png`（首字母大写），代码路径已按实际文件名引用；
- 弹出对话框（清空确认、清空完成等）保留原有泛化标题，不强制使用产品名；
- Linux 原生 Wayland 会话下窗口层级、窗口定位/拖动与全局快捷键受协议限制（见 [Wayland 说明](#wayland-说明)）；Wayland 会话下若存在 XWayland，程序默认自动改用 xcb 以保留拖动/置底能力；强制原生 Wayland（`QT_QPA_PLATFORM=wayland`）时无法拖动窗口；
- Linux 仅操作当前用户的 freedesktop.org 回收站；不处理 root 或其他用户的回收站；回收站项目按 `files/` 下的条目计数，`info/` 中孤立的 `.trashinfo` 不计数也不清理；
- Linux 开机的 XDG autostart 是否生效取决于桌面环境；部分精简窗口管理器不会执行 `~/.config/autostart/*.desktop`；
- Linux 全局快捷键仅支持单个主键 + 至少一个修饰键（字母/数字/F1~F24，与原版一致），且需要可用的 X11 会话；X11 下 `Ctrl+Alt+F1`~`F12` 通常被 X 服务器保留用于切换虚拟终端（VT），这类组合可能注册成功但不会触发回调，建议改用其他组合。
