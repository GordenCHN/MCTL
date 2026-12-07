# MCTL

本地离线的 Minecraft 模组 / 光影包中文汉化工具。内置腾讯混元 Hy-MT3 模型与 llama.cpp 推理引擎，
不需要联网、不需要显卡专用驱动之外的额外环境，导入 `.jar` / `.zip` / 整合包即可生成汉化文件。

> 界面参考 PCL2 的设计语言（渐变标题栏、卡片式布局、自绘控件、启动画面）。

![主页](docs/images/home.png)

| 启动画面 | 翻译进度与预计时间 |
|---|---|
| ![splash](docs/images/splash.png) | ![progress](docs/images/progress.png) |

## 功能

- **模组汉化**：解析 `.jar` 内的 `en_us.json` / `en_us.lang`，输出 `zh_cn.json` / `zh_cn.lang`
- **资源包 / 光影包汉化**：资源包合并输出、光影包按 Iris/OptiFine 结构输出
- **整合包**：实例文件夹、CurseForge zip、Modrinth `.mrpack`，自动展开内部 mods / resourcepacks / shaderpacks
- **翻译质量**：编号批量翻译 + 术语表占位 + `§` 颜色码保护 + 格式符校验 + 质检重译
- **性能**：KV 缓存量化、多并发请求、字符预算分批、翻译缓存
- **零联网**：模型与推理都在本地，翻译内容不出本机

## 快速开始

### 方式一：下载打包版（推荐给普通用户）

1. 到 [Releases](../../releases) 下载程序包（**不含模型**，约 700 MB~1 GB；完整离线包见 Release 说明里的网盘链接）；
2. 把模型 `Hy-MT3-1.8B-Q8_0.gguf` 放进解压目录的 `models\`（见下节）；
3. **先右键压缩包 → 属性 → 勾选「解除锁定」→ 确定**，再解压（可避免 Windows 的“网络来源”提示）；
4. 解压到可写目录（如 `D:\MCTL`），双击 `MCTL.exe`。

首次启动会显示启动画面，加载约 2 GB 模型到显存，通常 2~5 秒。

> 说明：GitHub Release 单个附件上限 2 GiB，带模型的完整包（2.5 GB）放不进去，
> 所以 Release 里是“程序包 + 模型单独下载”的组合；完整离线包通过 Release 说明中的网盘链接提供。

### 方式二：从源码运行

需要 Python 3.12、模型文件与推理引擎（仓库不包含，见下节）。

```powershell
pip install -r requirements.txt
# 把 Hy-MT3-1.8B-Q8_0.gguf 放进 models\
python main.py
```

## 获取模型与推理引擎

仓库**不包含**模型权重和 llama.cpp 二进制（体积原因）。

**方式一：让程序自己下（推荐）**

首次启动如果 `models\` 里没有模型，程序会在**后台自动下载**，不弹窗打断：

- 主页「推理引擎」那一行的状态胶囊会显示 **模型下载中 45%**（蓝色），点它打开下载详情；
- 详情里可以切换源（默认「自动」：先 **hf-mirror 国内镜像**，失败再换 HuggingFace 官方）、
  填自定义 URL、取消或重试；关闭详情后下载继续在后台进行；
- 4 段并发 + 断点续传，下完自动校验 SHA256（`03e24699…19af8`），损坏会自动重下；
- 下载完成后自动重启引擎，可立即开始翻译。

**方式二：手动下载**

| 组件 | 放置位置 | 来源 |
|---|---|---|
| 模型 | `models\Hy-MT3-1.8B-Q8_0.gguf` | [hf-mirror 镜像](https://hf-mirror.com/tencent/Hy-MT3-1.8B-GGUF)（国内）/ [HuggingFace 官方](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) |
| 推理引擎 | `runtime\` | [llama.cpp 官方 release](https://github.com/ggml-org/llama.cpp/releases) 的 Windows CUDA 版；缺失时程序会自动尝试下载 |

模型体积 1,908,528,448 字节（约 1.78 GiB），许可证为 **Apache-2.0**（以模型页为准）。

没有模型时程序仍可启动，主页会提示“未找到模型文件”，可在 设置 → 推理引擎 → 下载模型 里补下。

## 目录结构

```
app/
  core/        引擎、翻译管线、缓存、术语表、格式解析
  ui/          主题、控件、主窗口、四个页面、启动画面
  assets/      图标与内置术语表
build/         打包脚本、安装器/启动器 C# 源码、构建说明
docs/          开源流程、签名说明、展示图
tools/         开源源码包生成、一键发布脚本
.github/       CI（构建三个 exe 并上传 artifact）
main.py        入口（启动画面 → 主窗口）
```

## 构建与打包

打包成便携 ZIP、安装包、MSIX 的完整步骤见 [build/BUILD.md](build/BUILD.md)。

最短路径：

```powershell
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $csc /nologo /target:winexe /out:build\out\MCTL.exe /win32icon:app\assets\mctl.ico build\launcher.cs
python build\pack_portable.py      # → dist\MCTL-1.0.0-portable.zip
```

## 代码签名

本项目面向开源项目提供**免费**签名通道（[SignPath Foundation](https://signpath.org/)），
流程与 CI 配置见 [docs/SIGNPATH.md](docs/SIGNPATH.md)。

## 常见问题

**双击 exe 提示“Windows 已保护你的电脑 / 无法验证发布者”？**
这是 Windows 对未签名或“来自网络”的程序的提示，不是报毒。点「更多信息 → 仍要运行」，
或先解除压缩包锁定再解压。签名版本可从 Releases 获取（如已启用）。

**.cmd / .bat 也会提示“未知发布者”？**
脚本无法做数字签名，Windows 对带网络标记的脚本必然提示。解除压缩包锁定后再解压即可避免。

**没有 NVIDIA 显卡能用吗？**
可以，llama.cpp 会回退到 CPU，但 1.8B 模型在 CPU 上很慢，建议使用支持 CUDA 的显卡。

**模型许可？**
模型权重不在本仓库中分发；使用者需自行从官方渠道获取并遵守腾讯混元的模型许可。
本仓库代码以 MIT 许可证发布。

## 第三方组件

- [llama.cpp](https://github.com/ggml-org/llama.cpp) — MIT
- [PySide6 / Qt](https://www.qt.io/licensing) — LGPL-3.0（动态链接，附许可证文本）
- 腾讯混元 Hy-MT 模型 — 遵循其模型许可

## 声明

本项目为个人开源项目，与 Mojang Studios / Microsoft 无关联。
“Minecraft”是其各自权利人的商标，本项目仅用于描述用途，不包含任何游戏本体或素材。
