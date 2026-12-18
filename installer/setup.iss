; =============================================================================
; 洛天依主题美化回收站 —— Inno Setup 6+ 安装脚本
;
; 默认值（AppName / AppVersion / AppExeName）与 src/luotianyi_pet/appinfo.py
; 保持一致；scripts/build_installer.py 会以 /D 参数从 appinfo 单一来源覆盖。
; 直接使用 ISCC 手动编译：ISCC.exe installer\setup.iss
;
; 发布前请确认（README 已标注）：
;   - AppId 为固定 GUID，后续版本保持不变（覆盖升级）；
;   - AppPublisher / AppPublisherURL / AppSupportURL 由_自由的山猫_填写；
;   - PrivilegesRequired 默认 lowest（当前用户安装，无需管理员）；
;     如需全局安装改为 admin，并在 README 说明。
; =============================================================================

#ifndef AppName
  #define AppName "洛天依主题美化回收站"
#endif
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef AppExeName
  #define AppExeName "洛天依主题美化回收站.exe"
#endif

; 稳定 AppId（生成一次后固定，后续版本保持不变，保证可覆盖升级）
#define MyAppId "{{7A2B5C3D-9E4F-4A6B-8C2D-1E3F5A7B9C0D}"
#define MyAppPublisher "_自由的山猫_"
#define MyAppURL "https://github.com/Damon666666/luotianyi-recycle-bin-pet"

[Setup]
AppId={#MyAppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppCopyright={#MyAppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; 默认当前用户安装（无需管理员）；如需全局安装改为 admin 并在 README 说明
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; 与 PyInstaller 产出的 x64 exe 一致（Inno 6.3+ 推荐标识）
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename={#AppName}_Setup_{#AppVersion}
SetupIconFile=..\resources\bao.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; 卸载条目：应用名称 / 版本 / 发布者 / 图标
UninstallDisplayName={#AppName}
; PyInstaller 6 onedir 布局：资源位于 _internal\resources\ 下（指向错误路径会导致图标消失）
UninstallDisplayIcon={app}\_internal\resources\bao.ico
; Setup.exe 自身文件属性
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName}
VersionInfoCompany={#MyAppPublisher}

[Languages]
; Inno 官方自带英文语言文件；如需中文安装向导，请将 ChineseSimplified.isl
; 放入 Inno Setup 安装目录的 Languages 文件夹后，在下方追加：
;   Name: "chinesesimplified"; MessagesFile: "compiler:ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
; PyInstaller onedir 产物（全部只读文件，递归复制）
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 只读的默认配置示例（运行时不读取；用户配置写入 %APPDATA%\<产品名>\）
Source: "..\config\config.example.json"; DestDir: "{app}\config"; Flags: ignoreversion
; 文档
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
; 开始菜单项（名称 = 产品名，图标 = bao.ico；路径与 onedir 实际布局一致）
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\_internal\resources\bao.ico"
; 可选桌面快捷方式（名称 = 产品名，图标 = bao.ico）
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\_internal\resources\bao.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "立即运行 {#AppName}"; Flags: nowait postinstall skipifsilent
