# 打包与分发

两种分发方式，产物都由同一套源码生成：

| 方式 | 产物 | 特点 |
|---|---|---|
| 便携 ZIP（推荐给个人用户） | `dist/MCTL-1.0.0-portable.zip` | 解压即用，双击 `MCTL.exe`，无需安装/管理员权限，删目录即卸载 |
| 安装程序 | `dist/MCTL-Setup-1.0.0.exe` | 单文件安装器，建开始菜单/桌面快捷方式与卸载项 |

两者都内置 Python 运行时、混元模型和推理引擎，用户机器不需要装 Python。

## 便携版 ZIP

```powershell
python build\pack_portable.py     # → dist\MCTL-1.0.0-portable.zip
```

- 压缩包内是单个 `MCTL\` 顶层目录，解压后双击 `MCTL.exe` 即可；
- 启动时先显示 MCTL 启动画面（Logo + 进度条），加载完引擎后淡出进入主界面；
- 解压后约 2.9 GB（其中模型 1.8 GB、引擎 0.8 GB、Python+PySide6 0.3 GB），
  ZIP 约 2.5 GB；总大小小于 4 GB，Windows 资源管理器可直接解压；
- 必须解压到**可写目录**（如 `D:\MCTL`），否则配置/缓存/输出写不进去；
- 不需要卸载器：删除整个文件夹即可，注册表里没有残留。

## 安装程序

无需 PyInstaller / Inno Setup：安装器用系统自带的 .NET 4.x 编译器 `csc.exe` 编译，
把**内置 Python 运行时 + 应用 + 模型 + 推理引擎**按「逐文件 gzip / 原样存储」
写进 `installer.exe` 尾部，得到一个可直接分发的单文件安装程序。

### 产物

```
dist/MCTL-Setup-1.0.0.exe      # 安装包（约 2.5 GB）
build/out/installer.exe         # 安装器本体（未附数据的空壳，约 50 KB）
build/out/MCTL.exe              # 启动器（快捷方式指向它，单实例）
build/out/uninstall.exe         # 卸载器
```

安装后目录（默认 `%LOCALAPPDATA%\Programs\MCTL`）：

```
MCTL.exe   uninstall.exe   main.py   config.json
app/       UI 与业务代码、图标资源
python/    内置 CPython 3.12（含 PySide6/requests/Pillow，无需系统 Python）
models/    Hy-MT3-1.8B-Q8_0.gguf
runtime/   llama.cpp（CUDA 13）
data/      缓存与自定义术语表
output/    汉化产物
```

## 重新打包

```powershell
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

& $csc /nologo /target:winexe /out:build\out\MCTL.exe `
    /win32icon:app\assets\mctl.ico build\launcher.cs

& $csc /nologo /target:winexe /out:build\out\uninstall.exe `
    /win32icon:app\assets\mctl.ico build\uninstaller.cs

& $csc /nologo /target:winexe /out:build\out\installer.exe `
    /win32icon:app\assets\mctl.ico `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll build\installer.cs

python build\pack.py            # → dist\MCTL-Setup-1.0.0.exe
```

`pack.py` 会跳过用户个人数据（`output/`、`data/` 里的缓存与自定义术语），
写入默认 `config.json`、空缓存与空术语表；`PySide6` 的 WebEngine/translations/qml
等未使用部分会被裁掉，安装后约 2.9 GB。

## 验证安装包

```powershell
# 静默安装到指定目录
$p = Start-Process -FilePath dist\MCTL-Setup-1.0.0.exe `
     -ArgumentList '/S', '/D=D:\TestMCTL' -PassThru -Wait
$p.ExitCode        # 0 = 成功

# 卸载
Start-Process 'D:\TestMCTL\uninstall.exe' -ArgumentList '/S' -Wait
```

安装日志写在 `%TEMP%\mctl_setup.log`（每 200 个文件记一次进度，排错用）。

## 说明

- 安装器需要 .NET Framework 4.x（Windows 10/11 自带；Release ≥ 528040）。
- 默认安装到用户目录（`%LOCALAPPDATA%\Programs\MCTL`），不需要管理员权限；
  也可在界面里改到其它位置（如 `D:\MCTL`）。
- 未签名 EXE 首次运行可能触发 SmartScreen「更多信息 → 仍要运行」。
- 卸载会删除程序目录、开始菜单/桌面快捷方式和注册表项，
  但**不会**删除 `output/` 里已生成的汉化文件。

## 代码签名与 SmartScreen

SmartScreen 的判定依据只有两条：**有没有受信任的代码签名** + **该文件的下载声誉**。
所以：

| 方式 | 对 SmartScreen 的效果 |
|---|---|
| 自签名证书（自己生成 .pfx） | **无效**，仍然提示，还会显示“未知发布者” |
| OV 代码签名证书（约 ¥1–2k/年） | 签名者显示公司名；仍需累积下载声誉（数周 / 数百次安装）才完全不提示 |
| **EV 代码签名证书**（约 ¥3–5k/年，U 盾或云签名） | **立即**获得 SmartScreen 信任，装完即不提示 |
| 提交微软分析 | 只处理“误报”，不解决未签名提示；可加速 OV 声誉 |

> 个人开发者买 EV 通常需要企业/个体工商户资质；没有资质时，
> 可选 Azure Trusted Signing（云签名，按月付费，对个人有额外审核）或先用 OV 慢慢攒声誉。

### 签名步骤（顺序不能反）

```powershell
# 1) 先签安装包内部的 exe（它们会被打进安装包）
.\build\sign.ps1 -Pfx D:\mctl.pfx -Password "证书密码" -Stage payload

# 2) 重新打包（把已签名的 exe 装进安装包）
python build\pack.py

# 3) 再签最终安装包（签名会追加在文件尾部，安装器的索引查找已兼容）
.\build\sign.ps1 -Pfx D:\mctl.pfx -Password "证书密码" -Stage final
```

`sign.ps1` 优先使用 `signtool.exe`（Windows SDK / VS 生成工具自带，
路径 `C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe`），
找不到时回退到 PowerShell 的 `Set-AuthenticodeSignature`。

签名后可用 `Get-AuthenticodeSignature dist\MCTL-Setup-1.0.0.exe` 查看状态，
应为 `Valid` 且带时间戳（证书过期后签名依然有效）。

### 没有证书时的过渡办法

- 在下载页/说明里写清「更多信息 → 仍要运行」，并给出 SHA256 供校验；
- 同时提供 **便携 ZIP**（解压到可写目录后直接运行 `MCTL.exe`），
  ZIP 解压出的文件不带“网络来源”标记，通常不会触发 SmartScreen；
- 发布后到 https://www.microsoft.com/en-us/wdsi/filesubmission 提交安装包，
  减少 Defender 误报（不解决未签名提示）。

### 安装器对签名的兼容

`installer.exe` 的安装数据索引以“从尾部向前扫描 magic”的方式定位，
所以签名追加的证书表（几 KB ~ 几百 KB）不会影响安装；
已用“尾部追加 300 KB 随机数据”模拟证书表验证过：安装 1692 个文件 / 2.88 GB 正常。

